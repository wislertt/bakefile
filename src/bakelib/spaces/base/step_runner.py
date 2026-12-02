import time
import traceback
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum
from fnmatch import fnmatchcase

import typer
from rich.markup import escape

from bake import Context
from bake.ui import console
from bake.ui.look import MARKS, format_duration
from bake.ui.run.step import current_step, exit_code_of
from bake.ui.summary import RunSummary

from .machine_lock import machine_lock
from .steps import Step

__all__ = [
    "PlannedStep",
    "StepsInterrupted",
    "StepsResult",
    "add_tally",
    "describe_plan",
    "plan_steps",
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


def _run_step(ctx: Context, step: Step) -> None:
    # a dry run changes nothing on the machine, so it neither waits nor makes others wait
    if step.machine_lock is None or ctx.dry_run:
        step.run()
        return
    # taken inside the step's row, so the wait shows there and counts in its time
    with machine_lock(step.machine_lock):
        step.run()


def _run_alone(ctx: Context, name: str, step: Step, *, name_width: int) -> int:
    # -v shows every step's full output, and a step that may prompt keeps the terminal
    collapse = ctx.verbosity == 0 and not step.interactive
    try:
        with ctx.step(name, collapse=collapse, name_width=name_width):
            try:
                _run_step(ctx, step)
            except (typer.Exit, SystemExit):
                raise
            except Exception as exc:
                _report(exc)
                raise
    except (typer.Exit, SystemExit, Exception) as exc:
        # the same reading as the step's own row
        return exit_code_of(exc)
    return 0


def run_steps(ctx: Context, plan: Sequence[PlannedStep], *, fail_fast: bool) -> StepsResult:
    selected = [item for item in plan if item.selected]
    # one width for every row of the run
    name_width = max((len(item.name) for item in selected), default=0)
    result = StepsResult()
    t0 = time.monotonic()
    for index, item in enumerate(selected):
        if fail_fast and result.failed:
            # skipped counts only steps never started after a fail-fast stop
            result.skipped.append(item.name)
            continue
        try:
            code = _run_alone(ctx, item.name, item.step, name_width=name_width)
        except KeyboardInterrupt:
            result.failed.append((item.name, _INTERRUPTED_EXIT_CODE))
            result.skipped += [rest.name for rest in selected[index + 1 :]]
            result.seconds = time.monotonic() - t0
            result.interrupted = True
            # raised, not returned: a caller that ignores the result must still stop on Ctrl-C
            raise StepsInterrupted(result) from None
        if code:
            result.failed.append((item.name, code))
        else:
            result.passed.append(item.name)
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
