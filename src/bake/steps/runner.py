import re
import textwrap
import threading
import time
import traceback
from collections.abc import Callable, Collection, Generator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import groupby
from typing import Any, Generic, Unpack

import typer
from rich.markup import escape
from rich.text import Text
from typing_extensions import TypedDict

from bake._typer_compat import ClickException
from bake.cli.common.context import Context
from bake.cli.common.debug_command import DebugCommandError
from bake.steps.machine_lock import machine_lock
from bake.steps.steps import ContextSpan, Skip, Step, Steps, StepsError, StepT, Warn, name_hint
from bake.ui import console
from bake.ui.look import (
    MARKS,
    RowName,
    RowStatus,
    format_duration,
    rerun_message,
    supports_unicode,
)
from bake.ui.run.main import wait_interruptibly
from bake.ui.run.step import (
    INTERRUPTED_EXIT_CODE,
    ROW_INDENT,
    Window,
    current_step,
    exit_code_of,
    mark_step,
    step_depth,
)
from bake.ui.run.step_batch import StepBatch
from bake.ui.style import BLUE
from bake.ui.summary import RunSummary, StepsResult
from bake.utils._concurrency import auto_concurrency

__all__ = [
    "PlannedStep",
    "StepRunOptions",
    "StepSelectionKwargs",
    "SteppedPlan",
    "StepsResult",
    "add_tally",
    "describe_phase_plan",
    "plan_stepped_or_exit",
    "run_stepped",
    "run_stepped_command",
    "run_steps",
    "tally_message",
]

WARNING_OUTPUT_LINES = 10
_STEP_COLUMN = "  STEP"
_WAITS_COLUMN = "WAITS FOR"
_HELP_COLUMN = "HELP"
# below this the terminal wraps the line itself
_MIN_HELP_WIDTH = 20
_ERROR_LINE = re.compile(r"\berror\b", re.IGNORECASE)


@dataclass(frozen=True)
class PlannedStep:
    name: str
    step: Step
    selected: bool
    # its run_order batch: neighbouring parallel steps run together only when it matches
    batch: int
    # what the step wrote it waits for (after= and extend), not what declared order adds
    waits_for: tuple[str, ...] = ()
    # out of the selected tiers: the tally counts it as not run
    tier_left_out: bool = False


@dataclass(frozen=True, kw_only=True)
class StepRunOptions:
    fail_fast: bool = False
    concurrency: int = 0


@dataclass(slots=True)
class RowWidth:
    # grows when a step's nested rows are wider, so the rows after them line up too
    value: int = 0


def _check_patterns(names: Collection[str], include: Sequence[str], exclude: Sequence[str]) -> None:
    for option, patterns in (("include", include), ("exclude", exclude)):
        for pattern in patterns:
            if not any(fnmatchcase(name, pattern) for name in names):
                raise StepsError(
                    f"--{option} {pattern!r} matches no step."
                    f"{name_hint(pattern, names, 'Existing steps')}"
                )


def _matches(name: str, patterns: Sequence[str]) -> bool:
    return any(fnmatchcase(name, pattern) for pattern in patterns)


class StepSelectionKwargs(TypedDict, total=False):
    fast: int
    slow: int
    tier: Sequence[str] | None
    all_tiers: bool
    no_tiers: bool
    include: Sequence[str] | None
    exclude: Sequence[str] | None


def _check_no_tiers(command: str, selection: StepSelectionKwargs) -> None:
    if not selection.get("no_tiers", False):
        return
    tier_flags = ("fast", "slow", "tier", "all_tiers")
    if any(selection.get(flag) for flag in tier_flags):
        raise StepsError(
            "--no-tiers starts from no steps, so -s, -f, --tier and -a cannot be used with it."
        )
    if not selection.get("include"):
        # a mistyped `bake deploy -n` lands here, so the line says where the dry run flag goes
        raise StepsError(
            "--no-tiers selects no step. Add --include NAME, "
            f"or for a dry run put -n before the command: bake -n {command}."
        )


