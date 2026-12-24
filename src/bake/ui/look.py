import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, Self

from rich.color import ColorSystem
from rich.console import Console, ConsoleOptions
from rich.segment import Segment
from rich.text import Text

from bake.utils.settings import bake_settings

UNICODE_ENCODINGS = {"utf-8", "utf-16", "utf-32", "utf-16-le", "utf-16-be"}

__all__ = [
    "ASCII_MARKS",
    "MARKS",
    "UNICODE_MARKS",
    "GutterLine",
    "Marks",
    "RowName",
    "RowStatus",
    "cmd_line",
    "counts_text",
    "defuse_commands",
    "escape_command_data",
    "format_duration",
    "gutter_block",
    "is_lifted_command",
    "print_lines",
    "result_line",
    "start_line",
    "supports_unicode",
    "to_ansi",
    "to_plain",
    "total_line",
    "unstyled",
    "whole_lines",
]


@dataclass(frozen=True, slots=True)
class Marks:
    start: str
    ok: str
    fail: str
    warn: str
    skip: str
    cmd: str
    gutter: str
    frame_top: str
    frame_bottom: str
    points_at: str
    ellipsis: str
    spinner: tuple[str, ...]


UNICODE_MARKS = Marks(
    start="●",
    ok="✓",
    fail="✗",
    warn="!",
    skip="-",
    cmd="❯",  # noqa: RUF001
    gutter="│",
    frame_top="┌",
    frame_bottom="└",
    points_at="←",
    ellipsis="…",
    spinner=tuple("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"),
)
ASCII_MARKS = Marks(
    start="*",
    ok="+",
    fail="x",
    warn="!",
    skip="-",
    cmd=">",
    gutter="|",
    frame_top="/",
    frame_bottom="\\",
    points_at="<-",
    ellipsis="...",
    spinner=("|", "/", "-", "\\"),
)


def supports_unicode() -> bool:
    return (sys.stdout.encoding or "").lower() in UNICODE_ENCODINGS


MARKS = UNICODE_MARKS if supports_unicode() else ASCII_MARKS

# how a row that exited 0 ended: a non-zero exit is always a failure
RowStatus = Literal["passed", "warned", "skipped"]


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m{secs:02d}s"


class RowName(str):
    __slots__ = ("verb",)
    verb: str

    def __new__(cls, verb: str, name: str) -> Self:
        row = super().__new__(cls, f"{verb} {name}")
        row.verb = verb
        return row


def _append_name(line: Text, name: str, style: str) -> None:
    if isinstance(name, RowName):
        line.append(name.verb, style="blue")
        name = name[len(name.verb) :]
    line.append(name, style=style)


def _pad(name: str, name_width: int) -> str:
    return " " * max(0, name_width - len(name))


def _mark(exit_code: int, status: RowStatus, marks: Marks) -> tuple[str, str]:
    if exit_code:
        return marks.fail, "red"
    if status == "warned":
        return marks.warn, "yellow"
    if status == "skipped":
        return marks.skip, "dim"
    return marks.ok, "green"


def result_line(
    name: str,
    exit_code: int = 0,
    seconds: float | None = None,
    *,
    name_width: int = 0,
    name_style: str = "bold",
    status: RowStatus = "passed",
    state: str = "",
    note: str = "",
    note_style: str | None = None,
    indent: int = 0,
    marks: Marks = MARKS,
) -> Text:
    mark, colour = _mark(exit_code, status, marks)
    if exit_code and not state:
        state, note = f"exit {exit_code}", ""
    if note_style is None:
        note_style = "yellow" if status == "warned" else "dim"
    line = Text(" " * indent)
    line.append(mark, style=colour)
    line.append(" ")
    _append_name(line, name, name_style)
    gap = _pad(name, name_width) + "  "
    for text, style in (
        (state, colour),
        (note, note_style),
        ("" if seconds is None else format_duration(seconds), "dim"),
    ):
        if text:
            line.append(gap)
            line.append(text, style=style)
            gap = "  "
    return line


def counts_text(
    passed: int, *, warned: int = 0, failed: int = 0, skipped: int = 0, not_run: int = 0
) -> str:
    others = ((warned, "warned"), (failed, "failed"), (skipped, "skipped"), (not_run, "not run"))
    return ", ".join([f"{passed} passed", *(f"{count} {said}" for count, said in others if count)])


def total_line(
    name: str,
    said: str,
    exit_code: int = 0,
    seconds: float | None = None,
    *,
    status: RowStatus = "passed",
    marks: Marks = MARKS,
) -> Text:
    line = Text.assemble(_mark(exit_code, status, marks), " ")
    if name:
        line.append(name, style="bold")
        line.append("  ")
    line.append(said)
    if seconds is not None:
        line.append(f"  {format_duration(seconds)}", style="dim")
    return line


def start_line(
    name: str,
    command: str | None,
    *,
    name_width: int = 0,
    note: str = "",
    indent: int = 0,
    marks: Marks = MARKS,
) -> Text:
    line = Text(" " * indent)
    line.append(marks.start, style="blue")
    line.append(" ")
    _append_name(line, name, "bold")
    detail = note if command is None else f"$ {command}"
    if detail:
        line.append(_pad(name, name_width))
        line.append(f"  {detail}", style="dim")
    return line


