import sys
from dataclasses import dataclass
from typing import Literal, Self

UNICODE_ENCODINGS = {"utf-8", "utf-16", "utf-32", "utf-16-le", "utf-16-be"}

# the widest a row that bake redraws gets
MAX_LIVE_WIDTH = 100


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
    return (getattr(sys.stdout, "encoding", None) or "").lower() in UNICODE_ENCODINGS


MARKS = UNICODE_MARKS if supports_unicode() else ASCII_MARKS

# how a row that exited 0 ended: a non-zero exit is always a failure
RowStatus = Literal["passed", "warned", "skipped"]

# a piece of a line and its rich style
Part = tuple[str, str]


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


def name_parts(name: str, style: str) -> list[Part]:
    if isinstance(name, RowName):
        return [(name.verb, "blue"), (name[len(name.verb) :], style)]
    return [(name, style)]


def padding(name: str, name_width: int) -> str:
    return " " * max(0, name_width - len(name))


def mark_part(exit_code: int, status: RowStatus, marks: Marks) -> Part:
    if exit_code:
        return marks.fail, "red"
    if status == "warned":
        return marks.warn, "yellow"
    if status == "skipped":
        return marks.skip, "dim"
    return marks.ok, "green"


def result_parts(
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
) -> list[Part]:
    mark, colour = mark_part(exit_code, status, marks)
    if exit_code and not state:
        state, note = f"exit {exit_code}", ""
    if note_style is None:
        note_style = "yellow" if status == "warned" else "dim"
    parts = [(" " * indent, ""), (mark, colour), (" ", ""), *name_parts(name, name_style)]
    gap = padding(name, name_width) + "  "
    for text, style in (
        (state, colour),
        (note, note_style),
        ("" if seconds is None else format_duration(seconds), "dim"),
    ):
        if text:
            parts += [(gap, ""), (text, style)]
            gap = "  "
    return parts


def command_parts(command: str, *, marks: Marks = MARKS) -> list[Part]:
    return [(marks.cmd, "bold green"), (f" {command}", "")]
