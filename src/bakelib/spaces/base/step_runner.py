import os
import threading
import time
import traceback
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from enum import IntEnum
from fnmatch import fnmatchcase

import typer
from rich.markup import escape

from bake import Context
from bake.ui import console
from bake.ui.look import MARKS, format_duration
from bake.ui.run.main import _wait_interruptibly
from bake.ui.run.step import current_step, exit_code_of
from bake.ui.run.step_batch import StepBatch
from bake.ui.style import BLUE
from bake.ui.summary import RunSummary
from bake.utils.settings import ENV__BAKE_CONCURRENCY_BUDGET

from .machine_lock import machine_lock
from .steps import Step

__all__ = [
    "PlannedStep",
    "StepsInterrupted",
    "StepsResult",
    "add_tally",
    "describe_plan",
    "plan_steps",
    "run_stepped_command",
    "run_steps",
]

_INTERRUPTED_EXIT_CODE = 130


@dataclass(frozen=True)
class PlannedStep:
    name: str
    step: Step
    selected: bool


@dataclass
class StepsResult:
    passed: list[str] = field(default_factory=list)
    failed: list[tuple[str, int]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    seconds: float = 0.0
    interrupted: bool = False


# entered around one step, before its row opens
StepAround = Callable[[PlannedStep], AbstractContextManager[None]]


class StepsInterrupted(KeyboardInterrupt):
    def __init__(self, result: StepsResult) -> None:
        super().__init__()
        self.result = result


def plan_steps(
    steps: Mapping[str, Step],
    *,
    tiers: Collection[str],
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> list[PlannedStep]:
    include, exclude = include or [], exclude or []
    for option, patterns in (("include", include), ("exclude", exclude)):
        for pattern in patterns:
            if not any(fnmatchcase(name, pattern) for name in steps):
                raise ValueError(
                    f"--{option} {pattern!r} matches no step. "
                    f"Existing steps: {', '.join(steps) or '(none)'}."
                )

    def selected(name: str, step: Step) -> bool:
        if step.tier not in tiers:
            return False
        if include and not any(fnmatchcase(name, pattern) for pattern in include):
            return False
        return not any(fnmatchcase(name, pattern) for pattern in exclude)

    planned = [PlannedStep(name, step, selected(name, step)) for name, step in steps.items()]
    # sorted is stable, so steps of one priority keep the collection's order
    return sorted(planned, key=lambda item: item.step.resolved_priority)


def _stage_name(priority: int, stages: type[IntEnum]) -> str:
    # a tie goes to the later stage: anchor steps sit five below theirs
    stage = min(stages, key=lambda s: (abs(priority - s), -s))
    offset = priority - stage
    return stage.name if not offset else f"{stage.name}{offset:+d}"


def describe_plan(plan: Sequence[PlannedStep], stages: type[IntEnum]) -> list[str]:
    rows = [("STEP", "TIER", "PRIORITY", "STAGE", "SELECTED")]
    rows += [
        (
            item.name,
            item.step.tier,
            str(item.step.resolved_priority),
            _stage_name(item.step.resolved_priority, stages),
            "yes" if item.selected else "no",
        )
        for item in plan
    ]
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def _report(exc: Exception) -> None:
    # a step that raises is a failed step, so its traceback is printed here or never
    lines = "".join(traceback.format_exception(exc)).rstrip().splitlines()
    step = current_step()
    for line in lines:
        if step is not None and step.window is not None:
            # inside the window, so the traceback shows under the failed row's gutter
            step.window.wrote(line)
        else:
            console.err.print(line, markup=False, highlight=False, emoji=False)


def _say_loose(message: str) -> None:
    console.err.print(message, style=BLUE, markup=False, highlight=False, emoji=False)


def _run_step(ctx: Context, step: Step) -> None:
    # a dry run changes nothing on the machine, so it neither waits nor makes others wait
    if step.machine_lock is None or ctx.dry_run:
        step.run()
        return
    row = current_step()
    # a row held until its step ends would show the waiting line only when the wait is over
    held = row is not None and row.window is not None and not row.window.live
    # taken inside the step's row, so the wait shows there and counts in its time
    with machine_lock(step.machine_lock, say=_say_loose if held else None):
        step.run()


def _call(ctx: Context, step: Step) -> None:
    try:
        _run_step(ctx, step)
    except (typer.Exit, SystemExit):
        raise
    except Exception as exc:
        _report(exc)
        raise


def _run_alone(ctx: Context, name: str, step: Step, *, name_width: int) -> int:
    # -v shows every step's full output, and a step that may prompt keeps the terminal
    collapse = ctx.verbosity == 0 and not step.interactive
    try:
        with ctx.step(name, collapse=collapse, name_width=name_width):
            _call(ctx, step)
    except (typer.Exit, SystemExit, Exception) as exc:
        # the same reading as the step's own row
        return exit_code_of(exc)
    return 0


def _batches(selected: Sequence[PlannedStep]) -> list[list[PlannedStep]]:
    # neighbouring parallel steps of one priority run together; any other step is a barrier
    batches: list[list[PlannedStep]] = []
    for item in selected:
        last = batches[-1][-1] if batches else None
        if (
            last is not None
            and item.step.parallel
            and last.step.parallel
            and item.step.resolved_priority == last.step.resolved_priority
        ):
            batches[-1].append(item)
        else:
            batches.append([item])
    return batches


def _workers(concurrency: int, batch_size: int) -> int:
    if concurrency == 0:
        # under foreach, auto takes the share foreach gave this process, not every CPU
        budget = os.environ.get(ENV__BAKE_CONCURRENCY_BUDGET, "")
        if budget.isdecimal() and int(budget) > 0:
            return min(int(budget), batch_size)
        # process_cpu_count (Python 3.13) counts the CPUs this process may use
        concurrency = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    return min(concurrency, batch_size)


def _run_one(
    ctx: Context,
    item: PlannedStep,
    result: StepsResult,
    *,
    name_width: int,
    around: StepAround | None,
) -> None:
    try:
        with around(item) if around is not None else nullcontext():
            code = _run_alone(ctx, item.name, item.step, name_width=name_width)
    except KeyboardInterrupt:
        result.failed.append((item.name, _INTERRUPTED_EXIT_CODE))
        raise
    if code:
        result.failed.append((item.name, code))
    else:
        result.passed.append(item.name)


def _run_together(
    ctx: Context,
    batch: Sequence[PlannedStep],
    result: StepsResult,
    *,
    workers: int,
    fail_fast: bool,
    name_width: int,
    around: StepAround | None,
) -> None:
    stop = threading.Event()
    # None while a step runs; a step that never started has no entry
    codes: dict[str, int | None] = {}

    def work(display: StepBatch, item: PlannedStep) -> None:
        if stop.is_set():
            return
        codes[item.name] = None
        code = 0
        try:
            with (
                ctx.in_thread(),
                around(item) if around is not None else nullcontext(),
                display.step(item.name),
            ):
                try:
                    _call(ctx, item.step)
                except BaseException as exc:
                    code = exit_code_of(exc)
                    # set before the row ends, so no worker starts a step after this failure shows
                    if fail_fast and code:
                        stop.set()
                    raise
        except (typer.Exit, SystemExit, Exception):
            pass
        codes[item.name] = code

    executor = ThreadPoolExecutor(max_workers=workers)
    names = [item.name for item in batch]
    ended = codes
    try:
        # -v shows every step's full output
        with StepBatch(names, collapse=ctx.verbosity == 0, name_width=name_width) as display:
            try:
                for future in [executor.submit(work, display, item) for item in batch]:
                    _wait_interruptibly(future.result)
            except KeyboardInterrupt:
                stop.set()
                # read before the display ends the running commands, which then exit non-zero
                ended = dict(codes)
                executor.shutdown(wait=False, cancel_futures=True)
                raise
        executor.shutdown()
    finally:
        for name in names:
            if name not in ended:
                # skipped counts only steps never started after a fail-fast stop
                result.skipped.append(name)
            elif code := ended[name]:
                result.failed.append((name, code))
            elif ended[name] is None:
                result.failed.append((name, _INTERRUPTED_EXIT_CODE))
            else:
                result.passed.append(name)


def run_steps(
    ctx: Context,
    plan: Sequence[PlannedStep],
    *,
    fail_fast: bool,
    concurrency: int = 0,
    around: StepAround | None = None,
) -> StepsResult:
    selected = [item for item in plan if item.selected]
    # one width for every row of the run
    name_width = max((len(item.name) for item in selected), default=0)
    result = StepsResult()
    t0 = time.monotonic()
    try:
        for batch in _batches(selected):
            workers = _workers(concurrency, len(batch))
            if fail_fast and result.failed:
                # skipped counts only steps never started after a fail-fast stop
                result.skipped += [item.name for item in batch]
            elif workers == 1 or ctx.dry_run:
                # a dry run starts no command, and its lines print in plan order
                for item in batch:
                    if fail_fast and result.failed:
                        result.skipped.append(item.name)
                    else:
                        _run_one(ctx, item, result, name_width=name_width, around=around)
            else:
                _run_together(
                    ctx,
                    batch,
                    result,
                    workers=workers,
                    fail_fast=fail_fast,
                    name_width=name_width,
                    around=around,
                )
    except KeyboardInterrupt:
        seen = {*result.passed, *result.skipped, *(name for name, _ in result.failed)}
        result.skipped += [item.name for item in selected if item.name not in seen]
        result.seconds = time.monotonic() - t0
        result.interrupted = True
        # raised, not returned: a caller that ignores the result must still stop on Ctrl-C
        raise StepsInterrupted(result) from None
    result.seconds = time.monotonic() - t0
    return result


def _tally_message(command: str, result: StepsResult) -> str:
    counts = [f"[green]{len(result.passed)} passed[/green]"]
    if result.failed:
        counts.append(f"[red]{len(result.failed)} failed[/red]")
    if result.skipped:
        counts.append(f"[yellow]{len(result.skipped)} skipped[/yellow]")
    first = (
        f"{escape(command)}  {', '.join(counts)}[dim] in {format_duration(result.seconds)}[/dim]"
    )
    if result.interrupted:
        first += " (interrupted)"
    lines = [first]
    lines += [
        f"  [red]{MARKS.fail}[/red] [bold]{escape(name)}[/bold][dim] (exit {code})[/dim]"
        for name, code in result.failed
    ]
    return "\n".join(lines)


def add_tally(summary: RunSummary, command: str, result: StepsResult) -> None:
    message = _tally_message(command, result)
    if result.failed or result.interrupted:
        summary.error(message)
    else:
        summary.success(message)


def run_stepped_command(
    ctx: Context,
    command: str,
    plan: Sequence[PlannedStep],
    stages: type[IntEnum],
    *,
    show_plan: bool,
    fail_fast: bool,
    concurrency: int = 0,
    around: StepAround | None = None,
) -> None:
    if show_plan:
        console.echo(
            "\n".join(describe_plan(plan, stages)), markup=False, highlight=False, emoji=False
        )
        return
    result: StepsResult | None = None
    try:
        result = run_steps(ctx, plan, fail_fast=fail_fast, concurrency=concurrency, around=around)
    except StepsInterrupted as exc:
        result = exc.result
        raise
    finally:
        # a dry run ran nothing, so it has no result to report
        if result is not None and not ctx.dry_run:
            add_tally(ctx.summary, command, result)
    if result.failed:
        raise typer.Exit(1)
