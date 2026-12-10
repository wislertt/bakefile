from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from rich.text import Text

from bake.ui.look import MARKS

from .engine import BlockSpan

_MARK = "green"
_FIXED = "dim"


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
        _mark(MARKS.frame_top),
        " and ",
        _mark(MARKS.frame_bottom),
        ", and the text inside ",
        _mark("[ ]"),
        ". Bake owns every other line and refuses a change to it.",
    )


@dataclass
class _Marks:
    before: dict[int, list[Text]] = field(default_factory=lambda: defaultdict(list))
    after: dict[int, list[Text]] = field(default_factory=lambda: defaultdict(list))
    framed: set[int] = field(default_factory=set)
    inline: dict[int, list[BlockSpan]] = field(default_factory=lambda: defaultdict(list))


def _find_marks(spans: Sequence[BlockSpan], pad: str) -> _Marks:
    marks = _Marks()
    close = _mark(f"{pad} {MARKS.frame_bottom}")
    for span in spans:
        opened = f"{pad} {MARKS.frame_top} <{span.name}>"
        if span.inline:
            marks.inline[span.first].append(span)
        elif span.empty:
            marks.before[span.first] += [_mark(f"{opened} (empty, add lines here)"), close]
        else:
            marks.before[span.first].append(_mark(opened))
            marks.after[span.last].append(close)
            marks.framed.update(range(span.first, span.last + 1))
    return marks


def _gutter() -> Text:
    return _mark(f"{MARKS.gutter} ")


def _inline_line(line_start: int, body: str, spans: Sequence[BlockSpan]) -> Text:
    parts: list[Text] = [_gutter()]
    at = 0
    for span in spans:
        start, end = span.start - line_start, span.end - line_start
        parts += [Text(body[at:start], style=_FIXED), _mark("["), Text(body[start:end]), _mark("]")]
        at = end
    names = ", ".join(f"<{span.name}>" for span in spans)
    return Text.assemble(
        *parts, Text(body[at:], style=_FIXED), _mark(f"   {MARKS.points_at} {names}")
    )


def draw_blocks(text: str, spans: Sequence[BlockSpan]) -> list[Text]:
    bodies = text.split("\n")[:-1]
    width = len(str(len(bodies)))
    marks = _find_marks(spans, " " * width)
    drawn = [_legend(len(spans)), Text()]
    line_start = 0
    for n, body in enumerate(bodies, start=1):
        drawn += marks.before[n]
        number = Text(f"{n:>{width}} ", style=_FIXED)
        if n in marks.framed:
            rest = Text.assemble(_gutter(), body)
        elif n in marks.inline:
            rest = _inline_line(line_start, body, marks.inline[n])
        else:
            rest = Text(f"  {body}", style=_FIXED)
        line = Text.assemble(number, rest)
        line.rstrip()
        drawn.append(line)
        drawn += marks.after[n]
        line_start += len(body) + 1
    return drawn + marks.before[len(bodies) + 1]


def draw_index(counts: Mapping[str, int | None]) -> list[Text]:
    if not counts:
        return [Text("No managed files.")]
    files = "1 managed file" if len(counts) == 1 else f"{len(counts)} managed files"
    header = (
        f"{files}. Bake owns every line outside their editable blocks. "
        "`bake mc view <path>` draws a file with its blocks marked."
    )
    rows: list[tuple[str, int | None]] = [(p, n) for p, n in sorted(counts.items()) if n]
    rows += sorted((path, count) for path, count in counts.items() if count is None)
    width = max(len(path) for path in ["FILE", *(path for path, _ in rows)])
    lines = [Text(header, style=_FIXED), Text()]
    if rows:
        lines.append(Text(f"{'FILE'.ljust(width)}  EDITABLE BLOCKS", style=_FIXED))
    for path, count in rows:
        cell = f"{path.ljust(width)}  "
        if count is None:
            lines.append(Text(f"{cell}detached", style=_FIXED))
        else:
            lines.append(Text.assemble(cell, _mark(str(count))))
    no_block = sorted(path for path, count in counts.items() if count == 0)
    if no_block:
        names = ", ".join(no_block)
        if rows:
            lines.append(Text())
        lines.append(Text(f"no editable block ({len(no_block)}): {names}", style=_FIXED))
    return lines
