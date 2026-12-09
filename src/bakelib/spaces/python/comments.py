import io
import re
import tokenize
from typing import NamedTuple

METADATA_DELIMITER = re.compile(r"^# ///(?P<name>\s+\S+)?\s*$")
LICENCE = re.compile(r"copyright|licen[cs]e|spdx", re.IGNORECASE)


def _comment_lines(source: str) -> dict[int, str]:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        # a file ruff cannot parse is ruff's problem, not this check's
        return {}
    comments: dict[int, str] = {}
    for token in tokens:
        if token.type != tokenize.COMMENT or token.string.startswith("#!"):
            continue
        line, column = token.start
        if token.line[:column].strip():
            continue
        comments[line] = token.string.strip()
    return comments


def _licence_header_lines(comments: dict[int, str]) -> set[int]:
    lines = sorted(comments)
    if not lines or lines[0] > 2:
        # 1, or 2 behind a shebang: anything later is not the file's opening block
        return set()
    run = [lines[0]]
    for line in lines[1:]:
        if line != run[-1] + 1:
            break
        run.append(line)
    named = [line for line in run if LICENCE.search(comments[line])]
    if not named:
        return set()
    # the header ends at its last licence line: prose after it, in the same run, is not exempt
    return set(run[: run.index(named[-1]) + 1])


def _pep723_metadata_lines(comments: dict[int, str]) -> set[int]:
    # a block ends at its bare `# ///` twin; PEP 723 ignores an unclosed block
    spans: set[int] = set()
    block: list[int] = []
    for line in sorted(comments):
        match = METADATA_DELIMITER.match(comments[line])
        if match is not None and match["name"] is not None:
            block.append(line)
        elif match is not None:
            spans.update(block)
            block = []
        elif block:
            block.append(line)
    return spans


class CommentRun(NamedTuple):
    start: int
    count: int


def long_comment_runs(source: str) -> list[CommentRun]:
    comments = _comment_lines(source)
    metadata = _pep723_metadata_lines(comments) | _licence_header_lines(comments)
    lines = [line for line in sorted(comments) if line not in metadata]
    runs: list[CommentRun] = []
    start: int | None = None
    previous = 0
    for line in lines:
        if start is not None and line == previous + 1:
            previous = line
            continue
        if start is not None:
            runs.append(CommentRun(start=start, count=previous - start + 1))
        start, previous = line, line
    if start is not None:
        runs.append(CommentRun(start=start, count=previous - start + 1))
    return [run for run in runs if run.count >= 2]