# a group stays out: GitHub cannot nest one inside the group the outer bake opened
_LIFTED_COMMAND = re.compile(r"::(?!(?:end)?group::)[a-z][a-z-]*(?: .*?)?::")


def is_lifted_command(line: str) -> bool:
    return _LIFTED_COMMAND.match(line) is not None


def escape_command_data(text: str) -> str:
    # GitHub ends a workflow command at a raw line break
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


# GitHub trims the spaces before a command, so an indent does not stop one
_LIVE_COMMAND = re.compile(r"\s*::.*?::")


# GitHub runs an old-style command (`##[error]x`) anywhere in a line, so a gutter does not stop one
_OLD_COMMAND = re.compile(r"##(?=\[)")
_MASK = re.compile(r"\s*::add-mask::", re.IGNORECASE)


def _break_old_commands(text: Text, *, keep_first: bool) -> Text:
    if not bake_settings.github_actions or "##[" not in text.plain:
        return text
    # a changed mask would hide another string
    start = text.plain.find("\n") if keep_first and _MASK.match(text.plain) else 0
    if start < 0:
        return text
    cuts = [found.end() for found in _OLD_COMMAND.finditer(text.plain, start)]
    return text.blank_copy(" ").join(text.divide(cuts)) if cuts else text


def defuse_commands(text: Text, *, keep_first: bool = False) -> Text:
    text = _break_old_commands(text, keep_first=keep_first)
    if "::" not in Text.from_ansi(text.plain).plain:
        return text
    lines = text.split("\n", allow_blank=True)
    # colour codes inside the text are dropped when a gutter line reads it back
    live = [
        _LIVE_COMMAND.match(Text.from_ansi(line.plain).plain) is not None
        and not (keep_first and index == 0)
        for index, line in enumerate(lines)
    ]
    if not any(live):
        return text
    return text.blank_copy("\n").join(
        Text.assemble(f"{MARKS.gutter} ", line) if is_live else line
        for line, is_live in zip(lines, live, strict=True)
    )


class GutterLine(Text):
    # wraps only on an interactive terminal, so CI logs and files keep each line whole
    def __init__(
        self, raw: str, *, marks: Marks = MARKS, styled: bool = True, gutter: bool | None = None
    ) -> None:
        # a tool's own command is one line: a later line comes from text inside a name or message
        body = defuse_commands(Text.from_ansi(raw.rsplit("\r", 1)[-1]), keep_first=True)
        if gutter is None:
            # a workflow command works only at the start of a line, as an annotation or mask
            gutter = not is_lifted_command(body.plain)
        super().__init__("  " if gutter else "")
        if gutter:
            self.append(marks.gutter, style="dim" if styled else "")
            self.append(" ")
        self.append_text(body if styled else Text(body.plain))
        self._raw = raw
        self._marks = marks
        self._gutter = gutter
        self._prefix_len = 3 + len(marks.gutter) if gutter else 0

    def plain_copy(self) -> "GutterLine":
        return GutterLine(self._raw, marks=self._marks, styled=False, gutter=self._gutter)

    def body(self) -> Text:
        return self.divide([self._prefix_len])[1]

    def __rich__(self) -> "_GutterRender":
        # console.print joins Text objects into one before rendering; this keeps the line apart.
        return _GutterRender(self)

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> Iterable[Segment]:
        if not console.is_interactive or not self._gutter:
            yield from self.render(console)
            yield Segment.line()
            return
        prefix, body = self.divide([self._prefix_len])
        width = max(10, options.max_width - self._prefix_len)
        for part in body.wrap(console, width, overflow="fold"):
            yield from Text.assemble(prefix, part).render(console)
            yield Segment.line()


@dataclass(frozen=True, slots=True)
class _GutterRender:
    line: GutterLine

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> Iterable[Segment]:
        yield from self.line.__rich_console__(console, options)


def cmd_line(command: str, *, marks: Marks = MARKS) -> Text:
    return Text.assemble((marks.cmd, "bold green"), f" {command}")


_STYLES = Console()


def to_ansi(line: Text) -> str:
    # a line saved as a string to print later carries its styles as ANSI codes
    return "".join(
        seg.style.render(seg.text, color_system=ColorSystem.STANDARD) if seg.style else seg.text
        for seg in line.render(_STYLES)
    )


def gutter_block(lines: list[str], *, marks: Marks = MARKS) -> list[Text]:
    return [GutterLine(line, marks=marks) for line in lines]


def whole_lines(lines: list[str]) -> list[Text]:
    # inside a GitHub group, which frames them, lines go out as written
    return [GutterLine(line, gutter=False) for line in lines]


def unstyled(console: Console, style: str) -> str:
    # to_ansi renders a style whatever the console's colour system, so drop it here.
    return "" if console.no_color else style


def to_plain(line: Text) -> Text:
    if isinstance(line, GutterLine):
        return line.plain_copy()
    return Text(line.plain)


def print_lines(console: Console, lines: list[Text]) -> None:
    for line in lines:
        shown = line if isinstance(line, GutterLine) else defuse_commands(line)
        console.print(to_plain(shown) if console.no_color else shown, highlight=False, crop=False)
