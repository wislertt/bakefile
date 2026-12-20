import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from bake import Context

TRAILER = "Regressed-in"
TAG_FORM = "vX.Y.Z"

_TAG = re.compile(r"v\d+\.\d+\.\d+", re.ASCII)

_MENTION = re.compile(rf"^[ \t]*{TRAILER}[ \t]*:", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class RegressedIn:
    tags: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _git(ctx: Context, *args: str) -> str:
    result = ctx.run(
        ["git", *args],
        capture_output=True,
        stream=False,
        echo=False,
        color=False,
        dry_run=False,
    )
    return result.stdout or ""


def is_release_tag(value: str) -> bool:
    return bool(_TAG.fullmatch(value))


def trailer_values(ctx: Context, body: str) -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        message = Path(folder, "body.txt")
        message.write_text(body, encoding="utf-8")
        # git log reads a commit's trailers past a `---` line, so the check must too
        parsed = _git(ctx, "interpret-trailers", "--parse", "--no-divider", str(message))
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


def check_body(ctx: Context, body: str) -> RegressedIn:
    mentions = len(_MENTION.findall(body))
    if not mentions:
        return RegressedIn()
    tags = trailer_values(ctx, body)
    if len(tags) < mentions:
        return RegressedIn(
            tags=tags,
            problems=[
                f"git does not read every {TRAILER} line as a trailer: put them in their own "
                f"last paragraph of the PR body, after a blank line and with no text after them"
            ],
        )
    problems = [
        f"{TRAILER}: {tag} is not a release tag; write it as {TAG_FORM}, such as v1.2.3"
        for tag in tags
        if not is_release_tag(tag)
    ]
    if problems:
        return RegressedIn(tags=tags, problems=problems)
    on_origin = _tags_on_origin(ctx, tags)
    problems = [
        f"{TRAILER}: {tag} names a tag that does not exist on origin"
        for tag in tags
        if tag not in on_origin
    ]
    return RegressedIn(tags=tags, problems=problems)
