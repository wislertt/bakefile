import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from bake import Context
from bakelib.spaces.base.ci_context import PullRequestLookupError
from bakelib.utils.data_branch import remote_location, run_git
from bakelib.utils.plain_output import PLAIN_OUTPUT_ENV

GITHUB_PULL_REQUEST_REF = "refs/pull/{number}/head"
# gh's exit code when it holds no credentials for the host
_GH_NOT_LOGGED_IN = 4
_NO_PERMISSION = "Resource not accessible by integration"
_BRANCH_PREFIX = "refs/heads/"
_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class GitHubPullRequests:
    ctx: Context
    repo: str
    host: str
    # the deployed branch, whose merged pull requests are the ones looked for
    branch: str
    unavailable: str | None = None
    pull_request_ref: str = GITHUB_PULL_REQUEST_REF
    # a branch guessed for a tag may not be where its pull requests merged
    finds_direct_pushes: bool = True

    def pull_request_of(self, sha: str) -> int | None:
        if self.unavailable:
            raise PullRequestLookupError(self.unavailable)
        gh = shutil.which("gh")
        if gh is None:
            raise PullRequestLookupError("gh is not on the path")
        # gh reads GH_TOKEN or its own login: bake never sees a token
        try:
            result = self.ctx.run(
                [gh, "api", "--hostname", self.host, f"repos/{self.repo}/commits/{sha}/pulls"],
                capture_output=True,
                check=False,
                echo=False,
                stream=False,
                env=PLAIN_OUTPUT_ENV,
                dry_run=False,
                timeout=_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise PullRequestLookupError(f"gh api took over {_TIMEOUT_SECONDS}s") from None
        except OSError as exc:
            raise PullRequestLookupError(f"gh could not run: {exc}") from None
        if result.returncode:
            raise PullRequestLookupError(_why(result.returncode, result.stderr or ""))
        try:
            pulls = json.loads(result.stdout or "")
        except ValueError:
            raise PullRequestLookupError("gh api gave no JSON") from None
        return _merged_pull_request(pulls, sha, self.branch)


def _why(code: int, stderr: str) -> str:
    if code == _GH_NOT_LOGGED_IN:
        return "gh is not logged in"
    if _NO_PERMISSION in stderr:
        return "the token lacks the pull-requests: read permission"
    lines = stderr.strip().splitlines()
    return f"gh api failed: {lines[0][:200]}" if lines else f"gh api exited {code}"


def _merged_pull_request(pulls: Any, sha: str, branch: str) -> int | None:
    if not isinstance(pulls, list):
        raise PullRequestLookupError("gh api gave no list of pull requests")
    merged = [
        pull
        for pull in pulls
        if isinstance(pull, dict)
        and pull.get("merged_at")
        and type(pull.get("number")) is int
        and isinstance(base := pull.get("base"), dict)
        and base.get("ref") == branch
    ]
    # a rebase merge's earlier commits are not the merge commit, so any merged one counts
    merged.sort(key=lambda pull: pull.get("merge_commit_sha") != sha)
    return merged[0]["number"] if merged else None


# a tag's deploy ships from the default branch, the only base it can name
def github_pull_requests(
    ctx: Context, *, repo: str, ref: str, server_url: str, default_branch: str | None = None
) -> GitHubPullRequests:
    branch = ref.removeprefix(_BRANCH_PREFIX) if ref.startswith(_BRANCH_PREFIX) else default_branch
    if server_url:
        host = urlsplit(server_url).hostname or ""
    else:
        url = (run_git(ctx, "config", "--get", "remote.origin.url").stdout or "").strip()
        host = remote_location(url)[0] if url else ""
    unavailable = None
    if not repo:
        unavailable = "the deploy event names no repo"
    elif not host:
        unavailable = "the origin remote names no host"
    elif not branch:
        unavailable = f"{ref or 'the deploy'} names no branch and the default branch is unknown"
    return GitHubPullRequests(
        ctx,
        repo,
        host,
        branch or "",
        unavailable,
        finds_direct_pushes=ref.startswith(_BRANCH_PREFIX),
    )
