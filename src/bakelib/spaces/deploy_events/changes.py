import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime

from bake import Context
from bakelib.spaces.base.deployable import DEFAULT_UNIT
from bakelib.spaces.github_actions.ci_context import is_github_pull_request

from .event import Change, DeployEvent, is_fix
from .regressed_in import TAG_FORM, TRAILER, trailer_values

STORAGE_FOLDER = "deploys"
MERGE_SOURCE = "merge"
PULL_REQUEST_SOURCE = "pull-request"
AUTHOR_DATE_SOURCE = "author-date"
CO_AUTHOR_RULE = "---------"
CO_AUTHOR = "Co-authored-by:"

_SQUASH_PR = re.compile(r"\(#(\d+)\)$", re.ASCII)
_MERGE_PR = re.compile(r"^Merge pull request #(\d+) ", re.ASCII)
_DEPLOYED = "-deployed-"
_RUN_ID_FILE = re.compile(r"\d{1,20}\.json", re.ASCII)
# a missing ref makes `git ls-remote --exit-code` exit 2
_NO_MATCHING_REF = 2


@dataclass(frozen=True)
class ShippedChanges:
    range_start: str
    fixes: tuple[str, ...]
    changes: tuple[Change, ...]
    warnings: tuple[str, ...] = ()


class _PullRequestFetchError(Exception):
    def __init__(self, number: str) -> None:
        super().__init__(number)
        self.number = number


@dataclass(frozen=True)
class _Commit:
    sha: str
    time: datetime
    parents: list[str]
    message: str


class Git:
    def __init__(self, ctx: Context, pull_request_ref: str | None = None) -> None:
        self.ctx = ctx
        self.pull_request_ref = pull_request_ref
        self.warnings: list[str] = []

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
        return _Commit(sha, _time(at), parents.split(), message)


def _time(epoch: str) -> datetime:
    return datetime.fromtimestamp(int(epoch), UTC)


def shipped_changes(
    ctx: Context,
    *,
    head: str,
    unit: str,
    env: str,
    branch: str,
    pull_request_ref: str | None = None,
    production: bool = True,
) -> ShippedChanges:
    git = Git(ctx, pull_request_ref)
    if git.out("rev-parse", "--is-shallow-repository") == "true":
        raise ValueError("the clone is shallow: check out with fetch-depth: 0")
    last = _last_deploy(git, head, unit, env, branch, production=production)
    start = last or _previous_tag(git, head)
    if start:
        commits = git.lines("rev-list", "--reverse", "--first-parent", f"{start}..{head}")
    else:
        start, commits = head, [head]
    shipped = [git.commit(sha) for sha in commits]
    fixes = tuple(
        tag
        for commit in shipped
        for tag in trailer_values(git.ctx, without_co_authors(commit.message))
        if _is_fix(git, tag)
    )
    changes = tuple(_change(git, commit) for commit in shipped)
    return ShippedChanges(
        range_start=start, fixes=fixes, changes=changes, warnings=tuple(git.warnings)
    )


def _is_fix(git: Git, tag: str) -> bool:
    # a direct push to main skips the pull request check
    if is_fix(tag):
        return True
    git.warnings.append(
        f"{TRAILER}: {tag!r} is not a {TAG_FORM} or <unit>@{TAG_FORM} release tag: dropped"
    )
    return False


def without_co_authors(message: str) -> str:
    lines = message.splitlines()
    if CO_AUTHOR_RULE in lines:
        rule = len(lines) - 1 - lines[::-1].index(CO_AUTHOR_RULE)
        after = lines[rule + 1 :]
        if all(not line.strip() or line.startswith(CO_AUTHOR) for line in after):
            lines = lines[:rule]
    return "\n".join(lines).rstrip() + "\n"


def fetch_storage_tip(git: Git, branch: str) -> str | None:
    ref = f"refs/heads/{branch}"
    listed = git.run("ls-remote", "--exit-code", "--heads", "origin", ref, check=False)
    if listed.returncode == _NO_MATCHING_REF:
        return None
    listed.check_returncode()
    git.run("fetch", "--quiet", "--no-tags", "origin", ref)
    return git.out("rev-parse", "FETCH_HEAD")


