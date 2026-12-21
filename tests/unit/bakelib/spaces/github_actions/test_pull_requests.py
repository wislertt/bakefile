import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bake.cli.common.context import context
from bakelib.spaces.base.ci_context import PullRequestLookupError
from bakelib.spaces.github_actions import pull_requests
from bakelib.spaces.github_actions.pull_requests import GitHubPullRequests, github_pull_requests

SHA = "1" * 40
OTHER = "2" * 40
GH = "/bin/gh"


def _pull(number: int, *, merged: bool = True, base: str = "main", merge: str = OTHER) -> dict:
    return {
        "number": number,
        "merged_at": "2026-12-21T10:24:20Z" if merged else None,
        "base": {"ref": base},
        "merge_commit_sha": merge,
    }


class FakeGh:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, on_path: bool = True) -> None:
        self.calls: list[list[str]] = []
        self.reply: tuple[int, str, str] | BaseException = (0, "[]", "")
        self.origin = ""
        monkeypatch.setattr(pull_requests.shutil, "which", lambda _: GH if on_path else None)
        monkeypatch.setattr(Context, "run", self.run)

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            code = 0 if self.origin else 1
            return subprocess.CompletedProcess(cmd, code, stdout=self.origin, stderr="")
        self.calls.append(cmd)
        assert kwargs["echo"] is False
        assert kwargs["timeout"] == 30
        if isinstance(self.reply, BaseException):
            raise self.reply
        code, out, err = self.reply
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr=err)

    def pulls(self, *pulls: dict) -> None:
        self.reply = (0, json.dumps(list(pulls)), "")


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> FakeGh:
    return FakeGh(monkeypatch)


def _lookup(tmp_path: Path, branch: str = "main", host: str = "github.com") -> Any:
    return GitHubPullRequests(context(chdir=tmp_path), "octo/widgets", host, branch)


def test_a_squash_commit_is_linked_to_the_pull_request_it_merged(
    tmp_path: Path, gh: FakeGh
) -> None:
    gh.pulls(_pull(3, merge=OTHER), _pull(259, merge=SHA))

    assert _lookup(tmp_path).pull_request_of(SHA) == 259
    assert gh.calls == [
        [GH, "api", "--hostname", "github.com", f"repos/octo/widgets/commits/{SHA}/pulls"]
    ]


@pytest.mark.parametrize(
    ("pulls", "found"),
    [
        ([_pull(31)], 31),
        ([_pull(5, merged=False), _pull(6, base="develop")], None),
        ([], None),
        ([{"number": "7", "merged_at": "x"}, "junk"], None),
        ([{"number": 8, "merged_at": "x", "base": "main"}], None),
    ],
    ids=["rebased-commit", "open-or-other-branch", "direct-push", "malformed", "base-not-a-dict"],
)
def test_only_a_merged_pull_request_into_the_branch_counts(
    tmp_path: Path, gh: FakeGh, pulls: list[Any], found: int | None
) -> None:
    gh.reply = (0, json.dumps(pulls), "")

    assert _lookup(tmp_path).pull_request_of(SHA) == found


def test_another_host_is_named_to_gh(tmp_path: Path, gh: FakeGh) -> None:
    _lookup(tmp_path, host="ghe.example.com").pull_request_of(SHA)

    assert gh.calls[0][:4] == [GH, "api", "--hostname", "ghe.example.com"]


@pytest.mark.parametrize(
    ("reply", "why"),
    [
        (
            (4, "", "To get started with GitHub CLI, please run:  gh auth login"),
            "gh is not logged in",
        ),
        (
            (1, "", "gh: Resource not accessible by integration (HTTP 403)\n"),
            "the token lacks the pull-requests: read permission",
        ),
        ((1, "", "gh: Not Found (HTTP 404)\nmore\n"), "gh api failed: gh: Not Found (HTTP 404)"),
        ((1, "", ""), "gh api exited 1"),
        ((0, "<html>", ""), "gh api gave no JSON"),
        ((0, "{}", ""), "gh api gave no list of pull requests"),
        (subprocess.TimeoutExpired([GH], 30), "gh api took over 30s"),
        (PermissionError("denied"), "gh could not run: denied"),
    ],
    ids=[
        "logged-out",
        "no-permission",
        "api-error",
        "silent",
        "not-json",
        "not-a-list",
        "timeout",
        "not-runnable",
    ],
)
def test_a_failed_lookup_says_why(
    tmp_path: Path, gh: FakeGh, reply: tuple[int, str, str] | BaseException, why: str
) -> None:
    gh.reply = reply

    with pytest.raises(PullRequestLookupError, match=f"^{re.escape(why)}$"):
        _lookup(tmp_path).pull_request_of(SHA)


def test_with_no_gh_the_lookup_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeGh(monkeypatch, on_path=False)

    with pytest.raises(PullRequestLookupError, match="gh is not on the path"):
        _lookup(tmp_path).pull_request_of(SHA)


@pytest.mark.usefixtures("gh")
def test_in_github_actions_the_run_names_the_repo_and_host(tmp_path: Path) -> None:
    lookup = github_pull_requests(
        context(chdir=tmp_path),
        repo="octo/widgets",
        ref="refs/heads/main",
        server_url="https://github.com",
    )

    assert (lookup.repo, lookup.host, lookup.branch) == ("octo/widgets", "github.com", "main")
    assert lookup.finds_direct_pushes


@pytest.mark.parametrize(
    ("origin", "host"),
    [("git@github.com:octo/widgets.git\n", "github.com"), ("", "")],
    ids=["ssh-origin", "no-origin"],
)
def test_elsewhere_the_origin_remote_names_the_host(
    tmp_path: Path, gh: FakeGh, origin: str, host: str
) -> None:
    gh.origin = origin

    lookup = github_pull_requests(
        context(chdir=tmp_path), repo="octo/widgets", ref="refs/heads/main", server_url=""
    )

    assert lookup.host == host


@pytest.mark.usefixtures("gh")
def test_a_tag_deploy_looks_for_pull_requests_into_the_default_branch(tmp_path: Path) -> None:
    lookup = github_pull_requests(
        context(chdir=tmp_path),
        repo="octo/widgets",
        ref="refs/tags/v1.0.0",
        server_url="https://github.com",
        default_branch="trunk",
    )

    assert (lookup.branch, lookup.finds_direct_pushes) == ("trunk", False)


@pytest.mark.parametrize(
    ("repo", "origin", "ref", "why"),
    [
        ("", "git@github.com:o/r.git", "refs/heads/main", "the deploy event names no repo"),
        ("tmp/origin", "/tmp/origin.git", "refs/heads/main", "the origin remote names no host"),
        (
            "o/r",
            "git@github.com:o/r.git",
            "refs/tags/v1.0.0",
            "refs/tags/v1.0.0 names no branch and the default branch is unknown",
        ),
    ],
    ids=["no-repo", "no-host", "no-branch"],
)
def test_a_lookup_with_no_repo_host_or_branch_is_unavailable(
    tmp_path: Path, gh: FakeGh, repo: str, origin: str, ref: str, why: str
) -> None:
    gh.origin = origin
    lookup = github_pull_requests(context(chdir=tmp_path), repo=repo, ref=ref, server_url="")

    with pytest.raises(PullRequestLookupError, match=why):
        lookup.pull_request_of(SHA)
    assert gh.calls == []
