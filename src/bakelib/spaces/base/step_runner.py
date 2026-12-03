import re
import threading
import time
import traceback
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from enum import IntEnum
from fnmatch import fnmatchcase

import typer
from rich.markup import escape
from rich.text import Text

from bake import Context
from bake.ui import console
from bake.ui.look import MARKS, RowStatus, format_duration, supports_unicode
from bake.ui.run.main import wait_interruptibly
from bake.ui.run.step import (
    _INDENT,
    INTERRUPTED_EXIT_CODE,
    current_step,
    exit_code_of,
    mark_step,
)
from bake.ui.run.step_batch import StepBatch
from bake.ui.style import BLUE
from bake.ui.summary import RunSummary, StepsResult
from bakelib.utils._concurrency import auto_concurrency

from .machine_lock import machine_lock
from .steps import Skip, Step, Steps, StepsError, StepT, Warn, _suggest

__all__ = [
    "PlannedStep",
    "SteppedPlan",
    "StepsInterrupted",
    "StepsResult",
    "add_tally",
    "describe_checkpoint_plan",
    "describe_plan",
    "plan_stepped_or_exit",
    "plan_steps",
    "plan_steps_or_exit",
    "run_stepped",
    "run_stepped_command",
    "run_steps",
]

WARNING_OUTPUT_LINES = 10
_ERROR_LINE = re.compile(r"\berror\b", re.IGNORECASE)


@dataclass(frozen=True)
class PlannedStep:
    name: str
    step: Step
    selected: bool
    # the batch it shares with its neighbours; without one, its priority groups it
    batch: int | None = None
    # what the step wrote it waits for (after= and extend), not what declared order adds
    waits_for: tuple[str, ...] = ()
    # out of the selected tiers: the tally counts it as not run
    tier_left_out: bool = False


# around the row, not inside it: what it prints must not fold into a passing step
StepAround = Callable[[PlannedStep], AbstractContextManager[None]]


def _no_around(_item: PlannedStep) -> AbstractContextManager[None]:
    return nullcontext()


@dataclass(slots=True)
class RowWidth:
    # grows when a step's nested rows are wider, so the rows after them line up too
    value: int = 0


class StepsInterrupted(KeyboardInterrupt):
    def __init__(self, result: StepsResult) -> None:
        super().__init__()
        self.result = result


def _selection(
    names: Collection[str],
    *,
    tiers: Collection[str] | None,
    include: Sequence[str] | None,
    exclude: Sequence[str] | None,
) -> Callable[[str, Step], bool]:
    include, exclude = include or [], exclude or []
    for option, patterns in (("include", include), ("exclude", exclude)):
        for pattern in patterns:
            if not any(fnmatchcase(name, pattern) for name in names):
                raise StepsError(
                    f"--{option} {pattern!r} matches no step. "
                    f"Existing steps: {', '.join(names) or '(none)'}."
                )

    def selected(name: str, step: Step) -> bool:
        if tiers is not None and step.tier not in tiers:
            return False
        if include and not any(fnmatchcase(name, pattern) for pattern in include):
            return False
        return not any(fnmatchcase(name, pattern) for pattern in exclude)

    return selected


