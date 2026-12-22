import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bake import context
from bakelib.spaces.base.ci_context import PullRequestLookup
from bakelib.spaces.deploy_events.changes import ShippedChanges, shipped_changes
from bakelib.spaces.deploy_events.event import Change, DeployEvent
from bakelib.spaces.deploy_events.regressed_in import check_body
from bakelib.spaces.github_actions.ci_context import GitHubActionsContext
from bakelib.spaces.github_actions.pull_requests import GitHubPullRequests

BRANCH = "bake-data"
CO_AUTHORS = "\n\n---------\n\nCo-authored-by: A <a@example.com>\nCo-authored-by: B <b@example.com>"
# GitHub's tail on a PR_BODY squash, as on wislertt/example-zerv-flow d5aa4e5c
PR_BODY_CO_AUTHOR = "\n\nCo-authored-by: Claude Opus 5.5 <noreply@anthropic.com>"


def _git(cwd: Path, *args: str, day: int = 1, month: int = 12) -> str:
    stamp = f"2026-{month:02d}-{day:02d}T00:00:00+0000"
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_AUTHOR_DATE": stamp,
        "GIT_COMMITTER_DATE": stamp,
    }
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def _at(day: int, month: int = 12) -> datetime:
    return datetime(2026, month, day, tzinfo=UTC)


def _commit(repo: Path, message: str, day: int, month: int = 12) -> str:
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", message, day=day, month=month)
    return _git(repo, "rev-parse", "HEAD")


def _squash(repo: Path, branch: str, onto: str, message: str, day: int) -> str:
    _git(repo, "checkout", "--quiet", onto)
    _git(repo, "merge", "--quiet", "--squash", branch, day=day)
    return _commit(repo, message, day)


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(origin))
    return origin


def _dev(tmp_path: Path, origin: Path) -> Path:
    dev = tmp_path / "dev"
    _git(tmp_path, "init", "--quiet", "-b", "main", str(dev))
    _git(dev, "remote", "add", "origin", str(origin))
    _commit(dev, "chore: init", day=1, month=11)
    _git(dev, "tag", "-a", "v1.0.0", "-m", "v1.0.0", day=1, month=11)
    return dev


def _clone(tmp_path: Path, origin: Path, name: str = "deploy", *options: str) -> Path:
    _git(tmp_path, "clone", "--quiet", *options, origin.as_uri(), name)
    return tmp_path / name


def _shipped(
    repo: Path, monkeypatch: pytest.MonkeyPatch, pull_requests: PullRequestLookup | None = None
) -> ShippedChanges:
    monkeypatch.chdir(repo)
    head = _git(repo, "rev-parse", "HEAD")
    return shipped_changes(
        context(chdir=repo),
        head=head,
        unit="default",
        env="pypi",
        branch=BRANCH,
        pull_request_ref=GitHubActionsContext.pull_request_ref,
        pull_requests=pull_requests,
    )


FAKE_GH = """\
import json, os, sys

sha = sys.argv[-1].split("/")[-2]
with open(os.environ["FAKE_GH_PULLS"]) as replies:
    print(json.dumps(json.load(replies).get(sha, [])))
"""


