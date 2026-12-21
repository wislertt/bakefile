import json
import os
import stat
import subprocess
import uuid
from pathlib import Path

import pytest

from bake import Step, Steps, context
from bake.utils.settings import bake_settings
from bakelib import BaseDeployableSpace
from bakelib.spaces.deploy_events import UnitDeployEventsSpace
from tests.utils.stepped import invoke

BRANCH = "bake-data"
PENDING = Path(".git", "bake", "deploy-events")
GITHUB_ENV = {
    "GITHUB_REPOSITORY": "octo/widgets",
    "GITHUB_REF": "refs/heads/main",
    "GITHUB_EVENT_NAME": "push",
    "GITHUB_RUN_ID": "4242",
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_SERVER_URL": "https://github.com",
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


class Service(UnitDeployEventsSpace, BaseDeployableSpace):
    def _get_deploy_steps(self, **options: object) -> Steps[Step]:
        return super()._get_deploy_steps(**options).add({"apply": Step(lambda: None)})


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(bake_settings, "ci", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    for name in GITHUB_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    remote = tmp_path / "octo" / "widgets.git"
    remote.parent.mkdir()
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    return remote


@pytest.fixture
def checkout(tmp_path: Path, remote: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "--quiet", str(remote), str(checkout))
    (checkout / "app.txt").write_text("v1\n", encoding="utf-8")
    git(checkout, "add", "app.txt")
    git(checkout, "commit", "--quiet", "-m", "app")
    git(checkout, "push", "--quiet", "origin", "HEAD:main")
    monkeypatch.chdir(checkout)
    return checkout


def refuse_pushes(remote: Path) -> Path:
    hook = remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refused by test >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    return hook


def stored(remote: Path) -> list[dict[str, object]]:
    paths = git(remote, "ls-tree", "-r", "--name-only", BRANCH).splitlines()
    return [json.loads(git(remote, "show", f"{BRANCH}:{path}")) for path in paths]


def deploy(checkout: Path, command: str = "deploy") -> int:
    space = Service()
    if command == "check-deploy":
        space = CheckedService()
    return invoke(space, [command], context(chdir=checkout, dry_run=False)).exit_code


class CheckedService(Service):
    def _get_check_deploy_steps(self, **options: object) -> Steps[Step]:
        return super()._get_check_deploy_steps(**options).add({"up": Step(lambda: None)})


def test_a_local_deploy_pushes_its_event_and_keeps_nothing(remote: Path, checkout: Path) -> None:
    assert deploy(checkout) == 0

    (event,) = stored(remote)
    head = git(checkout, "rev-parse", "HEAD")
    assert (event["source"], event["kind"], event["sha"], event["dirty"]) == (
        "local",
        "deployed",
        head,
        False,
    )
    assert (event["repo"], event["ref"], event["from_pull_request"]) == (
        "octo/widgets",
        "refs/heads/main",
        False,
    )
    assert str(uuid.UUID(str(event["run_id"]))) == event["run_id"]
    assert git(remote, "log", "-1", "--format=%an", BRANCH) == "bake"
    assert not list((checkout / PENDING).glob("*"))
    assert git(checkout, "status", "--porcelain") == ""


def test_github_actions_and_plain_ci_push_with_their_source(
    remote: Path, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in GITHUB_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(bake_settings, "ci", True)
    monkeypatch.setattr(bake_settings, "github_actions", True)
    assert deploy(checkout) == 0
    monkeypatch.setattr(bake_settings, "github_actions", False)
    assert deploy(checkout, "check-deploy") == 0

    events = sorted(stored(remote), key=lambda event: str(event["kind"]))
    assert [(e["kind"], e["source"], e["repo"]) for e in events] == [
        ("check-passed", "ci", "octo/widgets"),
        ("deployed", "github-actions", "octo/widgets"),
    ]
    assert not (checkout / PENDING).exists()


# GitHub runs a push's workflows from the pushed commit, so a branch holding none starts none
def test_the_storage_branch_is_an_orphan_holding_only_events(remote: Path, checkout: Path) -> None:
    workflow = checkout / ".github" / "workflows" / "security.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("on: push\n", encoding="utf-8")
    git(checkout, "add", ".github")
    git(checkout, "commit", "--quiet", "-m", "workflows")
    git(checkout, "push", "--quiet", "origin", "HEAD:main")

    assert deploy(checkout) == 0
    first = git(remote, "rev-parse", BRANCH)
    assert deploy(checkout, "check-deploy") == 0

    assert git(remote, "rev-list", "--max-parents=0", BRANCH).splitlines() == [first]
    assert git(remote, "rev-list", "--count", BRANCH) == "2"
    for commit in git(remote, "rev-list", BRANCH).splitlines():
        paths = git(remote, "ls-tree", "-r", "--name-only", commit).splitlines()
        assert paths
        assert all(path.startswith("deploys/") for path in paths), paths


def test_a_refused_local_push_waits_for_the_next_run(remote: Path, checkout: Path) -> None:
    hook = refuse_pushes(remote)

    assert deploy(checkout) == 0

    (waiting,) = (checkout / PENDING).glob("*.json")
    assert git(checkout, "status", "--porcelain", "--ignored") == ""
    assert git(remote, "branch", "--list", BRANCH) == ""

    hook.unlink()
    worktree = checkout.parent / "other"
    git(checkout, "worktree", "add", "--quiet", "-b", "other", str(worktree))
    assert deploy(worktree, "check-deploy") == 0

    assert sorted(str(e["kind"]) for e in stored(remote)) == ["check-passed", "deployed"]
    assert not waiting.exists()


def test_a_local_event_whose_signature_fails_waits_for_the_next_run(
    tmp_path: Path, remote: Path, checkout: Path
) -> None:
    signer = tmp_path / "broken-gpg"
    signer.write_text("#!/bin/sh\necho 'gpg: signing failed: No pinentry' >&2\nexit 2\n")
    signer.chmod(0o755)
    git(checkout, "config", "commit.gpgsign", "true")
    git(checkout, "config", "gpg.program", str(signer))

    assert deploy(checkout) == 0

    (waiting,) = (checkout / PENDING).glob("*.json")
    assert git(remote, "branch", "--list", BRANCH) == ""

    git(checkout, "config", "commit.gpgsign", "false")
    assert deploy(checkout, "check-deploy") == 0

    assert sorted(str(e["kind"]) for e in stored(remote)) == ["check-passed", "deployed"]
    assert not waiting.exists()


def test_a_refused_ci_push_keeps_nothing_and_the_exit_code(
    remote: Path, checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "ci", True)
    refuse_pushes(remote)

    assert deploy(checkout) == 0

    assert not (checkout / PENDING).exists()
    assert git(remote, "branch", "--list", BRANCH) == ""


def test_a_dirty_tree_records_dirty_and_its_base_commit(remote: Path, checkout: Path) -> None:
    (checkout / "app.txt").write_text("v2\n", encoding="utf-8")

    assert deploy(checkout) == 0

    (event,) = stored(remote)
    assert (event["dirty"], event["sha"]) == (True, git(checkout, "rev-parse", "HEAD"))
    assert (event["range_start"], event["fixes"], event["changes"]) == (None, [], [])


def test_a_bake_dry_run_records_nothing(remote: Path, checkout: Path) -> None:
    result = invoke(Service(), ["deploy"], context(chdir=checkout, dry_run=True))

    assert result.exit_code == 0, result.output
    assert git(remote, "branch", "--list", BRANCH) == ""
    assert not (checkout / PENDING).exists()
    assert sorted(os.listdir(checkout)) == [
        ".git",
        "app.txt",
    ]
