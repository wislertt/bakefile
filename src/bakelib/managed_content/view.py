from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

from rich.text import Text

from .engine import BlockMatch

_MARK = "green"
_FIXED = "dim"
_GUTTER = "│ "
_NO_GUTTER = "  "


def _mark(text: str) -> Text:
    return Text(text, style=_MARK)


def _legend(count: int) -> Text:
    subject = (
        "1 part is yours to edit, named in "
        if count == 1
        else (f"{count} parts are yours to edit, each named in ")
    )
    return Text.assemble(
        subject,
        _mark("< >"),
        ": the lines between ",
        _mark("┌"),
        " and ",
        _mark("└"),
        ", and the text inside ",
        _mark("[ ]"),
        ". Bake owns every other line and restores it.",
    )


@dataclass
class _Marks:
    before: dict[int, list[Text]] = field(default_factory=lambda: defaultdict(list))
    after: dict[int, list[Text]] = field(default_factory=lambda: defaultdict(list))
    framed: set[int] = field(default_factory=set)
    inline: dict[int, list[BlockMatch]] = field(default_factory=lambda: defaultdict(list))


def _find_marks(text: str, matches: Sequence[BlockMatch], pad: str) -> _Marks:
    marks = _Marks()
    close = _mark(f"{pad} └")
    for match in matches:
        line = text.count("\n", 0, match.start) + 1
        if match.inline:
            marks.inline[line].append(match)
        elif match.start == match.end:
            marks.before[line] += [
                _mark(f"{pad} ┌ <{match.name}> (empty, add lines here)"),
                close,
            ]
        else:
            last = text.count("\n", 0, match.end)
            marks.before[line].append(_mark(f"{pad} ┌ <{match.name}>"))
            marks.after[last].append(close)
            marks.framed.update(range(line, last + 1))
    return marks


def _inline_line(line_start: int, body: str, matches: Sequence[BlockMatch]) -> Text:
    parts: list[Text] = [_mark(_GUTTER)]
    at = 0
    for match in matches:
        start, end = match.start - line_start, match.end - line_start
        parts += [Text(body[at:start], style=_FIXED), _mark("["), Text(body[start:end]), _mark("]")]
        at = end
    names = ", ".join(f"<{match.name}>" for match in matches)
    return Text.assemble(*parts, Text(body[at:], style=_FIXED), _mark(f"   ← {names}"))


def draw_blocks(text: str, matches: Sequence[BlockMatch]) -> list[Text]:
    bodies = text.split("\n")[:-1]
    width = len(str(len(bodies)))
    marks = _find_marks(text, matches, " " * width)
    drawn = [_legend(len(matches)), Text()]
    line_start = 0
    for n, body in enumerate(bodies, start=1):
        drawn += marks.before[n]
        number = Text(f"{n:>{width}} ", style=_FIXED)
        if n in marks.framed:
            rest = Text.assemble(_mark(_GUTTER), body)
        elif n in marks.inline:
            rest = _inline_line(line_start, body, marks.inline[n])
        else:
            rest = Text(_NO_GUTTER + body, style=_FIXED)
        line = Text.assemble(number, rest)
        line.rstrip()
        drawn.append(line)
        drawn += marks.after[n]
        line_start += len(body) + 1
    return drawn + marks.before[len(bodies) + 1]