def _fake_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pulls: dict[str, int]) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "fake_gh.py"
    script.write_text(FAKE_GH)
    gh = bin_dir / "gh"
    gh.write_text(f"#!{sys.executable}\n{FAKE_GH}")
    gh.chmod(0o755)
    (bin_dir / "gh.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n')
    replies = {
        sha: [
            {"number": number, "merged_at": "x", "merge_commit_sha": sha, "base": {"ref": "main"}}
        ]
        for sha, number in pulls.items()
    }
    (tmp_path / "pulls.json").write_text(json.dumps(replies))
    monkeypatch.setenv("FAKE_GH_PULLS", str(tmp_path / "pulls.json"))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


@pytest.fixture
def history(tmp_path: Path, origin: Path) -> dict[str, str]:
    dev = _dev(tmp_path, origin)

    _git(dev, "checkout", "--quiet", "-b", "topic")
    _commit(dev, "fix: first try", day=1)
    _commit(dev, "fix: second try", day=2)
    _git(dev, "push", "--quiet", "origin", "topic:refs/pull/7/head")
    squash = _squash(
        dev, "topic", "main", f"fix: parser (#7)\n\nBody.\n\nRegressed-in: v1.0.0{CO_AUTHORS}", 3
    )

    _git(dev, "checkout", "--quiet", "-b", "feature")
    _commit(dev, "feat: feature", day=4)
    _git(dev, "checkout", "--quiet", "main")
    _git(dev, "merge", "--quiet", "--no-ff", "-m", "Merge pull request #12 from octo/feature",
         "feature", day=5)  # fmt: skip
    merge = _git(dev, "rev-parse", "HEAD")

    _git(dev, "checkout", "--quiet", "-b", "integration")
    _git(dev, "checkout", "--quiet", "-b", "sub")
    _commit(dev, "feat: start", day=5)
    _git(dev, "push", "--quiet", "origin", "sub:refs/pull/21/head")
    _squash(dev, "sub", "integration", "feat: part one (#21)", 6)
    _commit(dev, "feat: part two", day=7)
    _git(dev, "push", "--quiet", "origin", "integration:refs/pull/20/head")
    integration = _squash(dev, "integration", "main", "feat: big thing (#20)", 8)

    direct = _commit(dev, "docs: typo", day=9)
    _git(dev, "push", "--quiet", "--follow-tags", "origin", "main")
    return {
        "tag": _git(dev, "rev-parse", "v1.0.0^{commit}"),
        "squash": squash,
        "merge": merge,
        "integration": integration,
        "direct": direct,
    }


def _storage_branch(tmp_path: Path, origin: Path, events: dict[str, str]) -> None:
    data = tmp_path / "data"
    _git(tmp_path, "init", "--quiet", "-b", BRANCH, str(data))
    for path, text in events.items():
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    _git(data, "add", ".")
    _git(data, "commit", "--quiet", "-m", "events")
    _git(data, "push", "--quiet", str(origin), BRANCH)


def _event(sha: str, day: int, **fields: object) -> str:
    return DeployEvent.model_validate(
        {
            "repo": "octo/widgets",
            "unit": "default",
            "env": "pypi",
            "version": "1.1.0",
            "sha": sha,
            "ref": "refs/heads/main",
            "event_name": "push",
            "kind": "deployed",
            "time": _at(day),
            "run_id": "1",
            "run_attempt": "1",
            "run_url": "",
            "production": True,
            **fields,
        }
    ).to_json()


def test_with_no_storage_branch_every_change_since_the_tag_is_read(
    tmp_path: Path, origin: Path, history: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    shipped = _shipped(_clone(tmp_path, origin), monkeypatch)

    assert shipped == ShippedChanges(
        range_start=history["tag"],
        fixes=("v1.0.0",),
        changes=(
            Change(pr=7, first_commit_time=_at(1), source="pull-request"),
            Change(pr=12, first_commit_time=_at(4), source="merge"),
            Change(pr=20, first_commit_time=_at(5), source="pull-request"),
            Change(pr=None, first_commit_time=_at(9), source="unlinked"),
        ),
    )


@pytest.mark.parametrize("options", [(), ("--filter=blob:none",)], ids=["full", "blobless"])
def test_the_range_starts_at_the_newest_production_deploy_under_head(
    tmp_path: Path,
    origin: Path,
    history: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    options: tuple[str, ...],
) -> None:
    rewritten = "e" * 40
    _storage_branch(
        tmp_path,
        origin,
        {
            "deploys/default/pypi/20261203T000000Z-1.0.1-deployed-1.json": _event(
                history["squash"], 3
            ),
            "deploys/default/pypi/20261205T000000Z-1.1.0-deployed-2.json": _event(
                history["merge"], 5
            ),
            "deploys/default/pypi/20261208T000000Z-1.2.0rc1-deployed-3.json": _event(
                history["integration"], 8, version="1.2.0rc1", production=False
            ),
            "deploys/default/pypi/20261209T000000Z-1.1.1-deployed-4.json": _event(rewritten, 9),
            "deploys/npm/20261209T000000Z-1.1.1-deployed-5.json": _event(
                history["integration"], 9, env="npm"
            ),
        },
    )

    _git(origin, "config", "uploadpack.allowFilter", "true")
    shipped = _shipped(_clone(tmp_path, origin, "deploy", *options), monkeypatch)

    assert shipped.range_start == history["merge"]
    assert [change.pr for change in shipped.changes] == [20, None]
    assert shipped.fixes == ()


def test_the_range_starts_at_a_deploy_whose_file_name_git_quotes(
    tmp_path: Path, origin: Path, history: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "deploys/default/pypi/20261205T000000Z-1.1.0-\u00e9-deployed-2.json"
    _storage_branch(tmp_path, origin, {name: _event(history["merge"], 5)})

    shipped = _shipped(_clone(tmp_path, origin), monkeypatch)

    assert shipped.range_start == history["merge"]


def test_the_range_start_is_read_from_a_folder_below_the_git_root(
    tmp_path: Path, origin: Path, history: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _storage_branch(
        tmp_path,
        origin,
        {
            "deploys/default/pypi/20261205T000000Z-1.1.0-deployed-2.json": _event(
                history["merge"], 5
            ),
        },
    )
    below = _clone(tmp_path, origin) / "below"
    below.mkdir()

    shipped = _shipped(below, monkeypatch)

    assert shipped.range_start == history["merge"]


def test_a_shallow_clone_gives_no_lead_time(
    tmp_path: Path, origin: Path, history: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = history
    shallow = _clone(tmp_path, origin, "shallow", "--depth", "1")

    with pytest.raises(ValueError, match="shallow"):
        _shipped(shallow, monkeypatch)


def test_with_no_tag_the_range_is_head_alone(
    tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = tmp_path / "dev"
    _git(tmp_path, "init", "--quiet", "-b", "main", str(dev))
    _commit(dev, "chore: init", day=1)
    head = _commit(dev, "feat: first", day=2)
    _git(dev, "push", "--quiet", str(origin), "main")

    shipped = _shipped(_clone(tmp_path, origin), monkeypatch)

    assert shipped.range_start == head
    assert shipped.changes == (Change(pr=None, first_commit_time=_at(2), source="unlinked"),)


@pytest.mark.parametrize(
    ("body", "fixes"),
    [
        (f"Body.\n\nRegressed-in: v1.0.0{CO_AUTHORS}", ("v1.0.0",)),
        ("Body.\n\nRegressed-in: v1.0.0", ("v1.0.0",)),
        ("Body.\n\n---\n\nRegressed-in: v1.0.0", ("v1.0.0",)),
        ("Body.\n\nRegressed-in: v1.0.0\n\n---------\n\nThanks to A.", ()),
        ("See Regressed-in: v1.0.0 in the notes.", ()),
        (
            "Merging releases v0.1.26.\n\n"
            f"Regressed-in: default@v1.0.0\nRegressed-in: env@v1.0.0{PR_BODY_CO_AUTHOR}",
            ("default@v1.0.0", "env@v1.0.0"),
        ),
        (
            f"Body.\n\nRegressed-in: v1.0.0{PR_BODY_CO_AUTHOR}\n\nSigned-off-by: A <a@example.com>",
            ("v1.0.0",),
        ),
    ],
    ids=[
        "co-author-block",
        "no-block",
        "markdown-rule",
        "rule-then-text",
        "not-a-trailer",
        "co-author-paragraph",
        "sign-off-paragraph",
    ],
)
def test_a_squash_message_is_read_for_fixes(
    tmp_path: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
    body: str,
    fixes: tuple[str, ...],
) -> None:
    dev = _dev(tmp_path, origin)
    _commit(dev, f"fix: parser\n\n{body}", day=2)
    _git(dev, "push", "--quiet", "--follow-tags", "origin", "main")

    assert _shipped(_clone(tmp_path, origin), monkeypatch).fixes == fixes


def test_a_pull_request_origin_lacks_leaves_only_its_change_without_a_time(
    tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = _dev(tmp_path, origin)
    squash = _commit(dev, "fix: parser (#99)\n\nRegressed-in: v1.0.0", day=2)
    _commit(dev, "docs: typo", day=3)
    _git(dev, "push", "--quiet", "--follow-tags", "origin", "main")

    shipped = _shipped(_clone(tmp_path, origin), monkeypatch)

    assert (shipped.fixes, shipped.changes) == (
        ("v1.0.0",),
        (
            Change(pr=99, first_commit_time=None, source="pull-request"),
            Change(pr=None, first_commit_time=_at(3), source="unlinked"),
        ),
    )
    assert shipped.warnings == (
        f"pull request #99 of {squash[:7]} could not be fetched, so its change has no time",
    )


@pytest.mark.parametrize("tail", ["", PR_BODY_CO_AUTHOR, CO_AUTHORS])
def test_a_body_the_check_passes_yields_its_fixes_once_github_appends_its_trailers(
    tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch, tail: str
) -> None:
    body = "Body.\n\nRegressed-in: default@v1.0.0\nRegressed-in: env@v1.0.0\n"
    dev = _dev(tmp_path, origin)
    _git(dev, "push", "--quiet", "--follow-tags", "origin", "main")
    monkeypatch.chdir(dev)
    checked = check_body(context(chdir=dev), body, units={"default", "env"})
    _commit(dev, f"fix: parser (#7)\n\n{body}{tail}", day=2)
    _git(dev, "push", "--quiet", "--follow-tags", "origin", "main")

    assert checked.problems == []
    assert _shipped(_clone(tmp_path, origin), monkeypatch).fixes == tuple(checked.tags)


def test_gh_links_a_squash_a_rebase_and_a_direct_push_to_their_pull_requests(
    tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dev = _dev(tmp_path, origin)
    _git(dev, "checkout", "--quiet", "-b", "topic")
    _commit(dev, "fix: first try", day=1)
    _commit(dev, "fix: second try", day=2)
    _git(dev, "push", "--quiet", "origin", "topic:refs/pull/31/head")
    squash = _squash(dev, "topic", "main", "fix: parser", 3)
    _git(dev, "checkout", "--quiet", "-b", "rebased")
    picked = [_commit(dev, "feat: one", day=4), _commit(dev, "feat: two", day=5)]
    _git(dev, "push", "--quiet", "origin", "rebased:refs/pull/32/head")
    _git(dev, "checkout", "--quiet", "main")
    _git(dev, "merge", "--quiet", "--ff-only", "rebased")
    _commit(dev, "docs: typo", day=6)
    _git(dev, "push", "--quiet", "--follow-tags", "origin", "main")
    _fake_gh(tmp_path, monkeypatch, {squash: 31, picked[0]: 32, picked[1]: 32})
    lookup = GitHubPullRequests(context(), "octo/widgets", "github.com", "main")

    shipped = _shipped(_clone(tmp_path, origin), monkeypatch, lookup)

    assert shipped.changes == (
        Change(pr=31, first_commit_time=_at(1), source="pull-request"),
        Change(pr=32, first_commit_time=_at(4), source="pull-request"),
        Change(pr=None, first_commit_time=_at(6), source="author-date"),
    )
    assert shipped.warnings == ()
