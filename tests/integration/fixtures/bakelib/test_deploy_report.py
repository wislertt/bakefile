import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bake import context
from bakelib.spaces.deploy_events import RootDeployEventsSpace
from bakelib.spaces.deploy_events.event import DeployEvent
from bakelib.spaces.deploy_events.record import STAMP_FORMAT
from bakelib.spaces.deploy_events.report import month_period

BRANCH = "bake-data"


def _git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(origin))
    return origin


@pytest.fixture
def repo(tmp_path: Path, origin: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "--quiet", "-b", "main", str(repo))
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", "chore: init")
    _git(repo, "push", "--quiet", "origin", "main")
    monkeypatch.chdir(repo)
    return repo


def _event(version: str, time: datetime, **fields: object) -> str:
    return DeployEvent.model_validate(
        {
            "repo": "octo/widgets",
            "env": "pypi",
            "version": version,
            "sha": "",
            "ref": "refs/heads/main",
            "event_name": "push",
            "kind": "deployed",
            "time": time,
            "run_id": "1",
            "run_attempt": "1",
            "run_url": "",
            "production": True,
        }
        | fields
    ).to_json()


def _storage_branch(tmp_path: Path, origin: Path, files: dict[str, str]) -> None:
    data = tmp_path / "data"
    _git(tmp_path, "init", "--quiet", "-b", BRANCH, str(data))
    for path, text in files.items():
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    _git(data, "add", ".")
    _git(data, "commit", "--quiet", "-m", "events")
    _git(data, "push", "--quiet", str(origin), BRANCH)


class PyPiEvents(RootDeployEventsSpace):
    def _get_production_envs(self) -> set[str]:
        return {"pypi"}


def _report(repo: Path, *, dry_run: bool = False) -> None:
    with context(chdir=repo, dry_run=dry_run):
        PyPiEvents().deploy_report()


def _stored(origin: Path) -> list[str]:
    return _git(origin, "ls-tree", "-r", "--name-only", BRANCH).splitlines()


def _stamped(time: datetime, version: str) -> str:
    return f"deploys/pypi/{time.strftime(STAMP_FORMAT)}-{version}-deployed-1.json"


@pytest.fixture
def events(tmp_path: Path, origin: Path) -> dict[str, str]:
    now = datetime.now(UTC).replace(microsecond=0)
    last_month = month_period(None, now).start + timedelta(days=2)
    old = now - timedelta(days=200)
    files = {
        _stamped(old, "0.9.0"): _event("0.9.0", old),
        _stamped(old, "0.9.1"): "{",
        "deploys/pypi/new.json": _event("1.0.0", last_month),
        "deploys/pypi/fix.json": _event("1.0.1", last_month + timedelta(days=1), fixes=["v1.0.0"]),
        "deploys/pypi/broken.json": "{",
        "notes/keep.txt": "other data on the branch",
    }
    _storage_branch(tmp_path, origin, files)
    return files


def test_reports_last_month_then_deletes_old_events_in_one_commit(
    repo: Path, origin: Path, events: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    _ = events
    before = _git(origin, "rev-parse", BRANCH)

    _report(repo)

    out = capsys.readouterr().out
    assert "| Deployment frequency | 2 deploys |" in out
    assert "| Change fail rate | 50% (1 of 2) |" in out
    assert "| Rework rate | 50% (1 of 2) |" in out
    assert sorted(_stored(origin)) == [
        "deploys/pypi/broken.json",
        "deploys/pypi/fix.json",
        "deploys/pypi/new.json",
        "notes/keep.txt",
    ]
    assert _git(origin, "rev-parse", f"{BRANCH}^") == before


def test_a_dry_run_reports_and_deletes_nothing(
    repo: Path, origin: Path, events: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    before = _git(origin, "rev-parse", BRANCH)

    _report(repo, dry_run=True)

    assert "| Deployment frequency | 2 deploys |" in capsys.readouterr().out
    assert _git(origin, "rev-parse", BRANCH) == before
    assert len(_stored(origin)) == len(events)


def test_an_absent_branch_reports_no_deploys_and_pushes_nothing(
    repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _report(repo)

    assert "No deploys in this month." in capsys.readouterr().out
    assert _git(origin, "branch", "--list", BRANCH) == ""


def test_reads_an_event_whose_name_git_quotes(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last_month = month_period(None, datetime.now(UTC)).start + timedelta(days=2)
    _storage_branch(tmp_path, origin, {"deploys/pypi/odd \u00e9.json": _event("1.0.0", last_month)})

    _report(repo)

    assert "| Deployment frequency | 1 deploy |" in capsys.readouterr().out


def test_a_rollback_compares_versions_rendered_by_zerv(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last_month = month_period(None, datetime.now(UTC)).start + timedelta(days=2)
    deploys = ["v1.1.0", "1.1.0", "1.1.0a1", "1.1.0+build.2", "release-1"]
    files = {
        f"deploys/pypi/{day}.json": _event(
            version, last_month + timedelta(days=day), run_id=str(day)
        )
        for day, version in enumerate(deploys)
    }
    _storage_branch(tmp_path, origin, files)

    _report(repo)

    out = capsys.readouterr().out
    assert "| Rework rate | 20% (1 of 5) |" in out
    assert "- Left out of the rollback rule: release-1, which zerv cannot render as SemVer." in out


def test_reports_legacy_and_unit_layouts_per_unit_and_env(
    tmp_path: Path, repo: Path, origin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last_month = month_period(None, datetime.now(UTC)).start + timedelta(days=2)
    legacy = DeployEvent.model_validate_json(_event("1.2.3rc1", last_month, production=False))
    legacy_json = legacy.model_dump_json(by_alias=True, exclude={"unit"})
    files = {
        "deploys/pypi/legacy.json": legacy_json,
        "deploys/default/pypi/same-run.json": _event(
            "1.2.3-rc.1", last_month + timedelta(hours=1), production=False
        ),
        "deploys/default/pypi/release.json": _event("1.2.3", last_month + timedelta(days=1)),
        "deploys/api/pypi/release.json": _event(
            "1.2.3", last_month + timedelta(days=1), unit="api"
        ),
        "deploys/api/pypi/fix.json": _event(
            "1.2.4", last_month + timedelta(days=2), unit="api", run_id="2", fixes=["api@v1.2.3"]
        ),
    }
    _storage_branch(tmp_path, origin, files)

    _report(repo)

    out = capsys.readouterr().out
    total = out.split("### Repo total (production)")[1].split("###")[0]
    assert "| Deployment frequency | 3 deploys |" in total
    assert "| Change fail rate | 33% (1 of 3) |" in total
    assert out.index("### api / pypi (production)") < out.index("### default / pypi (production)")
    assert "| default | pypi | 2 | 0 |" in out