def _selected_tiers(steps: Steps[StepT], selection: StepSelectionKwargs) -> tuple[str, ...] | None:
    fast = selection.get("fast", 0)
    slow = selection.get("slow", 0)
    tier = selection.get("tier")
    all_tiers = selection.get("all_tiers", False)
    if selection.get("no_tiers", False):
        return ()
    if all_tiers and (fast or slow or tier):
        raise StepsError(
            "--all-tiers picks every tier, so -s, -f and --tier cannot be used with it."
        )
    if not steps.tiers:
        if tier:
            raise StepsError("This command has no tiers, so --tier cannot apply.")
        return None
    if tier:
        if fast or slow:
            raise StepsError("--tier picks tiers outright, so -s and -f cannot be used with it.")
        for name in tier:
            steps.require_tier(name)
        return tuple(name for name in steps.tiers if name in tier)
    if all_tiers:
        return steps.tiers
    # each -s reaches one tier higher, each -f one lower, never past either end
    top = steps.tiers.index(steps.default_tier) + slow - fast
    return steps.tiers[: max(0, min(top, len(steps.tiers) - 1)) + 1]


def _plan_by_phase(
    steps: Steps[StepT],
    *,
    tiers: Collection[str] | None = None,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
) -> list[PlannedStep]:
    # ordered first, so a placement error shows before a misspelt --include
    order = steps.run_order()
    include, exclude = include or [], exclude or []
    _check_patterns(list(steps), include, exclude)
    planned: list[PlannedStep] = []
    selected: set[str] = set()
    for index, batch in enumerate(order):
        for name in batch:
            step = steps[name]
            # the tiers pick a base, --include adds to it whatever the tier, --exclude wins
            kept = (
                tiers is None
                or any(tier in tiers for tier in step.tiers)
                or _matches(name, include)
                or (step.companion and not selected.isdisjoint(steps.waits_for(name)))
            )
            if kept and not _matches(name, exclude):
                selected.add(name)
            planned.append(
                PlannedStep(
                    name,
                    step,
                    kept and not _matches(name, exclude),
                    batch=index,
                    waits_for=steps.waits_for(name),
                    tier_left_out=not kept,
                )
            )
    return planned


def _describe_tiers(tiers: Sequence[str], selected: Collection[str]) -> Text:
    line = Text()
    line.append("TIERS", style="dim")
    on, off = ("\u25cf", "\u25cb") if supports_unicode() else ("*", "-")
    for tier in tiers:
        chosen = tier in selected
        line.append("  ")
        line.append(f"{on if chosen else off} {tier}", style="bold" if chosen else "dim")
    return line


def _bracket_marks() -> tuple[str, str, str]:
    return ("\u250c", "\u2502", "\u2514") if supports_unicode() else ("/", "|", "\\")


def _brackets(plan: Sequence[PlannedStep]) -> list[str]:
    top, middle, bottom = _bracket_marks()

    def together(first: int, second: int) -> bool:
        if not 0 <= first < second < len(plan):
            return False
        return plan[first].batch is not None and plan[first].batch == plan[second].batch

    def bracket(above: bool, below: bool) -> str:
        if above:
            return middle if below else bottom
        return top if below else " "

    return [bracket(together(i - 1, i), together(i, i + 1)) for i in range(len(plan))]


def _plan_header(phases: bool, tiers: bool, locked: bool, helped: bool) -> list[str]:
    return [
        *(["PHASE"] if phases else []),
        _STEP_COLUMN,
        *(["TIER"] if tiers else []),
        _WAITS_COLUMN,
        *(["LOCK"] if locked else []),
        "SELECTED",
        *([_HELP_COLUMN] if helped else []),
    ]


def _plan_row(
    item: PlannedStep,
    bracket: str,
    phase: str,
    phases: bool,
    tiers: bool,
    locked: bool,
    helped: bool,
) -> list[str]:
    return [
        *([phase] if phases else []),
        f"{bracket} {item.name}",
        *([", ".join(item.step.tiers) or "-"] if tiers else []),
        ", ".join(item.waits_for) or "-",
        *([item.step.machine_lock or "-"] if locked else []),
        "yes" if item.selected else "no",
        *([item.step.help or ""] if helped else []),
    ]


