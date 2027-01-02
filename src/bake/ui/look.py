import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from rich.color import ColorSystem
from rich.console import Console, ConsoleOptions
from rich.segment import Segment
from rich.text import Text

from bake.ui.line_parts import (
    ASCII_MARKS,
    MARKS,
    UNICODE_MARKS,
    Marks,
    RowName,
    RowStatus,
    command_parts,
    format_duration,
    mark_part,
    name_parts,
    padding,
    result_parts,
    supports_unicode,
)
from bake.utils.environment import environment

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
    "group_block",
    "gutter_block",
    "is_workflow_command",
    "print_lines",
    "result_line",
    "start_line",
    "supports_unicode",
    "to_ansi",
    "to_plain",
    "total_line",
    "unstyled",
    "whole_line",
]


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
    parts = result_parts(
        name,
        exit_code,
        seconds,
        name_width=name_width,
        name_style=name_style,
        status=status,
        state=state,
        note=note,
        note_style=note_style,
        indent=indent,
        marks=marks,
    )
    return Text.assemble(*parts)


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
    line = Text.assemble(mark_part(exit_code, status, marks), " ")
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
    for part in name_parts(name, "bold"):
        line.append(*part)
    detail = note if command is None else f"$ {command}"
    if detail:
        line.append(padding(name, name_width))
        line.append(f"  {detail}", style="dim")
    return line


def escape_command_data(text: str) -> str:
    # GitHub ends a workflow command at a raw line break
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


# GitHub trims the spaces before a command, so an indent does not stop one
_LIVE_COMMAND = re.compile(r"\s*::.*?::")


def is_workflow_command(line: str) -> bool:
    return _LIVE_COMMAND.match(line) is not None


# GitHub runs an old-style command (`##[error]x`) anywhere in a line, so a gutter does not stop one
_OLD_COMMAND = re.compile(r"##(?=\[)")
_MASK = re.compile(r"\s*::add-mask::", re.IGNORECASE)


def _break_old_commands(text: Text, *, keep_first: bool) -> Text:
    if not environment.github_actions or "##[" not in text.plain:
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
        self,
        raw: str,
        *,
        marks: Marks = MARKS,
        styled: bool = True,
        gutter: bool | None = None,
        is_own_command: bool = False,
    ) -> None:
        body = Text.from_ansi(raw.rsplit("\r", 1)[-1])
        # the one command let through: without its mask, a secret stands in the log
        is_mask = _MASK.match(body.plain) is not None
        if gutter is None:
            gutter = not is_mask
        body = defuse_commands(body, keep_first=gutter or is_mask or is_own_command)
        super().__init__("  " if gutter else "")
        if gutter:
            self.append(marks.gutter, style="dim" if styled else "")
            self.append(" ")
        self.append_text(body if styled else Text(body.plain))
        self._raw = raw
        self._marks = marks
        self._gutter = gutter
        self._is_own_command = is_own_command
        self._prefix_len = 3 + len(marks.gutter) if gutter else 0

    def plain_copy(self) -> "GutterLine":
        return GutterLine(
            self._raw,
            marks=self._marks,
            styled=False,
            gutter=self._gutter,
            is_own_command=self._is_own_command,
        )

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
    return Text.assemble(*command_parts(command, marks=marks))


_STYLES = Console()


def to_ansi(line: Text) -> str:
    # a line saved as a string to print later carries its styles as ANSI codes
    return "".join(
        seg.style.render(seg.text, color_system=ColorSystem.STANDARD) if seg.style else seg.text
        for seg in line.render(_STYLES)
    )


# built as it prints: a stuck terminal shows at the first rows, not after a million were built
def gutter_block(lines: list[str], *, marks: Marks = MARKS) -> Iterator[Text]:
    return (GutterLine(line, marks=marks) for line in lines)


# held output with no gutter: a group or an open block frames it
def whole_line(line: str) -> Text:
    return GutterLine(line, gutter=False)


def group_block(name: str, lines: list[str]) -> list[Text]:
    start = f"::group::{escape_command_data(name)}"
    return [
        GutterLine(start, gutter=False, is_own_command=True),
        *map(whole_line, lines),
        GutterLine("::endgroup::", gutter=False, is_own_command=True),
    ]


def unstyled(console: Console, style: str) -> str:
    # to_ansi renders a style whatever the console's colour system, so drop it here.
    return "" if console.no_color else style


def to_plain(line: Text) -> Text:
    if isinstance(line, GutterLine):
        return line.plain_copy()
    return Text(line.plain)


def print_lines(console: Console, lines: Iterable[Text]) -> None:
    for line in lines:
        shown = line if isinstance(line, GutterLine) else defuse_commands(line)
        console.print(to_plain(shown) if console.no_color else shown, highlight=False, crop=False)