# <UTC time>-<version>-<kind>-<run id>.json; a version may hold "-deployed-", so split at the last
def _is_deployed_file(name: str) -> bool:
    stem, found, run_file = name.rpartition(_DEPLOYED)
    return (
        bool(found)
        and "\n" not in stem
        and "-" in stem[1:-1]
        and _RUN_ID_FILE.fullmatch(run_file) is not None
    )


def is_from_pull_request(event: DeployEvent) -> bool:
    if event.from_pull_request is not None:
        return event.from_pull_request
    # an event recorded before from_pull_request existed came from GitHub Actions
    return is_github_pull_request(event.event_name)


def _last_deploy(
    git: Git, head: str, unit: str, env: str, branch: str, *, production: bool
) -> str | None:
    tip = fetch_storage_tip(git, branch)
    if tip is None:
        return None
    folders = [f"{STORAGE_FOLDER}/{unit}/{env}/"]
    if unit == DEFAULT_UNIT:
        # events stored before the unit sit at deploys/<env>/ and read as unit default
        folders.append(f"{STORAGE_FOLDER}/{env}/")
    listed = git.out("ls-tree", "-r", "-z", "--name-only", tip, "--", *folders)
    paths = set(filter(None, listed.split("\0")))
    # names start with the UTC time, and a blob:none checkout fetches each file it reads
    for path in sorted(paths, key=lambda path: path.rpartition("/")[2], reverse=True):
        if not _is_deployed_file(path.rpartition("/")[2]):
            continue
        try:
            event = DeployEvent.from_json(git.out("show", f"{tip}:{path}"))
        except ValueError as exc:
            git.warnings.append(f"skipped the unreadable deploy event {path}: {exc}")
            continue
        # deploys/<env>/ also holds the folders of a unit named <env>
        mine = (event.unit, event.env, event.production) == (unit, env, production)
        # a pull request's head is not on main, and main ships its changes again
        shipped = (
            mine and event.kind == "deployed" and event.sha and not is_from_pull_request(event)
        )
        if shipped and _is_ancestor(git, event.sha, head):
            return event.sha
    return None


def _is_ancestor(git: Git, sha: str, head: str) -> bool:
    # an event from a rewritten history may name a commit this clone lacks
    if git.run("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode:
        return False
    checked = git.run("merge-base", "--is-ancestor", sha, head, check=False)
    if checked.returncode > 1:
        checked.check_returncode()
    return checked.returncode == 0


def _previous_tag(git: Git, head: str) -> str | None:
    parents = git.out("log", "-1", "--format=%P", head).split()
    if not parents:
        return None
    parent = parents[0]
    if not git.out("tag", "--list", "v*", "--merged", parent):
        return None
    tag = git.out("describe", "--tags", "--abbrev=0", "--match", "v*", parent)
    return git.out("rev-parse", f"{tag}^{{commit}}")


def _change(git: Git, commit: _Commit) -> Change:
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
    ref = git.pull_request_ref
    if squashed and ref:
        try:
            times = _pull_request_times(git, ref, squashed[1], commit.parents, follow_sub_prs=True)
        except _PullRequestFetchError as missing:
            git.warnings.append(
                f"pull request #{missing.number} of {commit.sha[:7]} could not be fetched, "
                "so its change has no time"
            )
            times = []
        return Change(
            pr=int(squashed[1]),
            first_commit_time=min(times, default=None),
            source=PULL_REQUEST_SOURCE,
        )
    return Change(pr=None, first_commit_time=commit.time, source=AUTHOR_DATE_SOURCE)


def _pull_request_times(
    git: Git, ref: str, number: str, base: list[str], *, follow_sub_prs: bool
) -> list[datetime]:
    fetched = git.run(
        "fetch", "--quiet", "--no-tags", "origin", ref.format(number=number), check=False
    )
    if fetched.returncode:
        raise _PullRequestFetchError(number)
    rows = git.lines("log", "--format=%at%x00%P%x00%s", "FETCH_HEAD", *(f"^{p}" for p in base[:1]))
    times = []
    for row in rows:
        at, parents, subject = row.split("\0", 2)
        times.append(_time(at))
        sub_pr = _SQUASH_PR.search(subject)
        if follow_sub_prs and sub_pr:
            times += _pull_request_times(git, ref, sub_pr[1], parents.split(), follow_sub_prs=False)
    return times
