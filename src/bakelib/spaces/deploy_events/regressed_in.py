import re
import tempfile
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path

from bake import Context

TRAILER = "Regressed-in"
TAG_FORM = "vX.Y.Z"

_TAG = re.compile(r"v\d+\.\d+\.\d+", re.ASCII)

_MENTION = re.compile(rf"^[ \t]*{TRAILER}[ \t]*:", re.IGNORECASE | re.MULTILINE)

# GitHub ends a squash or merge message with these, after the PR body
_APPENDED_RULE = "---------"
_APPENDED = re.compile(r"(Co-authored-by|Signed-off-by)[ \t]*:", re.IGNORECASE)


@dataclass(frozen=True)
class RegressedIn:
    tags: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _git(ctx: Context, *args: str) -> str:
    result = ctx.run(
        ["git", *args],
        capture_output=True,
        check=True,
        stream=False,
        echo=False,
        color=False,
        dry_run=False,
    )
    return result.stdout or ""


def is_release_tag(value: str) -> bool:
    return bool(_TAG.fullmatch(value))


# a unit holds no "@", so the first one ends it; a bare tag names no unit
def unit_and_tag(value: str) -> tuple[str | None, str]:
    unit, found, tag = value.partition("@")
    return (unit, tag) if found else (None, value)


def _is_appended(paragraph: list[str]) -> bool:
    return all(line == _APPENDED_RULE or _APPENDED.match(line) for line in paragraph)


def without_appended_trailers(message: str) -> str:
    lines = message.rstrip().splitlines()
    blanks = [index for index, line in enumerate(lines) if not line.strip()]
    while blanks and _is_appended(lines[blanks[-1] + 1 :]):
        lines = lines[: blanks.pop()]
        while blanks and blanks[-1] == len(lines) - 1:
            lines = lines[: blanks.pop()]
    return "\n".join(lines).rstrip() + "\n"


def trailer_values(ctx: Context, body: str) -> list[str]:
    return _trailer_values(ctx, without_appended_trailers(body))


def _trailer_values(ctx: Context, message: str) -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "body.txt")
        path.write_text(message, encoding="utf-8")
        # git log reads a commit's trailers past a `---` line, so the check must too
        parsed = _git(ctx, "interpret-trailers", "--parse", "--no-divider", str(path))
    values = []
    for line in parsed.splitlines():
        key, _, value = line.partition(":")
        if key.strip().casefold() == TRAILER.casefold():
            values.append(value.strip())
    return values


def _tags_on_origin(ctx: Context, tags: list[str]) -> set[str]:
    listed = _git(ctx, "ls-remote", "--tags", "origin", *(f"refs/tags/{tag}" for tag in tags))
    refs = (line.partition("\t")[2] for line in listed.splitlines())
    return {ref.removeprefix("refs/tags/").removesuffix("^{}") for ref in refs}


def _unit_problem(value: str, units: Collection[str]) -> str | None:
    unit, _ = unit_and_tag(value)
    known = ", ".join(sorted(units))
    if unit is None:
        if len(units) > 1:
            return (
                f"{TRAILER}: {value} names no Deploy unit, and this repo has several; "
                f"write it as <unit>@{value}, with one of: {known}"
            )
        return None
    if unit not in units:
        return f"{TRAILER}: {value} names {unit!r}, not a Deploy unit of this repo: {known}"
    return None


# the squash commit's message as GitHub builds it with the PR_TITLE and PR_BODY settings
def squash_message(title: str, body: str, *, number: str | None = None) -> str:
    if not title:
        return body
    subject = f"{title} (#{number})" if number else title
    return f"{subject}\n\n{body}" if body else subject


def check_body(ctx: Context, body: str, *, units: Collection[str]) -> RegressedIn:
    # the recorder splits lines as splitlines() does, at \u2028 too, so the check reads that text
    message = without_appended_trailers(body)
    mentions = len(_MENTION.findall(message))
    if not mentions:
        return RegressedIn()
    values = _trailer_values(ctx, message)
    if len(values) < mentions:
        return RegressedIn(
            tags=values,
            problems=[
                f"git does not read every {TRAILER} line as a trailer: put them in their own "
                f"last paragraph of the PR body, after a blank line, with nothing after them but "
                f"Co-authored-by or Signed-off-by paragraphs"
            ],
        )
    problems = []
    for value in values:
        if not is_release_tag(unit_and_tag(value)[1]):
            problems.append(
                f"{TRAILER}: {value} is not a release tag; write it as {TAG_FORM} or "
                f"<unit>@{TAG_FORM}, such as v1.2.3"
            )
        elif (problem := _unit_problem(value, units)) is not None:
            problems.append(problem)
    if problems:
        return RegressedIn(tags=values, problems=problems)
    tags = [unit_and_tag(value)[1] for value in values]
    on_origin = _tags_on_origin(ctx, list(dict.fromkeys(tags)))
    problems = [
        f"{TRAILER}: {value} names a tag that does not exist on origin"
        for value, tag in zip(values, tags, strict=True)
        if tag not in on_origin
    ]
    return RegressedIn(tags=values, problems=problems)
