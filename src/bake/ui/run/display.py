import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from rich.console import Console, ConsoleOptions, RenderResult
from rich.text import Text

from bake.ui.look import (
    MARKS,
    Marks,
    RowStatus,
    format_duration,
    gutter_block,
    result_line,
    start_line,
    to_plain,
    whole_lines,
)

MAX_LIVE_WIDTH = 100
# the terminal echoes `^C` after the last row, and a wrap there would leave a row behind
ECHO_WIDTH = 2
TIME_WIDTH = 6
SPINNER_FPS = 10

__all__ = [
    "BatchDisplay",
    "Entry",
    "EntryEnded",
    "EntryStarted",
    "EntryWrote",
    "Event",
    "LiveFrame",
]


@dataclass(frozen=True, slots=True)
class Entry:
    name: str
    command: str | None


@dataclass(frozen=True, slots=True)
class EntryStarted:
    index: int
    at: float


@dataclass(frozen=True, slots=True)
class EntryWrote:
    index: int
    line: str


@dataclass(frozen=True, slots=True)
class EntryEnded:
    index: int
    exit_code: int
    at: float
    status: RowStatus = "passed"
    note: str = ""


Event = EntryStarted | EntryWrote | EntryEnded


@dataclass(slots=True)
class _State:
    entry: Entry
    started_at: float | None = None
    ended_at: float | None = None
    exit_code: int | None = None
    status: RowStatus = "passed"
    note: str = ""
    lines: list[str] = field(default_factory=list)