def plan_steps(
    steps: Mapping[str, Step],
    *,
    tiers: Collection[str],
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> list[PlannedStep]:
    selected = _selection(list(steps), tiers=tiers, include=include, exclude=exclude)
    planned = [PlannedStep(name, step, selected(name, step)) for name, step in steps.items()]
    # sorted is stable, so steps of one priority keep the collection's order
    return sorted(planned, key=lambda item: item.step.resolved_priority)


def _selected_tiers(
    steps: Steps[Step], *, fast: int, slow: int, tier: Sequence[str] | None
) -> tuple[str, ...] | None:
    if not steps.tiers:
        if tier:
            raise StepsError("This command has no tiers, so --tier cannot apply.")
        return None
    if tier:
        if fast or slow:
            raise StepsError("--tier picks tiers outright, so -s and -f cannot be used with it.")
        for name in tier:
            if name not in steps.tiers:
                raise StepsError(
                    f"No tier named {name!r}.{_suggest(name, steps.tiers)} "
                    f"Tiers: {', '.join(steps.tiers)}."
                )
        return tuple(name for name in steps.tiers if name in tier)
    # each -s reaches one tier higher, each -f one lower, never past either end
    top = steps.tiers.index(steps.default_tier) + slow - fast
    return steps.tiers[: max(0, min(top, len(steps.tiers) - 1)) + 1]


def _plan_by_checkpoint(
    steps: Steps[Step],
    *,
    tiers: Collection[str] | None = None,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> list[PlannedStep]:
    # ordered first, so a placement error shows before a misspelt --include
    order = steps.run_order()
    # a step named by --include runs whatever its tier
    by_tier = None if include else tiers
    selected = _selection(list(steps), tiers=by_tier, include=include, exclude=exclude)
    return [
        PlannedStep(
            name,
            steps[name],
            selected(name, steps[name]),
            batch=index,
            waits_for=steps.waits_for(name),
            tier_left_out=by_tier is not None and steps[name].tier not in by_tier,
        )
        for index, batch in enumerate(order)
        for name in batch
    ]


def _describe_tiers(tiers: Sequence[str], selected: Collection[str] | None) -> Text:
    line = Text()
    line.append("TIERS", style="dim")
    if selected is None:
        line.append(
            f"  {', '.join(tiers)}  (--include picks the steps, whatever their tier)", style="dim"
        )
        return line
    on, off = ("\u25cf", "\u25cb") if supports_unicode() else ("*", "-")
    for tier in tiers:
        chosen = tier in selected
        line.append("  ")
        line.append(f"{on if chosen else off} {tier}", style="bold" if chosen else "dim")
    return line


def plan_steps_or_exit(
    get_steps: Callable[[], Mapping[str, Step]],
    *,
    tiers: Collection[str],
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> list[PlannedStep]:
    try:
        return plan_steps(get_steps(), tiers=tiers, include=include, exclude=exclude)
    except StepsError as exc:
        # a misspelt step name is the user's to fix: one line that lists the names, no traceback
        console.error(str(exc), **console.VERBATIM)
        raise typer.Exit(2) from None


def _stage_name(priority: int, stages: type[IntEnum]) -> str:
    # a tie goes to the later stage: anchor steps sit five below theirs
    stage = min(stages, key=lambda s: (abs(priority - s), -s))
    offset = priority - stage
    return stage.name if not offset else f"{stage.name}{offset:+d}"


def _how_it_runs(step: Step) -> str:
    if step.interactive:
        return "interactive"
    return "parallel" if step.parallel else "alone"


def describe_plan(plan: Sequence[PlannedStep], stages: type[IntEnum]) -> list[str]:
    rows = [("STEP", "TIER", "PRIORITY", "STAGE", "RUNS", "LOCK", "SELECTED")]
    rows += [
        (
            item.name,
            item.step.tier or "-",
            str(item.step.resolved_priority),
            _stage_name(item.step.resolved_priority, stages),
            _how_it_runs(item.step),
            item.step.machine_lock or "-",
            "yes" if item.selected else "no",
        )
        for item in plan
    ]
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def _brackets(plan: Sequence[PlannedStep]) -> list[str]:
    top, middle, bottom = ("\u250c", "\u2502", "\u2514") if supports_unicode() else ("/", "|", "\\")

    def together(first: int, second: int) -> bool:
        if not 0 <= first < second < len(plan):
            return False
        return plan[first].batch is not None and plan[first].batch == plan[second].batch

    brackets = []
    for index in range(len(plan)):
        above, below = together(index - 1, index), together(index, index + 1)
        brackets.append(middle if above and below else bottom if above else top if below else " ")
    return brackets


def describe_checkpoint_plan(
    plan: Sequence[PlannedStep], checkpoints: Sequence[str], tiers: Sequence[str] = ()
) -> Text:
    locked = any(item.step.machine_lock for item in plan)
    header = [
        *(["CHECKPOINT"] if checkpoints else []),
        "  STEP",
        *(["TIER"] if tiers else []),
        "WAITS FOR",
        *(["LOCK"] if locked else []),
        "SELECTED",
    ]
    rows: list[list[str]] = []
    shown = None
    for item, bracket in zip(plan, _brackets(plan), strict=True):
        rows.append(
            [
                # named once, where its steps begin
                *([item.step.at or "" if item.step.at != shown else ""] if checkpoints else []),
                f"{bracket} {item.name}",
                *([item.step.tier or "-"] if tiers else []),
                ", ".join(item.waits_for) or "-",
                *([item.step.machine_lock or "-"] if locked else []),
                "yes" if item.selected else "no",
            ]
        )
        shown = item.step.at
    widths = [max(len(row[i]) for row in (header, *rows)) for i in range(len(header))]
    step_column = header.index("  STEP")
    waits_column = header.index("WAITS FOR")
    chosen = {item.name for item in plan if item.selected}
    lines = [Text("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(header)), style="dim")]
    for item, row in zip(plan, rows, strict=True):
        line = Text()
        name_start = 0
        for column, cell in enumerate(row):
            padding = " " * (widths[column] - len(cell) + 2)
            if column < step_column:
                line.append(cell, style=BLUE)
            elif column == step_column:
                line.append(cell[:2], style=BLUE)
                name_start = len(line)
                line.append(cell[2:], style="bold")
            elif column == waits_column and cell != "-":
                for index, waited in enumerate(item.waits_for):
                    line.append(", " if index else "")
                    # a waited-for step that will not run costs nothing: dim
                    line.append(waited, style="" if waited in chosen else "dim")
            else:
                line.append(cell, style="dim" if cell == "-" else "")
            line.append(padding)
        if not item.selected:
            # a step left out reads like a skipped row; checkpoint and bracket belong to the group
            line.stylize("dim", name_start)
        lines.append(line)
    for line in lines:
        line.rstrip()
    return Text("\n").join(lines)


def _show_traceback(exc: Exception) -> None:
    # a step that raises is a failed step, so its traceback is printed here or never
    lines = "".join(traceback.format_exception(exc)).rstrip().splitlines()
    step = current_step()
    for line in lines:
        if step is not None and step.window is not None:
            # inside the window, so the traceback shows under the failed row's gutter
            step.window.wrote(line)
        else:
            console.err.print(line, **console.VERBATIM)


def _say_outside_the_row(message: str) -> None:
    console.err.print(message, style=BLUE, **console.VERBATIM)


def warning_output(output: str) -> list[str]:
    # split on newlines only: a progress bar redraws with \r, and only its last state showed
    frames = [line.rsplit("\r", 1)[-1].rstrip() for line in output.split("\n")]
    # colour codes stay: the summary prints the output dimmed in its own colours
    lines = [line for line in frames if _visible(line).strip()]
    # the lines before the first error are usually progress; without one, the end says why
    tail = max(0, len(lines) - WARNING_OUTPUT_LINES)
    start = next((i for i, line in enumerate(lines) if _ERROR_LINE.search(_visible(line))), tail)
    kept = lines[start : start + WARNING_OUTPUT_LINES]
    if hidden := len(lines) - start - len(kept):
        kept.append(f"{MARKS.ellipsis} {hidden} more line{'s' if hidden > 1 else ''}")
    return kept


def _visible(line: str) -> str:
    return Text.from_ansi(line).plain


def _report(ctx: Context, outcome: object) -> None:
    match outcome:
        case Skip(reason=reason):
            mark_step("skipped", reason)
        case Warn(message=message, output=output, hint=hint):
            # called inside the step's own row, so its name is the one this command's tally counts
            row = current_step()
            ctx.summary.warning(
                "\n".join([message, *([hint] if hint else [])]),
                markup=False,
                output=tuple(warning_output(output)),
                under=row.name if row is not None else None,
            )
        case _:
            pass


def _run_step(ctx: Context, step: Step, stop: threading.Event | None = None) -> None:
    # a dry run changes nothing on the machine, so it neither waits nor makes others wait
    if step.machine_lock is None or ctx.dry_run:
        _report(ctx, step.run())
        return
    row = current_step()
    # a row held until its step ends would show the waiting line only when the wait is over
    held = row is not None and row.window is not None and not row.window.live
    # taken inside the step's row, so the wait shows there and counts in its time
    say = _say_outside_the_row if held else None
    with machine_lock(step.machine_lock, say=say, stop=stop):
        _report(ctx, step.run())


def _row_status() -> RowStatus:
    row = current_step()
    return row.status if row is not None else "passed"


def _record(result: StepsResult, name: str, code: int, status: RowStatus) -> None:
    if code:
        result.failed.append((name, code))
    elif status == "warned":
        result.warned.append(name)
    elif status == "skipped":
        result.skipped.append(name)
    else:
        result.passed.append(name)


def _run_step_showing_its_traceback(
    ctx: Context, step: Step, stop: threading.Event | None = None
) -> None:
    try:
        _run_step(ctx, step, stop)
    except (typer.Exit, SystemExit):
        raise
    except Exception as exc:
        _show_traceback(exc)
        raise


def _run_alone(ctx: Context, name: str, step: Step, *, width: RowWidth) -> tuple[int, RowStatus]:
    # a folded row would hide the prompt of a step that may ask
    collapse = ctx.verbosity == 0 and not step.interactive
    row = None
    try:
        with ctx.step(name, collapse=collapse, name_width=width.value):
            row = current_step()
            _run_step_showing_its_traceback(ctx, step)
            status = _row_status()
    except (typer.Exit, SystemExit, Exception) as exc:
        # the same reading as the step's own row
        return exit_code_of(exc), "passed"
    finally:
        if row is not None:
            width.value = max(width.value, row.name_width)
    return 0, status


def _batch_key(item: PlannedStep) -> int:
    return item.batch if item.batch is not None else item.step.resolved_priority


def _batches(selected: Sequence[PlannedStep]) -> list[list[PlannedStep]]:
    # neighbouring parallel steps of one priority run together; any other step is a barrier
    batches: list[list[PlannedStep]] = []
    for item in selected:
        last = batches[-1][-1] if batches else None
        if (
            last is not None
            and item.step.parallel
            and last.step.parallel
            and _batch_key(item) == _batch_key(last)
        ):
            batches[-1].append(item)
        else:
            batches.append([item])
    return batches


def _around_failed(exc: BaseException) -> int:
    # no row was open to show it: the step never started, or had already ended
    if isinstance(exc, Exception) and not isinstance(exc, typer.Exit):
        _show_traceback(exc)
    return exit_code_of(exc) or 1


def _run_one(
    ctx: Context,
    item: PlannedStep,
    result: StepsResult,
    *,
    width: RowWidth,
    around: StepAround,
) -> None:
    status: RowStatus = "passed"
    try:
        with around(item):
            code, status = _run_alone(ctx, item.name, item.step, width=width)
    except KeyboardInterrupt:
        result.failed.append((item.name, INTERRUPTED_EXIT_CODE))
        raise
    except (typer.Exit, SystemExit, Exception) as exc:
        code = _around_failed(exc)
    _record(result, item.name, code, status)


def _run_together(
    ctx: Context,
    batch: Sequence[PlannedStep],
    result: StepsResult,
    *,
    workers: int,
    fail_fast: bool,
    name_width: int,
    around: StepAround,
) -> None:
    stop = threading.Event()
    # None while a step runs; a step that never started has no entry
    codes: dict[str, int | None] = {}
    statuses: dict[str, RowStatus] = {}

    def run_in_row(display: StepBatch, item: PlannedStep) -> int:
        try:
            with display.step(item.name):
                try:
                    _run_step_showing_its_traceback(ctx, item.step, stop)
                    statuses[item.name] = _row_status()
                except BaseException as exc:
                    # set before the row ends, so no worker starts a step after this failure shows
                    if fail_fast and exit_code_of(exc):
                        stop.set()
                    raise
        except (typer.Exit, SystemExit, Exception) as exc:
            return exit_code_of(exc)
        return 0

    def work(display: StepBatch, item: PlannedStep) -> None:
        if stop.is_set():
            return
        codes[item.name] = None
        try:
            with ctx.in_thread(), around(item):
                code = run_in_row(display, item)
        except (typer.Exit, SystemExit, Exception) as exc:
            code = _around_failed(exc)
        if fail_fast and code:
            stop.set()
        codes[item.name] = code

    executor = ThreadPoolExecutor(max_workers=workers)
    names = [item.name for item in batch]
    codes_at_interrupt: dict[str, int | None] | None = None
    try:
        with StepBatch(names, collapse=ctx.verbosity == 0, name_width=name_width) as display:
            try:
                for future in [executor.submit(work, display, item) for item in batch]:
                    wait_interruptibly(future.result)
            except KeyboardInterrupt:
                stop.set()
                # read before the display ends the running commands, which then exit non-zero
                codes_at_interrupt = dict(codes)
                executor.shutdown(wait=False, cancel_futures=True)
                raise
        executor.shutdown()
    finally:
        final = codes if codes_at_interrupt is None else codes_at_interrupt
        for name in names:
            if name not in final:
                result.skipped.append(name)
            elif (code := final[name]) is None:
                result.failed.append((name, INTERRUPTED_EXIT_CODE))
            else:
                _record(result, name, code, statuses.get(name, "passed"))


def row_name_width(plan: Sequence[PlannedStep]) -> int:
    # one width for every row of the run, nested rows sitting one indent in
    return max(
        (
            max([len(item.name), *(_INDENT + len(row) for row in item.step.nested_rows)])
            for item in plan
            if item.selected
        ),
        default=0,
    )


def run_steps(
    ctx: Context,
    plan: Sequence[PlannedStep],
    *,
    fail_fast: bool,
    concurrency: int = 0,
    around: StepAround = _no_around,
    name_width: RowWidth | None = None,
) -> StepsResult:
    selected = [item for item in plan if item.selected]
    width = name_width if name_width is not None else RowWidth(row_name_width(plan))
    result = StepsResult(not_run=[item.name for item in plan if item.tier_left_out])
    t0 = time.monotonic()
    try:
        for batch in _batches(selected):
            workers = min(concurrency or auto_concurrency(), len(batch))
            if fail_fast and result.failed:
                result.skipped += [item.name for item in batch]
            elif workers == 1 or ctx.dry_run:
                # a dry run starts no command, and its lines print in plan order
                for item in batch:
                    if fail_fast and result.failed:
                        result.skipped.append(item.name)
                    else:
                        _run_one(ctx, item, result, width=width, around=around)
            else:
                _run_together(
                    ctx,
                    batch,
                    result,
                    workers=workers,
                    fail_fast=fail_fast,
                    name_width=width.value,
                    around=around,
                )
    except KeyboardInterrupt:
        seen = {
            *result.passed,
            *result.warned,
            *result.skipped,
            *(name for name, _ in result.failed),
        }
        result.skipped += [item.name for item in selected if item.name not in seen]
        result.seconds = time.monotonic() - t0
        result.interrupted = True
        # raised, not returned: a caller that ignores the result must still stop on Ctrl-C
        raise StepsInterrupted(result) from None
    result.seconds = time.monotonic() - t0
    return result


def _tally_message(command: str, result: StepsResult) -> str:
    counts = [f"[green]{len(result.passed)} passed[/green]"]
    if result.warned:
        counts.append(f"[yellow]{len(result.warned)} warned[/yellow]")
    if result.failed:
        counts.append(f"[red]{len(result.failed)} failed[/red]")
    if result.skipped:
        counts.append(f"[yellow]{len(result.skipped)} skipped[/yellow]")
    if result.not_run:
        counts.append(f"[dim]{len(result.not_run)} not run[/dim]")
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
    summary.tally(_tally_message(command, result), result)


def run_stepped_command(
    ctx: Context,
    command: str,
    plan: Sequence[PlannedStep],
    stages: type[IntEnum],
    *,
    show_plan: bool,
    fail_fast: bool,
    concurrency: int = 0,
    around: StepAround = _no_around,
    then: Callable[[StepsResult], None] | None = None,
    name_width: RowWidth | None = None,
) -> None:
    if show_plan:
        console.echo("\n".join(describe_plan(plan, stages)), **console.VERBATIM)
        return
    result: StepsResult | None = None
    try:
        try:
            result = run_steps(
                ctx,
                plan,
                fail_fast=fail_fast,
                concurrency=concurrency,
                around=around,
                name_width=name_width,
            )
        except StepsInterrupted as exc:
            result = exc.result
            raise
        finally:
            # also after an interrupt or a failure: it may have steps of its own to count
            if result is not None and then is not None:
                then(result)
    finally:
        # a dry run ran nothing, so it has no result to report
        if result is not None and not ctx.dry_run:
            add_tally(ctx.summary, command, result)
    if result.failed:
        raise typer.Exit(1)


@dataclass(frozen=True)
class SteppedPlan:
    steps: Steps[Step]
    planned: list[PlannedStep]
    # None when no tier filter applies: no tiers, or --include picks the steps
    tiers: tuple[str, ...] | None

    def show(self) -> None:
        table = describe_checkpoint_plan(self.planned, self.steps.checkpoints, self.steps.tiers)
        if self.steps.tiers:
            table = Text("\n\n").join([_describe_tiers(self.steps.tiers, self.tiers), table])
        console.echo(table, **console.VERBATIM)


def plan_stepped_or_exit(
    get_steps: Callable[[], Steps[StepT]],
    *,
    fast: int = 0,
    slow: int = 0,
    tier: Sequence[str] | None = None,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> SteppedPlan:
    try:
        steps = get_steps()
        tiers = _selected_tiers(steps, fast=fast, slow=slow, tier=tier)  # ty: ignore[invalid-argument-type]
        planned = _plan_by_checkpoint(steps, tiers=tiers, include=include, exclude=exclude)  # ty: ignore[invalid-argument-type]
    except StepsError as exc:
        # every placement and selection error shows here, before any step runs: one line
        console.error(str(exc), **console.VERBATIM)
        raise typer.Exit(2) from None
    return SteppedPlan(steps, planned, None if include else tiers)  # ty: ignore[invalid-argument-type]


def run_stepped(
    ctx: Context,
    command: str,
    get_steps: Callable[[], Steps[StepT]],
    *,
    fast: int = 0,
    slow: int = 0,
    tier: Sequence[str] | None = None,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    plan: bool = False,
    fail_fast: bool = False,
    concurrency: int = 0,
    around: StepAround = _no_around,
) -> None:
    stepped = plan_stepped_or_exit(
        get_steps, fast=fast, slow=slow, tier=tier, include=include, exclude=exclude
    )
    if plan:
        stepped.show()
        return
    planned = stepped.planned
    run_stepped_command(
        ctx,
        command,
        planned,
        IntEnum,
        show_plan=False,
        fail_fast=fail_fast,
        concurrency=concurrency,
        around=around,
    )
