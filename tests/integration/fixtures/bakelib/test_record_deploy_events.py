import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib.spaces.deploy_events import RootDeployEventsSpace
from bakelib.spaces.deploy_events.event import DeployEvent, EventKind

BRANCH = "bake-data"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture(autouse=True)
def isolate_git_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # a CI host sets CI, which makes a Space with no CI context refuse to record
    monkeypatch.setattr(bake_settings, "ci", False)


def _event(env: str, kind: EventKind, unit: str = "default") -> DeployEvent:
    return DeployEvent(
        repo="octo/widgets",
        unit=unit,
        env=env,
        version="1.2.3",
        sha="a" * 40,
        ref="refs/heads/main",
        event_name="push",
        kind=kind,
        time=datetime(2026, 12, 19, 10, 30, tzinfo=UTC),
        run_id="123456",
        run_attempt="1",
        run_url="https://github.com/octo/widgets/actions/runs/123456",
        production=env == "pypi",
    )


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    return remote


@pytest.fixture
def checkout(tmp_path: Path, remote: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "--quiet", str(remote), str(checkout))
    git(checkout, "commit", "--quiet", "--allow-empty", "-m", "main")
    git(checkout, "push", "--quiet", "origin", "HEAD:main")
    monkeypatch.chdir(checkout)
    return checkout


def files_on_branch(remote: Path) -> list[str]:
    return git(remote, "ls-tree", "-r", "--name-only", BRANCH).splitlines()


def _events(checkout: Path, *events: tuple[str, EventKind]) -> None:
    folder = checkout / "deploy-events"
    folder.mkdir(exist_ok=True)
    for env, kind in events:
        (folder / f"{env}-{kind}.json").write_text(_event(env, kind).to_json(), encoding="utf-8")


def _record(checkout: Path, run_id: str | None = None) -> None:
    with context(chdir=checkout):
        RootDeployEventsSpace().record_deploy_events(run_id=run_id)


def test_records_every_event_in_one_commit_and_a_rerun_commits_nothing(
    remote: Path, checkout: Path, capsys: pytest.CaptureFixture
) -> None:
    _events(checkout, ("pypi", "deployed"), ("test-pypi", "check-passed"))

    _record(checkout)
    first = git(remote, "rev-parse", BRANCH)
    _record(checkout)

    assert files_on_branch(remote) == [
        "deploys/default/pypi/20261219T103000Z-1.2.3-deployed-123456.json",
        "deploys/default/test-pypi/20261219T103000Z-1.2.3-check-passed-123456.json",
    ]
    assert git(remote, "rev-list", BRANCH).splitlines() == [first]
    stored = git(
        remote, "show", f"{BRANCH}:deploys/default/pypi/20261219T103000Z-1.2.3-deployed-123456.json"
    )
    assert DeployEvent.from_json(stored) == _event("pypi", "deployed")
    err = strip_ansi(capsys.readouterr().err)
    assert f"Recorded 2 deploy events on {BRANCH}." in err
    assert f"{BRANCH} already holds the 2 deploy events." in err


def test_two_units_of_one_run_are_recorded_in_one_commit(remote: Path, checkout: Path) -> None:
    folder = checkout / "deploy-events"
    folder.mkdir()
    for unit in ("api", "web"):
        event = _event("prod", "deployed", unit=unit)
        (folder / f"{unit}-prod-deployed.json").write_text(event.to_json(), encoding="utf-8")

    _record(checkout)

    assert files_on_branch(remote) == [
        "deploys/api/prod/20261219T103000Z-1.2.3-deployed-123456.json",
        "deploys/web/prod/20261219T103000Z-1.2.3-deployed-123456.json",
    ]
    assert len(git(remote, "rev-list", BRANCH).splitlines()) == 1


def test_no_event_touches_no_branch(remote: Path, checkout: Path) -> None:
    _record(checkout)

    assert git(remote, "branch", "--list", BRANCH) == ""


def test_one_bad_file_records_none(
    remote: Path, checkout: Path, capsys: pytest.CaptureFixture
) -> None:
    _events(checkout, ("pypi", "deployed"))
    (checkout / "deploy-events" / "bad.json").write_text("{}", encoding="utf-8")

    with pytest.raises(typer.Exit):
        _record(checkout)

    assert f"Refused {Path('deploy-events', 'bad.json')}" in strip_ansi(capsys.readouterr().err)
    assert git(remote, "branch", "--list", BRANCH) == ""


def test_events_of_another_run_record_none_and_the_named_run_records_as_bake(
    remote: Path, checkout: Path, capsys: pytest.CaptureFixture
) -> None:
    _events(checkout, ("pypi", "deployed"))

    with pytest.raises(typer.Exit):
        _record(checkout, run_id="999")
    assert git(remote, "branch", "--list", BRANCH) == ""
    assert "its run_id '123456' is not run 999" in strip_ansi(capsys.readouterr().err)

    _record(checkout, run_id="123456")

    assert (
        git(remote, "log", "-1", "--format=%an <%ae>|%cn", BRANCH) == "bake <bake@localhost>|bake"
    )


def test_a_re_run_that_changes_a_stored_event_records_none(
    remote: Path, checkout: Path, capsys: pytest.CaptureFixture
) -> None:
    _events(checkout, ("pypi", "deployed"))
    _record(checkout)
    first = git(remote, "rev-parse", BRANCH)
    changed = _event("pypi", "deployed").model_copy(update={"run_attempt": "2"})
    (checkout / "deploy-events" / "pypi-deployed.json").write_text(
        changed.to_json(), encoding="utf-8"
    )

    with pytest.raises(typer.Exit):
        _record(checkout)

    path = "deploys/default/pypi/20261219T103000Z-1.2.3-deployed-123456.json"
    assert f"Refused {path}: {BRANCH} already holds another event at it" in strip_ansi(
        capsys.readouterr().err
    )
    assert git(remote, "rev-parse", BRANCH) == first