class BatchDisplay:
    # Times are seconds since the batch started, stamped by the runner: no clock, no threads.
    def __init__(
        self,
        entries: Sequence[Entry],
        *,
        show_success_output: bool = False,
        show_fail_output: bool = True,
        show_start: bool = False,
        window: int = 0,
        group: bool = False,
        name_style: str = "bold",
        name_width: int = 0,
        indent: int = 0,
        keep_ended: bool = False,
        marks: Marks = MARKS,
    ) -> None:
        self.keep_ended = keep_ended
        self.name_style = name_style
        # rows inside a step sit under it
        self.indent = indent
        self.show_success_output = show_success_output
        self.window = window
        self.group = group
        self.show_start = show_start
        self.show_fail_output = show_fail_output
        self.marks = marks
        self._states = [_State(entry) for entry in entries]
        # name_width lines an entry up with rows printed by other displays
        self._name_width = max([name_width, *(len(entry.name) for entry in entries)])

    def widen(self, name_width: int) -> None:
        self._name_width = max(self._name_width, name_width)

    def apply(self, event: Event) -> list[Text]:
        state = self._states[event.index]
        match event:
            case EntryStarted(at=at):
                state.started_at = at
                return [self._start_line(state)] if self.show_start else []
            case EntryWrote(line=line):
                state.lines.append(line)
                return []
            case EntryEnded(exit_code=exit_code, at=at, status=status, note=note):
                state.ended_at, state.exit_code = at, exit_code
                state.status, state.note = status, note
                lines = [self._result_line(state)]
                if not self._shows_output(state):
                    return lines
                if self.group:
                    # GitHub folds the output under the entry's name, as it does a step's
                    name = state.entry.name
                    return [
                        *whole_lines([f"::group::{name}", *state.lines, "::endgroup::"]),
                        *lines,
                    ]
                return lines + gutter_block(state.lines, marks=self.marks)

    def frame(self, width: int, height: int, now: float) -> list[Text]:
        running = [s for s in self._states if s.started_at is not None and s.ended_at is None]
        width = min(width - ECHO_WIDTH, MAX_LIVE_WIDTH)
        cap = max(1, height - 1)
        if self.keep_ended:
            running = self._with_ended(running, cap)
        shown = running if len(running) <= cap else running[: cap - 1]
        hidden = len(running) - len(shown)
        # the output under each row shrinks so that every running row stays on screen
        room = cap - len(shown) - (1 if hidden else 0)
        rows = min(self.window, room // len(shown)) if shown else 0
        lines: list[Text] = []
        for state in shown:
            lines.append(self._live_line(state, width, now, windowed=rows > 0))
            lines += self._window_lines(state, width, rows)
        if hidden:
            lines.append(Text(f"  {self.marks.ellipsis} {hidden} more running", style="dim"))
        return lines

    def _with_ended(self, running: list[_State], room: int) -> list[_State]:
        ended = [i for i, s in enumerate(self._states) if s.ended_at is not None]
        # on a short terminal the running rows come first
        kept = set(ended[max(0, len(running) + len(ended) - room) :])
        return [
            state
            for index, state in enumerate(self._states)
            if index in kept or (state.started_at is not None and state.ended_at is None)
        ]

    def summary(self, now: float, *, skipped: int = 0) -> list[Text]:
        states = self._states
        failed = [s for s in states if s.exit_code not in (None, 0)]
        passed = sum(1 for s in states if s.exit_code == 0)
        not_started = [s for s in states if s.started_at is None]
        skipped += len(not_started)
        line = Text()
        line.append(f"{passed} passed", style="green")
        if failed:
            line.append(", ")
            line.append(f"{len(failed)} failed", style="red")
        if skipped:
            line.append(", ")
            line.append(f"{skipped} skipped", style="yellow")
        line.append(f" in {format_duration(now)}", style="dim")
        lines = [Text(), line]
        for state in failed:
            row = Text("  ")
            row.append(self.marks.fail, style="red")
            row.append(" ")
            row.append(state.entry.name, style="bold")
            row.append(f" (exit {state.exit_code})", style="dim")
            lines.append(row)
        for state in not_started:
            row = Text("  ")
            row.append(self.marks.skip, style="dim")
            row.append(f" {state.entry.name}")
            row.append(" (not started)", style="dim")
            lines.append(row)
        return lines

    def output_began(self, index: int) -> list[Text]:
        # the spinner line showed the command, so the line above the raw output names the entry only
        name = self._states[index].entry.name
        return [start_line(name, None, indent=self.indent, marks=self.marks)]

    def dry_run(self) -> list[Text]:
        return [self._start_line(state) for state in self._states]

    def _start_line(self, state: _State) -> Text:
        return start_line(
            state.entry.name,
            state.entry.command,
            name_width=self._name_width,
            indent=self.indent,
            marks=self.marks,
        )

    def _shows_output(self, state: _State) -> bool:
        if not state.lines:
            return False
        return self.show_fail_output if state.exit_code else self.show_success_output

    def _result_line(self, state: _State) -> Text:
        assert state.started_at is not None and state.ended_at is not None
        assert state.exit_code is not None
        return result_line(
            state.entry.name,
            state.exit_code,
            state.ended_at - state.started_at,
            name_width=self._name_width,
            name_style=self.name_style,
            status=state.status,
            note=state.note,
            indent=self.indent,
            marks=self.marks,
        )

    def _live_line(self, state: _State, width: int, now: float, *, windowed: bool) -> Text:
        assert state.started_at is not None
        spinner = self.marks.spinner
        avail = max(1, width - self.indent - 2 - 1 - TIME_WIDTH)  # mark and space, gap, time
        name_width = min(self._name_width, avail)
        detail_width = avail - name_width - 2
        line = Text(" " * self.indent)
        if state.ended_at is None:
            line.append(spinner[int(now * SPINNER_FPS) % len(spinner)], style="blue")
        else:
            now = state.ended_at
            line.append(self.marks.fail if state.exit_code else self.marks.ok, style="dim")
        line.append(" ")
        name = self._fit(Text(state.entry.name, style="bold"), name_width)
        line.append_text(name)
        line.append(" " * (name_width - name.cell_len))
        if detail_width >= 4:
            command = state.entry.command
            # with a window the output shows below, so the line keeps the command
            last = "" if windowed else _last_visible(state.lines)
            detail = last or (f"$ {command}" if command else "")
            if state.ended_at is not None:
                detail = state.note
            fitted = self._fit(Text(detail, style="dim"), detail_width)
            line.append("  ")
            line.append_text(fitted)
            line.append(" " * (detail_width - fitted.cell_len))
        line.append(" ")
        line.append(format_duration(now - state.started_at).rjust(TIME_WIDTH), style="dim")
        return line

    def _window_lines(self, state: _State, width: int, rows: int) -> list[Text]:
        if not rows:
            return []
        lines = []
        for raw in state.lines[-rows:]:
            line = Text("  ")
            line.append(self.marks.gutter, style="dim")
            line.append(" ")
            line.append_text(Text(_visible(raw), style="dim"))
            lines.append(self._fit(line, width))
        return lines

    def _fit(self, text: Text, width: int) -> Text:
        if text.cell_len <= width:
            return text
        ellipsis = self.marks.ellipsis
        text = text.copy()
        text.truncate(max(0, width - len(ellipsis)))
        text.append(ellipsis, style=text.style)
        return text


def _visible(line: str) -> str:
    # A progress bar redraws with \r; only its last state is visible.
    return Text.from_ansi(line.rsplit("\r", 1)[-1]).plain.rstrip()


def _last_visible(lines: list[str]) -> str:
    for line in reversed(lines):
        if visible := _visible(line).strip():
            return visible
    return ""


class LiveFrame:
    def __init__(
        self, display: BatchDisplay, lock: threading.Lock, now: Callable[[], float]
    ) -> None:
        self._display = display
        self._lock = lock
        self._now = now

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        with self._lock:
            lines = self._display.frame(options.max_width, console.size.height, self._now())
        yield from (to_plain(line) for line in lines) if console.no_color else lines
