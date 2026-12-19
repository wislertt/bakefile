import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime

from bake import Context

from .event import Change, DeployEvent
from .regressed_in import trailer_values

STORAGE_FOLDER = "deploys"
MERGE_SOURCE = "merge"
PULL_REQUEST_SOURCE = "pull-request"
AUTHOR_DATE_SOURCE = "author-date"
CO_AUTHOR_RULE = "---------"
CO_AUTHOR = "Co-authored-by:"

_SQUASH_PR = re.compile(r"\(#([0-9]+)\)$")
_MERGE_PR = re.compile(r"^Merge pull request #([0-9]+) ")
_DEPLOYED_FILE = "-deployed-"
# a missing ref makes `git ls-remote --exit-code` exit 2
_NO_MATCHING_REF = 2


@dataclass(frozen=True)
class ShippedChanges:
    range_start: str
    fixes: tuple[str, ...]
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class _Commit:
    time: datetime
    parents: list[str]
    message: str


class _Git:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return self.ctx.run(
            ["git", *args],
            capture_output=True,
            check=check,
            stream=False,
            echo=False,
            color=False,
            dry_run=False,
        )

    def out(self, *args: str) -> str:
        return (self.run(*args).stdout or "").strip()

    def lines(self, *args: str) -> list[str]:
        return self.out(*args).splitlines()

    def commit(self, sha: str) -> _Commit:
        at, parents, message = self.out("log", "-1", "--format=%at%n%P%n%B", sha).split("\n", 2)
        return _Commit(_time(at), parents.split(), message)


def _time(epoch: str) -> datetime:
    return datetime.fromtimestamp(int(epoch), UTC)


def shipped_changes(ctx: Context, *, head: str, env: str, branch: str) -> ShippedChanges:
    git = _Git(ctx)
    if git.out("rev-parse", "--is-shallow-repository") == "true":
        raise ValueError("the clone is shallow: check out with fetch-depth: 0")
    start = _last_deploy(git, head, env, branch) or _previous_tag(git, head)
    if start:
        commits = git.lines("rev-list", "--reverse", "--first-parent", f"{start}..{head}")
    else:
        start, commits = head, [head]
    shipped = [git.commit(sha) for sha in commits]
    return ShippedChanges(
        range_start=start,
        fixes=tuple(
            tag
            for commit in shipped
            for tag in trailer_values(git.ctx, without_co_authors(commit.message))
        ),
        changes=tuple(_change(git, commit) for commit in shipped),
    )


def without_co_authors(message: str) -> str:
    lines = message.splitlines()
    if CO_AUTHOR_RULE in lines:
        rule = len(lines) - 1 - lines[::-1].index(CO_AUTHOR_RULE)
        after = lines[rule + 1 :]
        if all(not line.strip() or line.startswith(CO_AUTHOR) for line in after):
            lines = lines[:rule]
    return "\n".join(lines).rstrip() + "\n"


def _last_deploy(git: _Git, head: str, env: str, branch: str) -> str | None:
    ref = f"refs/heads/{branch}"
    listed = git.run("ls-remote", "--exit-code", "--heads", "origin", ref, check=False)
    if listed.returncode == _NO_MATCHING_REF:
        return None
    listed.check_returncode()
    git.run("fetch", "--quiet", "--no-tags", "origin", ref)
    tip = git.out("rev-parse", "FETCH_HEAD")
    paths = git.lines("ls-tree", "-r", "--name-only", tip, "--", f"{STORAGE_FOLDER}/{env}/")
    # names start with the UTC time, and a blob:none checkout fetches each file it reads
    for path in sorted(paths, reverse=True):
        if _DEPLOYED_FILE not in path.rpartition("/")[2]:
            continue
        event = DeployEvent.from_json(git.out("show", f"{tip}:{path}"))
        shipped = event.kind == "deployed" and event.production and event.sha
        if shipped and _is_ancestor(git, event.sha, head):
            return event.sha
    return None


def _is_ancestor(git: _Git, sha: str, head: str) -> bool:
    # an event from a rewritten history may name a commit this clone lacks
    if git.run("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode:
        return False
    checked = git.run("merge-base", "--is-ancestor", sha, head, check=False)
    if checked.returncode > 1:
        checked.check_returncode()
    return checked.returncode == 0


def _previous_tag(git: _Git, head: str) -> str | None:
    parents = git.out("log", "-1", "--format=%P", head).split()
    if not parents:
        return None
    parent = parents[0]
    if not git.out("tag", "--list", "v*", "--merged", parent):
        return None
    tag = git.out("describe", "--tags", "--abbrev=0", "--match", "v*", parent)
    return git.out("rev-parse", f"{tag}^{{commit}}")


def _change(git: _Git, commit: _Commit) -> Change:
    subject = commit.message.partition("\n")[0]
    if len(commit.parents) > 1:
        merged = _MERGE_PR.match(subject)
        first, second = commit.parents[:2]
        times = [_time(at) for at in git.lines("log", "--format=%at", f"{first}..{second}")]
        return Change(
            pr=int(merged[1]) if merged else None,
            first_commit_time=min(times, default=None),
            source=MERGE_SOURCE,
        )
    squashed = _SQUASH_PR.search(subject)
    if squashed:
        times = _pull_request_times(git, squashed[1], commit.parents, follow_sub_prs=True)
        return Change(
            pr=int(squashed[1]),
            first_commit_time=min(times, default=None),
            source=PULL_REQUEST_SOURCE,
        )
    return Change(pr=None, first_commit_time=commit.time, source=AUTHOR_DATE_SOURCE)


def _pull_request_times(
    git: _Git, number: str, base: list[str], *, follow_sub_prs: bool
) -> list[datetime]:
    git.run("fetch", "--quiet", "--no-tags", "origin", f"refs/pull/{number}/head")
    rows = git.lines("log", "--format=%at%x00%P%x00%s", "FETCH_HEAD", *(f"^{p}" for p in base[:1]))
    times = []
    for row in rows:
        at, parents, subject = row.split("\0", 2)
        times.append(_time(at))
        sub_pr = _SQUASH_PR.search(subject)
        if follow_sub_prs and sub_pr:
            times += _pull_request_times(git, sub_pr[1], parents.split(), follow_sub_prs=False)
    return times