def _plan_rows(
    plan: Sequence[PlannedStep], phases: bool, tiers: bool, locked: bool, helped: bool
) -> list[list[str]]:
    rows: list[list[str]] = []
    shown = None
    for item, bracket in zip(plan, _brackets(plan), strict=True):
        phase = (item.step.at or "") if item.step.at != shown else ""
        rows.append(_plan_row(item, bracket, phase, phases, tiers, locked, helped))
        shown = item.step.at
    return rows


def _append_waits(line: Text, item: PlannedStep, chosen: Collection[str]) -> None:
    for index, waited in enumerate(item.waits_for):
        line.append(", " if index else "")
        # a waited-for step that will not run costs nothing: dim
        line.append(waited, style="" if waited in chosen else "dim")


def _plan_line(
    item: PlannedStep,
    header: Sequence[str],
    row: Sequence[str],
    widths: Sequence[int],
    chosen: Collection[str],
) -> Text:
    line = Text()
    name_start = 0
    before_step = True
    for title, cell, width in zip(header, row, widths, strict=True):
        if title == _STEP_COLUMN:
            before_step = False
            line.append(cell[:2], style=BLUE)
            name_start = len(line)
            line.append(cell[2:], style="bold")
        elif before_step:
            line.append(cell, style=BLUE)
        elif title == _HELP_COLUMN:
            line.append(cell)
        elif cell == "-":
            line.append(cell, style="dim")
        elif title == _WAITS_COLUMN:
            _append_waits(line, item, chosen)
        else:
            line.append(cell)
        line.append(" " * (width - len(cell) + 2))
    if not item.selected:
        # a step left out reads like a skipped row; phase and bracket belong to the group
        line.stylize("dim", name_start)
    return line


def _selected_inside(span: ContextSpan, plan: Sequence[PlannedStep]) -> list[PlannedStep]:
    return [item for item in plan if item.selected and item.step.at in span.phases]


def _context_places(
    plan: Sequence[PlannedStep], contexts: Sequence[ContextSpan]
) -> tuple[dict[int, list[str]], dict[int, list[str]]]:
    # where a run opens and closes each context: around the batches of its first and last step
    opens: dict[int, list[str]] = {}
    closes: dict[int, list[str]] = {}
    for span in contexts:
        inside = [item.batch for item in _selected_inside(span, plan)]
        if not inside:
            continue
        start = next(i for i, item in enumerate(plan) if item.batch == inside[0])
        end = max(i for i, item in enumerate(plan) if item.batch == inside[-1])
        opens.setdefault(start, []).append(span.name)
        closes.setdefault(end, []).insert(0, span.name)
    return opens, closes


def _with_context_rows(
    plan: Sequence[PlannedStep],
    rows: Sequence[list[str]],
    contexts: Sequence[ContextSpan],
    header: Sequence[str],
) -> list[tuple[PlannedStep | None, list[str]]]:
    opens, closes = _context_places(plan, contexts)
    help_of = {span.name: span.context.help for span in contexts}
    step_column = header.index(_STEP_COLUMN)
    placed: list[tuple[PlannedStep | None, list[str]]] = []

    def context_row(verb: str, name: str) -> list[str]:
        row = [""] * len(header)
        row[step_column] = f"  {verb} {name}"
        return row

    for index, (item, row) in enumerate(zip(plan, rows, strict=True)):
        for name in opens.get(index, []):
            opening = context_row("open", name)
            if header[-1] == _HELP_COLUMN:
                opening[-1] = help_of[name] or ""
            if step_column:
                # an open row before a phase's first step carries the phase's name
                opening[0], row[0] = row[0], ""
            placed.append((None, opening))
        placed.append((item, row))
        placed += [(None, context_row("close", name)) for name in closes.get(index, [])]
    return placed


def _context_line(header: Sequence[str], row: Sequence[str], widths: Sequence[int]) -> Text:
    line = Text()
    for title, cell, width in zip(header, row, widths, strict=True):
        if title == _STEP_COLUMN:
            verb, name = cell.split(maxsplit=1)
            line.append("  ")
            line.append(verb, style=BLUE)
            line.append(" ")
            line.append(name, style="bold")
        else:
            line.append(cell, style="" if title == _HELP_COLUMN else BLUE)
        line.append(" " * (width - len(cell) + 2))
    return line


