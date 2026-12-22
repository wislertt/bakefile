import uuid
from pathlib import Path, PurePath

from bake import Context
from bake.utils.settings import bake_settings
from bakelib.spaces.base.ci_context import CiContext, CiRun
from bakelib.spaces.github_actions.pull_requests import GitHubPullRequests, github_pull_requests
from bakelib.utils.data_branch import remote_location, run_git

from .event import EventSource
from .record import PENDING_FOLDER

ORIGIN = "origin"
GITHUB_HOST = "github.com"
# a path with no host, such as a bare repo on disk, names the repo by its last two folders
_LOCAL_REPO_PARTS = 2


def _git(ctx: Context, *args: str) -> str | None:
    result = run_git(ctx, *args)
    return (result.stdout or "").strip() if result.returncode == 0 else None


# a clean filter is a program git status runs on a file whose stat changed
def _without_filters(ctx: Context) -> list[str]:
    listed = _git(ctx, "config", "--name-only", "--get-regexp", r"^filter\..*\.(clean|process)$")
    drivers = sorted({name.rpartition(".")[0] for name in (listed or "").splitlines()})
    return [
        option
        for driver in drivers
        for setting in ("clean=", "process=", "required=false")
        for option in ("-c", f"{driver}.{setting}")
    ]


def repo_of_url(url: str) -> str:
    host, path = remote_location(url)
    parts = PurePath(path).parts
    return "/".join(parts if host else parts[-_LOCAL_REPO_PARTS:])


class GitRunContext(CiContext):
    is_ci = False

    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx

    def run(self) -> CiRun:
        values: dict[str, str] = {"run_id": str(uuid.uuid4())}
        unreadable: dict[str, str] = {}
        # the configured url, never one an insteadOf rewrites, and never the credentials in it
        url = _git(self.ctx, "config", "--get", f"remote.{ORIGIN}.url")
        if url:
            values["repo"] = repo_of_url(url)
        else:
            unreadable["repo"] = f"the {ORIGIN} remote has no url"
        ref = _git(self.ctx, "symbolic-ref", "--quiet", "HEAD")
        if ref:
            values["ref"] = ref
        else:
            unreadable["ref"] = "HEAD is on no branch"
        return CiRun(**values, unreadable=unreadable)

    def from_pull_request(self, event_name: str) -> bool | None:
        _ = event_name
        return False

    # gh reads the user's login; another forge's origin has no pull requests gh can find
    def pull_request_lookup(
        self, ctx: Context, *, repo: str, ref: str
    ) -> GitHubPullRequests | None:
        url = _git(ctx, "config", "--get", f"remote.{ORIGIN}.url")
        if not url or remote_location(url)[0] != GITHUB_HOST:
            return None
        return github_pull_requests(ctx, repo=repo, ref=ref, server_url="")


def recording_context(ctx: Context, ci: CiContext) -> tuple[EventSource, CiContext]:
    if bake_settings.github_actions:
        # pre-3.15-lazy
        from bakelib.spaces.github_actions.ci_context import GitHubActionsContext

        return "github-actions", GitHubActionsContext()
    if bake_settings.ci:
        return "ci", ci if ci.is_ci else GitRunContext(ctx)
    return "local", GitRunContext(ctx)


def has_tracked_changes(ctx: Context) -> bool | None:
    status = _git(
        ctx,
        "--no-optional-locks",
        *_without_filters(ctx),
        "status",
        "--porcelain",
        "--untracked-files=no",
    )
    return None if status is None else bool(status)


def pending_folder(ctx: Context) -> Path | None:
    common = _git(ctx, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common) / PENDING_FOLDER if common else None
