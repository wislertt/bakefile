import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import Field

from bake import Step, Steps, context
from bake.utils.settings import bake_settings
from bakelib import RootDeployEventsSpace
from bakelib.spaces.deploy_events.event import DeployEvent
from bakelib.spaces.deploy_events.record import push_events
from bakelib.spaces.deploy_events.root_checks import RootCheckStep
from tests.utils.stepped import invoke, plain_text

BRANCH = "bake-data"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _fail() -> None:
    raise RuntimeError("smoke failed")


class Root(RootDeployEventsSpace):
    root_checks: dict[str, Step] = Field(default_factory=dict)

    def _get_deploy_units(self) -> set[str]:
        return {"a", "b", "c"}

    def _get_root_check_deploy_steps(self) -> Steps[Step]:
        return super()._get_root_check_deploy_steps().add(dict(self.root_checks))


def _deployed(unit: str, env: str, version: str, day: int) -> DeployEvent:
    return DeployEvent(
        repo="octo/widgets",
        unit=unit,
        env=env,
        version=version,
        sha="f" * 40,
        ref="refs/heads/main",
        event_name="push",
        kind="deployed",
        time=datetime(2026, 12, day, tzinfo=UTC),
        run_id=str(day),
        run_attempt="1",
        run_url="",
        production=env == "prod",
    )


@pytest.fixture
def remote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(bake_settings, "ci", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setenv("ENV", "prod")
    remote = tmp_path / "octo" / "widgets.git"
    remote.parent.mkdir()
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "--quiet", str(remote), str(checkout))
    (checkout / "app.txt").write_text("v1\n", encoding="utf-8")
    git(checkout, "add", "app.txt")
    git(checkout, "commit", "--quiet", "-m", "app")
    git(checkout, "push", "--quiet", "origin", "HEAD:main")
    monkeypatch.chdir(checkout)
    seeded = [
        _deployed("a", "prod", "1.0.0", 1),
        _deployed("a", "prod", "1.1.0", 2),
        _deployed("b", "prod", "2.0.0", 1),
        _deployed("b", "staging", "3.0.0", 3),
    ]
    assert push_events(context(chdir=checkout, dry_run=False), BRANCH, seeded) == []
    return remote


def _checks(remote: Path) -> dict[str, tuple[object, ...]]:
    paths = git(remote, "ls-tree", "-r", "--name-only", BRANCH).splitlines()
    events = [
        json.loads(git(remote, "show", f"{BRANCH}:{path}"))
        for path in paths
        if path.endswith(".json")
    ]
    return {
        e["unit"]: (e["kind"], e["env"], e["version"], e["checks"], e["failed_checks"])
        for e in events
        if e["kind"] != "deployed"
    }


def _commits(remote: Path) -> int:
    return int(git(remote, "rev-list", "--count", BRANCH))


def test_a_failing_root_check_fails_every_deployed_unit_in_one_commit(remote: Path) -> None:
    space = Root()
    space.root_checks = {"smoke": RootCheckStep(_fail)}

    result = invoke(space, ["check-deploy"], context(dry_run=False))

    assert result.exit_code == 1
    assert _checks(remote) == {
        "a": ("check-failed", "prod", "1.1.0", ["smoke"], ["smoke"]),
        "b": ("check-failed", "prod", "2.0.0", ["smoke"], ["smoke"]),
    }
    assert _commits(remote) == 2


def test_a_root_check_of_a_named_set_records_only_its_units(remote: Path) -> None:
    space = Root()
    space.root_checks = {
        "api": RootCheckStep(lambda: None, units={"a"}),
        "smoke": RootCheckStep(_fail),
    }

    result = invoke(space, ["check-deploy", "-n", "--include", "api"], context(dry_run=False))

    assert result.exit_code == 0, result.output
    assert _checks(remote) == {"a": ("check-passed", "prod", "1.1.0", ["api"], [])}


def test_a_folder_named_like_a_deploy_event_is_skipped(remote: Path, tmp_path: Path) -> None:
    writer = tmp_path / "writer"
    git(tmp_path, "clone", "--quiet", "--branch", BRANCH, str(remote), str(writer))
    folder = writer / "deploys" / "a" / "prod" / "30000101T000000Z-9.9.9-deployed-1.json"
    folder.mkdir()
    (folder / "x").write_text("x\n", encoding="utf-8")
    git(writer, "add", "-A")
    git(writer, "commit", "--quiet", "-m", "a folder named like an event")
    git(writer, "push", "--quiet", "origin", BRANCH)
    space = Root()
    space.root_checks = {"smoke": RootCheckStep(lambda: None, units={"a"})}

    result = invoke(space, ["check-deploy"], context(dry_run=False))

    assert result.exit_code == 0, result.output
    assert _checks(remote) == {"a": ("check-passed", "prod", "1.1.0", ["smoke"], [])}


def test_a_root_check_from_a_folder_below_the_git_root_finds_the_deploys(
    remote: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    below = Path.cwd() / "below"
    below.mkdir()
    monkeypatch.chdir(below)
    space = Root()
    space.root_checks = {"smoke": RootCheckStep(lambda: None)}

    result = invoke(space, ["check-deploy"], context(dry_run=False))

    assert result.exit_code == 0, result.output
    assert _checks(remote) == {
        "a": ("check-passed", "prod", "1.1.0", ["smoke"], []),
        "b": ("check-passed", "prod", "2.0.0", ["smoke"], []),
    }


def test_a_root_check_on_a_detached_head_warns_of_the_empty_ref(remote: Path) -> None:
    git(Path.cwd(), "checkout", "--quiet", "--detach")
    space = Root()
    space.root_checks = {"smoke": RootCheckStep(lambda: None, units={"a"})}

    ctx = context(dry_run=False)

    result = invoke(space, ["check-deploy"], ctx)

    assert result.exit_code == 0, result.output
    assert _checks(remote) == {"a": ("check-passed", "prod", "1.1.0", ["smoke"], [])}
    summary = "\n".join(plain_text(entry) for entry in ctx.summary.entries)
    assert "The a check-passed event has an empty ref: HEAD is on no branch" in summary
