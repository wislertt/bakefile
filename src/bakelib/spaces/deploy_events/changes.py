import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime

from bake import Context
from bakelib.spaces.github_actions.ci_context import is_github_pull_request
from bakelib.utils.data_branch import UPLOAD_PACK, branch_tip, run_git

from .event import Change, DeployEvent, check_run_id, is_fix
from .pull_requests import PullRequestLookup, PullRequestLookupError
from .record import STORAGE_FOLDER
from .regressed_in import TAG_FORM, TRAILER, trailer_values

MERGE_SOURCE = "merge"
PULL_REQUEST_SOURCE = "pull-request"
AUTHOR_DATE_SOURCE = "author-date"
# a commit no pull request lookup or subject tied to a pull request, left out of lead time
UNLINKED_SOURCE = "unlinked"

_SQUASH_PR = re.compile(r"\(#(\d+)\)$", re.ASCII)
_MERGE_PR = re.compile(r"^Merge pull request #(\d+) ", re.ASCII)
_DEPLOYED = "-deployed-"
_FETCH = ("fetch", "--quiet", "--no-tags", UPLOAD_PACK, "origin")


@dataclass(frozen=True)
class ShippedChanges:
    range_start: str
    fixes: tuple[str, ...]
    changes: tuple[Change, ...]
    warnings: tuple[str, ...] = ()


# the lookup was unavailable, so only the commit's subject can name its pull request
_UNKNOWN = -1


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
        # scrubbed, so a replace ref shows no other events and no inherited setting runs a program
        return run_git(self.ctx, *args, check=check)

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
    pull_requests: PullRequestLookup | None = None,
) -> ShippedChanges:
    if pull_requests is not None:
        pull_request_ref = pull_request_ref or pull_requests.pull_request_ref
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
        for tag in trailer_values(git.ctx, commit.message)
        if _is_fix(git, tag)
    )
    links = _pull_request_links(git, shipped, pull_requests)
    changes = tuple(
        _change(git, commit, link)
        for index, (commit, link) in enumerate(zip(shipped, links, strict=True))
        if not _rebased_after(shipped, links, index)
    )
    return ShippedChanges(
        range_start=start, fixes=fixes, changes=changes, warnings=tuple(git.warnings)
    )


def _pull_request_links(
    git: Git, shipped: list[_Commit], pull_requests: PullRequestLookup | None
) -> list[int | None]:
    links: list[int | None] = []
    for commit in shipped:
        if pull_requests is None:
            links.append(_UNKNOWN)
            continue
        try:
            links.append(pull_requests.pull_request_of(commit.sha))
        except PullRequestLookupError as unavailable:
            git.warnings.append(
                f"no pull request lookup ({unavailable}), so a change is linked only by "
                "a (#N) or merge commit subject"
            )
            pull_requests = None
            links.append(_UNKNOWN)
    return links


# a rebase merge puts each commit of its pull request on the branch: the first stands for all
def _rebased_after(shipped: list[_Commit], links: list[int | None], index: int) -> bool:
    link = links[index]
    return (
        index > 0
        and link not in (None, _UNKNOWN)
        and links[index - 1] == link
        and len(shipped[index].parents) == 1
        and len(shipped[index - 1].parents) == 1
    )


def _is_fix(git: Git, tag: str) -> bool:
    if is_fix(tag):
        return True
    # a direct push to the default branch skips the pull request check
    git.warnings.append(
        f"{TRAILER}: {tag!r} is not a {TAG_FORM} or <unit>@{TAG_FORM} release tag: dropped"
    )
    return False


def fetch_storage_tip(git: Git, branch: str) -> str | None:
    ref = f"refs/heads/{branch}"
    listed = git.run("ls-remote", "--exit-code", "--heads", UPLOAD_PACK, "origin", ref, check=False)
    tip = branch_tip(listed, branch)
    if tip is None:
        return None
    if git.run(*_FETCH, tip, check=False).returncode == 0:
        return tip
    # a server may refuse a sha it no longer advertises, as when a writer moved the branch since
    git.run(*_FETCH, ref)
    return git.out("rev-parse", "FETCH_HEAD")


# <UTC time>-<version>-<kind>-<run id>.json; a version may hold "-deployed-", so split at the last
def _is_deployed_file(name: str) -> bool:
    stem, found, run_file = name.rpartition(_DEPLOYED)
    return (
        bool(found)
        and "\n" not in stem
        and "-" in stem[1:-1]
        and run_file.endswith(".json")
        and _is_run_id(run_file.removesuffix(".json"))
    )


def _is_run_id(value: str) -> bool:
    try:
        check_run_id(value)
    except ValueError:
        return False
    return True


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
    folder = f"{STORAGE_FOLDER}/{unit}/{env}/"
    listed = git.out("ls-tree", "-r", "-z", "--full-tree", "--name-only", tip, "--", folder)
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


def _change(git: Git, commit: _Commit, link: int | None) -> Change:
    subject = commit.message.partition("\n")[0]
    if len(commit.parents) > 1:
        merged = _MERGE_PR.match(subject)
        first, second = commit.parents[:2]
        times = [_time(at) for at in git.lines("log", "--format=%at", f"{first}..{second}")]
        named = int(merged[1]) if merged else None
        return Change(
            pr=named if link in (None, _UNKNOWN) else link,
            first_commit_time=min(times, default=None),
            source=MERGE_SOURCE,
        )
    if link is None:
        # the lookup found no pull request: a direct push, whose author date is its first commit
        return Change(pr=None, first_commit_time=commit.time, source=AUTHOR_DATE_SOURCE)
    if link == _UNKNOWN:
        squashed = _SQUASH_PR.search(subject)
        if not squashed:
            return Change(pr=None, first_commit_time=commit.time, source=UNLINKED_SOURCE)
        link = int(squashed[1])
    return Change(
        pr=link, first_commit_time=_first_commit_time(git, commit, link), source=PULL_REQUEST_SOURCE
    )


def _first_commit_time(git: Git, commit: _Commit, number: int) -> datetime | None:
    if not git.pull_request_ref:
        return None
    try:
        times = _pull_request_times(
            git, git.pull_request_ref, str(number), commit.parents, follow_sub_prs=True
        )
    except _PullRequestFetchError as missing:
        git.warnings.append(
            f"pull request #{missing.number} of {commit.sha[:7]} could not be fetched, "
            "so its change has no time"
        )
        return None
    return min(times, default=None)


def _pull_request_times(
    git: Git, ref: str, number: str, base: list[str], *, follow_sub_prs: bool
) -> list[datetime]:
    fetched = git.run(*_FETCH, ref.format(number=number), check=False)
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