def _not_opened(span: ContextSpan) -> Text:
    if span.phases[0] is None:
        where = ""
    else:
        where = f" in {span.describe()}" if len(span.phases) == 1 else f" from {span.describe()}"
    line = Text(span.name, style="bold")
    line.append(f" is not opened: no step{where} is selected.", style="dim")
    return line


def _wrapped_help(cell: str, width: int) -> list[str]:
    if len(cell) <= width:
        return [cell]
    # a word longer than the column stays whole: nothing is cut
    return textwrap.wrap(cell, width, break_long_words=False, break_on_hyphens=False)


def _help_line(
    header: Sequence[str], widths: Sequence[int], row: Sequence[str], text: str, dim: bool
) -> Text:
    step_column = header.index(_STEP_COLUMN)
    top, middle, _ = _bracket_marks()
    carry = middle if row[step_column][:1] in (top, middle) else " "
    line = Text(" " * sum(width + 2 for width in widths[:step_column]))
    line.append(carry, style=BLUE)
    line.append(" " * (sum(width + 2 for width in widths[step_column:-1]) - len(carry)))
    line.append(text, style="dim" if dim else "")
    return line


def describe_phase_plan(
    plan: Sequence[PlannedStep],
    phases: Sequence[str],
    tiers: Sequence[str] = (),
    contexts: Sequence[ContextSpan] = (),
    width: int | None = None,
) -> Text:
    locked = any(item.step.machine_lock for item in plan)
    helped = any(item.step.help for item in plan) or any(span.context.help for span in contexts)
    header = _plan_header(bool(phases), bool(tiers), locked, helped)
    rows = _with_context_rows(
        plan, _plan_rows(plan, bool(phases), bool(tiers), locked, helped), contexts, header
    )
    widths = [
        max(len(row[i]) for row in (header, *(row for _, row in rows))) for i in range(len(header))
    ]
    help_width = None
    if helped and width is not None:
        help_width = max(_MIN_HELP_WIDTH, width - sum(column + 2 for column in widths[:-1]))
    chosen = {item.name for item in plan if item.selected}
    lines = [Text("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(header)), style="dim")]
    for item, row in rows:
        first, *rest = [row[-1]] if help_width is None else _wrapped_help(row[-1], help_width)
        cells = [*row[:-1], first]
        lines.append(
            _context_line(header, cells, widths)
            if item is None
            else _plan_line(item, header, cells, widths, chosen)
        )
        dim = item is not None and not item.selected
        lines += [_help_line(header, widths, row, text, dim) for text in rest]
    for line in lines:
        line.rstrip()
    table = Text("\n").join(lines)
    unopened = [_not_opened(span) for span in contexts if not _selected_inside(span, plan)]
    return Text("\n\n").join([table, Text("\n").join(unopened)]) if unopened else table


def _show_error(exc: Exception) -> None:
    if isinstance(exc, DebugCommandError) and exc.already_shown:
        return
    if isinstance(exc, ClickException):
        lines = f"Error: {exc.format_message()}".splitlines()
    else:
        lines = "".join(traceback.format_exception(exc)).rstrip().splitlines()
    step = current_step()
    for line in lines:
        if step is not None and step.window is not None:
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


@contextmanager
def _exit_fails_the_step() -> Generator[None]:
    # a step's sys.exit fails that step, not the whole run
    try:
        yield
    except BaseException as exc:
        if not isinstance(exc, SystemExit):
            raise
        raise typer.Exit(exit_code_of(exc)) from exc


def _run_step_showing_its_error(
    ctx: Context, step: Step, stop: threading.Event | None = None
) -> None:
    try:
        with _exit_fails_the_step():
            _run_step(ctx, step, stop)
    except typer.Exit:
        raise
    except Exception as exc:
        _show_error(exc)
        raise


def _output_of(window: Window | None) -> list[str]:
    return list(window.record) if window is not None else []


def _run_alone(
    ctx: Context, name: str, step: Step, *, width: RowWidth
) -> tuple[int, RowStatus, list[str]]:
    # a folded row would hide the prompt of a step that may ask
    collapse = not ctx.show_output and not step.interactive and step.fold
    row = None
    try:
        with ctx.step(name, collapse=collapse, name_width=width.value):
            row = current_step()
            _run_step_showing_its_error(ctx, step)
            status = _row_status()
    except Exception as exc:
        # the same reading as the step's own row
        return exit_code_of(exc), "passed", _output_of(row.window if row is not None else None)
    finally:
        if row is not None:
            width.value = max(width.value, row.name_width)
    return 0, status, []


def _batches(selected: Sequence[PlannedStep]) -> list[list[PlannedStep]]:
    # the parallel steps of one planned batch run together; any other step is a barrier
    batches: list[list[PlannedStep]] = []
    for item in selected:
        last = batches[-1][-1] if batches else None
        if (
            last is not None
            and item.step.parallel
            and last.step.parallel
            and item.batch == last.batch
        ):
            batches[-1].append(item)
        else:
            batches.append([item])
    return batches


def _run_one(
    ctx: Context,
    item: PlannedStep,
    result: StepsResult,
    *,
    width: RowWidth,
) -> None:
    try:
        code, status, output = _run_alone(ctx, item.name, item.step, width=width)
    except KeyboardInterrupt:
        result.failed.append((item.name, INTERRUPTED_EXIT_CODE))
        raise
    result.record(item.name, code, status, warning_output("\n".join(output)))


@dataclass
class _Together:
    ctx: Context
    options: StepRunOptions
    stop: threading.Event
    # None while a step runs; a step that never started has no entry
    codes: dict[str, int | None]
    statuses: dict[str, RowStatus]
    outputs: dict[str, list[str]]

    def run_in_row(self, display: StepBatch, item: PlannedStep) -> int:
        try:
            with display.step(item.name, fold=item.step.fold):
                try:
                    _run_step_showing_its_error(self.ctx, item.step, self.stop)
                    self.statuses[item.name] = _row_status()
                except BaseException as exc:
                    # set before the row ends, so no worker starts a step after this failure shows
                    if self.options.fail_fast and exit_code_of(exc):
                        self.stop.set()
                    row = current_step()
                    self.outputs[item.name] = _output_of(row.window if row is not None else None)
                    raise
        except Exception as exc:
            return exit_code_of(exc)
        return 0

    def work(self, display: StepBatch, item: PlannedStep) -> None:
        if self.stop.is_set():
            return
        self.codes[item.name] = None
        with self.ctx.in_thread():
            code = self.run_in_row(display, item)
        if self.options.fail_fast and code:
            self.stop.set()
        self.codes[item.name] = code


def _record_together(
    result: StepsResult,
    names: Sequence[str],
    codes: dict[str, int | None],
    statuses: dict[str, RowStatus],
    outputs: dict[str, list[str]],
) -> None:
    for name in names:
        if name not in codes:
            result.skipped.append(name)
        elif (code := codes[name]) is None:
            result.failed.append((name, INTERRUPTED_EXIT_CODE))
        else:
            output = warning_output("\n".join(outputs.get(name, [])))
            result.record(name, code, statuses.get(name, "passed"), output)


def _run_together(
    ctx: Context,
    batch: Sequence[PlannedStep],
    result: StepsResult,
    options: StepRunOptions,
    *,
    workers: int,
    name_width: int,
) -> None:
    together = _Together(ctx, options, threading.Event(), {}, {}, {})
    executor = ThreadPoolExecutor(max_workers=workers)
    names = [item.name for item in batch]
    codes_at_interrupt: dict[str, int | None] | None = None
    try:
        with StepBatch(names, collapse=not ctx.show_output, name_width=name_width) as display:
            try:
                for future in [executor.submit(together.work, display, item) for item in batch]:
                    wait_interruptibly(future.result)
            except KeyboardInterrupt:
                together.stop.set()
                # read before the display ends the running commands, which then exit non-zero
                codes_at_interrupt = dict(together.codes)
                executor.shutdown(wait=False, cancel_futures=True)
                raise
        executor.shutdown()
    finally:
        final = together.codes if codes_at_interrupt is None else codes_at_interrupt
        _record_together(result, names, final, together.statuses, together.outputs)


def row_name_width(plan: Sequence[PlannedStep]) -> int:
    # one width for every row of the run, nested rows sitting one indent in
    return max(
        (
            max([len(item.name), *(ROW_INDENT + len(row) for row in item.step.nested_rows)])
            for item in plan
            if item.selected
        ),
        default=0,
    )


def _run_batch(
    ctx: Context,
    batch: Sequence[PlannedStep],
    result: StepsResult,
    options: StepRunOptions,
    width: RowWidth,
    phase_line: "_PhaseLine",
) -> None:
    workers = min(options.concurrency or auto_concurrency(), len(batch))
    stopped = options.fail_fast and bool(result.failed)
    if workers == 1 or ctx.dry_run or stopped:
        # a dry run starts no command, and its lines print in plan order
        for item in batch:
            # a companion, such as a record step, still runs after a --fail-fast stop
            if options.fail_fast and result.failed and not item.step.companion:
                result.skipped.append(item.name)
            else:
                phase_line.show()
                _run_one(ctx, item, result, width=width)
    else:
        phase_line.show()
        _run_together(ctx, batch, result, options, workers=workers, name_width=width.value)


class _PhaseLine:
    def __init__(self) -> None:
        self.phase: str | None = None
        self.shown: str | None = None

    def show(self) -> None:
        if self.phase is None or self.phase == self.shown:
            return
        outer = current_step()
        # a step's window lines up its own rows; an open step indents them
        indent = 0 if outer is None or outer.window is not None else ROW_INDENT * step_depth()
        console.echo(" " * indent + self.phase, stderr=True, style="dim", **console.VERBATIM)
        self.shown = self.phase


@dataclass(frozen=True)
class _Opened:
    span: ContextSpan
    inside: tuple[str, ...]
    manager: AbstractContextManager[Any]


class _Contexts:
    # opened and closed on the main thread between batches, so parallel steps share one opening
    def __init__(
        self,
        ctx: Context,
        spans: Sequence[ContextSpan],
        selected: Sequence[PlannedStep],
        result: StepsResult,
        width: RowWidth,
        phase_line: _PhaseLine,
    ) -> None:
        self.ctx, self.result, self.width, self.phase_line = ctx, result, width, phase_line
        self.spans = [
            (span, names)
            for span in spans
            if (names := tuple(item.name for item in _selected_inside(span, selected)))
        ]
        self.opened: list[_Opened] = []
        self.steps_of_failed_opens: set[str] = set()
        labels = [len(f"close {span.name}") for span, _ in self.spans]
        width.value = max([width.value, *labels])

    def open_before(self, batch: Sequence[PlannedStep], fail_fast: bool) -> list[PlannedStep]:
        names = {item.name for item in batch}
        failed_opens = self.steps_of_failed_opens
        for span, inside in self.spans:
            stopped = fail_fast and bool(self.result.failed)
            if inside[0] in names and inside[0] not in failed_opens and not stopped:
                self._open(span, inside)
        self.result.skipped += [item.name for item in batch if item.name in failed_opens]
        return [item for item in batch if item.name not in failed_opens]

    def close_after(self, batch: Sequence[PlannedStep], fail_fast: bool) -> None:
        if fail_fast and self.result.failed:
            self.close_all(None)
            return
        names = {item.name for item in batch}
        while self.opened and self.opened[-1].inside[-1] in names:
            self._close(self.opened.pop(), None)

    def close_all(self, exc: BaseException | None) -> None:
        while self.opened:
            self._close(self.opened.pop(), exc)

    def _open(self, span: ContextSpan, inside: tuple[str, ...]) -> None:
        made: list[AbstractContextManager[Any]] = []

        def enter() -> None:
            manager = span.context.create_context()
            manager.__enter__()
            made.append(manager)

        label = RowName("open", span.name)
        self.phase_line.show()
        code, _, _ = _run_alone(self.ctx, label, Step(enter), width=self.width)
        if code:
            self.result.failed.append((label, code))
            self.steps_of_failed_opens.update(inside)
        else:
            self.opened.append(_Opened(span, inside, made[0]))

    def _close(self, opened: _Opened, exc: BaseException | None) -> None:
        # a failed step is recorded, not raised: only Ctrl-C reaches __exit__ as an exception
        exc_info = (type(exc), exc, exc.__traceback__) if exc is not None else (None, None, None)

        def leave() -> None:
            try:
                opened.manager.__exit__(*exc_info)
            except BaseException as raised:
                if raised is not exc:
                    raise

        label = RowName("close", opened.span.name)
        code, _, _ = _run_alone(self.ctx, label, Step(leave), width=self.width)
        if code:
            self.result.failed.append((label, code))


def _keep_run(ctx: Context, result: StepsResult, ran: StepsResult, reported: RunSummary) -> None:
    result.merge(ran)
    ctx.summary.extend(reported)


def _run_phase_again_on_failure(
    ctx: Context,
    batches: Sequence[Sequence[PlannedStep]],
    result: StepsResult,
    options: StepRunOptions,
    width: RowWidth,
    phase_line: _PhaseLine,
) -> None:
    if not (options.fail_fast and result.failed):
        first, first_summary = StepsResult(), RunSummary()
        every_step = replace(options, fail_fast=False)
        try:
            with ctx.with_summary(first_summary) as first_ctx:
                for batch in batches:
                    _run_batch(first_ctx, batch, first, every_step, width, phase_line)  # NOSONAR
        except BaseException:
            _keep_run(ctx, result, first, first_summary)
            raise
        if not first.failed:
            _keep_run(ctx, result, first, first_summary)
            return
        failed = ", ".join(name for name, _ in first.failed)
        _say_outside_the_row(rerun_message(failed, f"the {phase_line.phase} phase"))
    for batch in batches:
        _run_batch(ctx, batch, result, options, width, phase_line)


def _count_interrupted(result: StepsResult, selected: Sequence[PlannedStep]) -> None:
    seen = result.step_names()
    result.skipped += [item.name for item in selected if item.name not in seen]
    result.interrupted = True


def run_steps(
    ctx: Context,
    plan: Sequence[PlannedStep],
    options: StepRunOptions,
    *,
    name_width: RowWidth | None = None,
    result: StepsResult | None = None,
    contexts: Sequence[ContextSpan] = (),
    rerun_phases: Collection[str] = (),
) -> StepsResult:
    selected = [item for item in plan if item.selected]
    width = name_width if name_width is not None else RowWidth(row_name_width(plan))
    # the caller's own result still holds the counts when Ctrl-C ends the run
    result = result if result is not None else StepsResult()
    result.not_run = [item.name for item in plan if item.tier_left_out]
    phase_line = _PhaseLine()
    opened = _Contexts(ctx, contexts, selected, result, width, phase_line)
    t0 = time.monotonic()
    try:
        for phase, phase_batches in groupby(_batches(selected), key=lambda batch: batch[0].step.at):
            phase_line.phase = phase
            batches = list(phase_batches)
            if phase in rerun_phases and not ctx.dry_run:
                runnable = [opened.open_before(batch, options.fail_fast) for batch in batches]
                _run_phase_again_on_failure(
                    ctx, [batch for batch in runnable if batch], result, options, width, phase_line
                )
                for batch in batches:
                    opened.close_after(batch, options.fail_fast)
                continue
            for batch in batches:
                if batch_to_run := opened.open_before(batch, options.fail_fast):
                    _run_batch(ctx, batch_to_run, result, options, width, phase_line)
                opened.close_after(batch, options.fail_fast)
    except KeyboardInterrupt as exc:
        opened.close_all(exc)
        _count_interrupted(result, selected)
        # raised, not returned: a caller that ignores the result must still stop on Ctrl-C
        raise
    finally:
        result.seconds = time.monotonic() - t0
    return result


def tally_message(command: str, result: StepsResult, *, name_warned: bool = False) -> str:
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
    for name, code in result.failed:
        lines.append(
            f"  [red]{MARKS.fail}[/red] [bold]{escape(name)}[/bold][dim] (exit {code})[/dim]"
        )
        lines += [
            f"      [dim]{escape(_visible(line))}[/dim]"
            for line in result.failed_output.get(name, ())
        ]
    if name_warned:
        lines += [
            f"  [yellow]{MARKS.warn}[/yellow] [bold]{escape(name)}[/bold]" for name in result.warned
        ]
    return "\n".join(lines)


def add_tally(summary: RunSummary, command: str, result: StepsResult) -> None:
    summary.tally(tally_message(command, result), result)


def run_stepped_command(
    ctx: Context,
    command: str,
    plan: Sequence[PlannedStep],
    options: StepRunOptions,
    *,
    then: Callable[[StepsResult], None] | None = None,
    name_width: RowWidth | None = None,
    verbose: bool = False,
    contexts: Sequence[ContextSpan] = (),
    rerun_phases: Collection[str] = (),
) -> None:
    result = StepsResult()
    # left False when the runner itself fails: then there is nothing to count
    counted = False
    # a stepped command that a verbose one's step starts stays unfolded too
    with ctx.override_show_output(ctx.show_output or verbose):
        try:
            try:
                run_steps(
                    ctx,
                    plan,
                    options,
                    name_width=name_width,
                    result=result,
                    contexts=contexts,
                    rerun_phases=rerun_phases,
                )
                counted = True
            except KeyboardInterrupt:
                counted = True
                raise
            finally:
                # also after an interrupt or a failure: it may have steps of its own to count
                if counted and then is not None:
                    then(result)
        finally:
            # a dry run ran nothing, so it has no result to report
            if counted and not ctx.dry_run:
                add_tally(ctx.summary, command, result)
    if result.failed:
        raise typer.Exit(1)


@dataclass(frozen=True)
class SteppedPlan(Generic[StepT]):
    steps: Steps[StepT]
    planned: list[PlannedStep]
    # None when the command has no tiers
    tiers: tuple[str, ...] | None
    # outer first, the order they open in
    contexts: Sequence[ContextSpan] = ()

    def show(self) -> None:
        # not a terminal (a pipe, a CI log): one row per step, however long its help
        width = console.out.width if console.out.is_interactive else None
        table = describe_phase_plan(
            self.planned, self.steps.phases, self.steps.tiers, self.contexts, width
        )
        if self.steps.tiers:
            table = Text("\n\n").join([_describe_tiers(self.steps.tiers, self.tiers or ()), table])
        console.echo(table, soft_wrap=True, **console.VERBATIM)


def plan_stepped_or_exit(
    command: str, get_steps: Callable[[], Steps[StepT]], **selection: Unpack[StepSelectionKwargs]
) -> SteppedPlan[StepT]:
    include = selection.get("include")
    try:
        _check_no_tiers(command, selection)
        steps = get_steps()
        tiers = _selected_tiers(steps, selection)
        planned = _plan_by_phase(
            steps,
            tiers=tiers,
            include=include,
            exclude=selection.get("exclude"),
        )
        contexts = steps.context_spans()
    except StepsError as exc:
        # every placement and selection error shows here, before any step runs: one line
        console.error(str(exc), **console.VERBATIM)
        raise typer.Exit(2) from None
    return SteppedPlan(steps, planned, tiers, contexts)


def run_stepped(
    ctx: Context,
    command: str,
    get_steps: Callable[[], Steps[StepT]],
    *,
    plan: bool = False,
    fail_fast: bool = False,
    concurrency: int = 0,
    verbose: bool = False,
    **selection: Unpack[StepSelectionKwargs],
) -> None:
    stepped = plan_stepped_or_exit(command, get_steps, **selection)
    if plan:
        stepped.show()
        return
    if not any(item.selected for item in stepped.planned):
        console.info(f"Nothing to run: no step of {command} is selected.", **console.VERBATIM)
        return
    options = StepRunOptions(fail_fast=fail_fast, concurrency=concurrency)
    run_stepped_command(
        ctx,
        command,
        stepped.planned,
        options,
        verbose=verbose,
        contexts=stepped.contexts,
        rerun_phases=stepped.steps.rerun_phases,
    )
