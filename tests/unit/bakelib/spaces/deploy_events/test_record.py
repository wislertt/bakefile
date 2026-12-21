from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib.spaces.base.ci_context import CiContext, CiRun
from bakelib.spaces.deploy_events import RootDeployEventsSpace, record
from bakelib.spaces.deploy_events.capture import NO_CI_CONTEXT_HINT
from bakelib.spaces.deploy_events.event import MAX_EVENT_BYTES, DeployEvent
from bakelib.spaces.github_actions.ci_context import (
    TRIGGER_BRANCH_ENV,
    TRIGGER_EVENT_ENV,
    GitHubActionsContext,
)
from bakelib.utils.data_branch import DEFAULT_IDENTITY, DataBranchWrite, ExistingPathsError

SHA = "a" * 40
PYPI_PATH = "deploys/default/pypi/20261219T103000Z-1.2.3-deployed-123456.json"
TEST_PYPI_PATH = "deploys/default/test-pypi/20261219T103000Z-1.2.3-check-passed-123456.json"


def _event(**changes: Any) -> DeployEvent:
    fields: dict[str, Any] = {
        "repo": "octo/widgets",
        "env": "pypi",
        "version": "1.2.3",
        "sha": SHA,
        "ref": "refs/heads/main",
        "event_name": "push",
        "kind": "deployed",
        "time": datetime(2026, 12, 19, 10, 30, tzinfo=UTC),
        "run_id": "123456",
        "run_attempt": "1",
        "run_url": "https://github.com/octo/widgets/actions/runs/123456",
        "production": True,
    }
    return DeployEvent(**{**fields, **changes})


class RecordingJob(CiContext):
    def run(self) -> CiRun:
        return CiRun(repo="octo/widgets", server_url="https://github.com")

    def is_pull_request(self, event_name: str) -> bool:
        return event_name == "pull_request"

    def trigger_problem(self, event_name: str, ref: str) -> str | None:
        if (event_name, ref) == ("push", "refs/heads/main"):
            return None
        return f"{event_name} {ref} is not the recorded run's"


@pytest.fixture
def in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RootDeployEventsSpace, "_get_ci_context", lambda _: RecordingJob())


class FakeHelper:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.commit: str | None = "c" * 40
        self.held: list[str] = []
        self.stored: set[str] = set()

    def __call__(self, ctx: Any, branch: str, **kwargs: Any) -> DataBranchWrite:
        _ = ctx
        files = {path: local.read_text(encoding="utf-8") for path, local in kwargs["add"].items()}
        added = tuple(path for path in files if path not in self.stored)
        self.calls.append(
            {
                "branch": branch,
                "message": kwargs["message"](added),
                "files": files,
                "identity": kwargs["identity"],
                "overwrite": kwargs["overwrite"],
            }
        )
        if self.held:
            raise ExistingPathsError(branch, self.held)
        return DataBranchWrite(self.commit, added if self.commit else ())


@pytest.fixture
def helper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeHelper:
    fake = FakeHelper()
    monkeypatch.setattr(record, "write_data_branch", fake)
    monkeypatch.chdir(tmp_path)
    return fake


def _write(tmp_path: Path, name: str, text: str) -> Path:
    folder = tmp_path / "deploy-events"
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def _record(tmp_path: Path, *, dry_run: bool = False, run_id: str | None = None) -> None:
    with context(chdir=tmp_path, dry_run=dry_run):
        RootDeployEventsSpace().record_deploy_events(run_id=run_id)


def _refused(tmp_path: Path, capsys: pytest.CaptureFixture, *, run_id: str | None = None) -> str:
    with pytest.raises(typer.Exit) as exit_info:
        _record(tmp_path, run_id=run_id)
    assert exit_info.value.exit_code == 1
    return strip_ansi(capsys.readouterr().err)


def test_no_folder_records_nothing_without_the_helper(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    _record(tmp_path)

    assert helper.calls == []
    assert "No deploy event in deploy-events/ to record." in strip_ansi(capsys.readouterr().err)


def test_empty_folder_records_nothing_without_the_helper(
    tmp_path: Path, helper: FakeHelper
) -> None:
    (tmp_path / "deploy-events").mkdir()

    _record(tmp_path)

    assert helper.calls == []


def test_every_valid_file_goes_to_its_storage_path_in_one_call(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    pypi = _event()
    test_pypi = _event(env="test-pypi", kind="check-passed", production=False)
    _write(tmp_path, "a.json", pypi.to_json())
    _write(tmp_path, "b.json", test_pypi.model_dump_json())

    _record(tmp_path)

    (call,) = helper.calls
    assert call["branch"] == "bake-data"
    assert call["message"] == "chore(deploy-events): record 2 deploy events"
    assert call["files"] == {
        PYPI_PATH: pypi.to_json(),
        TEST_PYPI_PATH: test_pypi.to_json(),
    }
    assert "Recorded 2 deploy events on bake-data." in strip_ansi(capsys.readouterr().err)


def test_a_re_run_s_events_are_kept_beside_the_first_attempt_s(
    tmp_path: Path, helper: FakeHelper
) -> None:
    first = _event()
    second = _event(time=datetime(2026, 12, 19, 11, 0, tzinfo=UTC), run_attempt="2")
    _write(tmp_path, "a.json", first.to_json())
    _write(tmp_path, "b.json", second.to_json())

    _record(tmp_path)

    (call,) = helper.calls
    assert call["files"] == {
        PYPI_PATH: first.to_json(),
        "deploys/default/pypi/20261219T110000Z-1.2.3-deployed-123456.json": second.to_json(),
    }


def test_two_units_deploying_one_env_version_and_kind_reach_two_paths(
    tmp_path: Path, helper: FakeHelper
) -> None:
    api, web = _event(unit="api"), _event(unit="web")
    _write(tmp_path, "a.json", api.to_json())
    _write(tmp_path, "b.json", web.to_json())

    _record(tmp_path)

    (call,) = helper.calls
    assert call["files"] == {
        "deploys/api/pypi/20261219T103000Z-1.2.3-deployed-123456.json": api.to_json(),
        "deploys/web/pypi/20261219T103000Z-1.2.3-deployed-123456.json": web.to_json(),
    }


def test_a_unit_of_a_folder_is_stored_under_its_folders(tmp_path: Path, helper: FakeHelper) -> None:
    event = _event(unit="services/api")
    _write(tmp_path, "a.json", event.to_json())

    _record(tmp_path)

    (call,) = helper.calls
    assert call["files"] == {
        "deploys/services/api/pypi/20261219T103000Z-1.2.3-deployed-123456.json": event.to_json()
    }


def test_events_of_the_named_run_are_recorded(tmp_path: Path, helper: FakeHelper) -> None:
    _write(tmp_path, "a.json", _event().to_json())

    _record(tmp_path, run_id="123456")

    (call,) = helper.calls
    assert list(call["files"]) == [PYPI_PATH]


@pytest.mark.parametrize("run_id", ["", "999"])
def test_an_event_of_another_run_is_refused_and_nothing_is_recorded(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture, run_id: str
) -> None:
    _write(tmp_path, "a.json", _event().to_json())
    other = _write(tmp_path, "b.json", _event(run_id=run_id, run_url="").to_json())

    err = _refused(tmp_path, capsys, run_id="123456")

    expected = f"Refused {other.relative_to(tmp_path)}: its run_id {run_id!r} is not run 123456"
    assert expected in err
    assert helper.calls == []


def test_the_github_actions_bot_commits_on_github_actions(
    tmp_path: Path, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(RootDeployEventsSpace, "_get_ci_context", lambda _: GitHubActionsContext())
    for name, value in {
        "GITHUB_REPOSITORY": "octo/widgets",
        "GITHUB_SERVER_URL": "https://github.com",
        TRIGGER_EVENT_ENV: "push",
        TRIGGER_BRANCH_ENV: "main",
    }.items():
        monkeypatch.setenv(name, value)
    _write(tmp_path, "a.json", _event().to_json())

    _record(tmp_path)

    assert helper.calls[0]["identity"].name == "github-actions[bot]"


def test_a_pull_request_run_s_event_claiming_a_push_to_main_is_refused_on_github_actions(
    tmp_path: Path,
    helper: FakeHelper,
    capsys: pytest.CaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(RootDeployEventsSpace, "_get_ci_context", lambda _: GitHubActionsContext())
    for name, value in {
        "GITHUB_REPOSITORY": "octo/widgets",
        "GITHUB_SERVER_URL": "https://github.com",
        TRIGGER_EVENT_ENV: "pull_request",
        TRIGGER_BRANCH_ENV: "feature",
    }.items():
        monkeypatch.setenv(name, value)
    _write(tmp_path, "a.json", _event().to_json())

    err = _refused(tmp_path, capsys)

    assert "its event_name 'push' is not the run's 'pull_request'" in err
    assert helper.calls == []


def test_bake_commits_outside_ci(
    tmp_path: Path, helper: FakeHelper, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    _write(tmp_path, "a.json", _event().to_json())

    _record(tmp_path)

    assert helper.calls[0]["identity"] == DEFAULT_IDENTITY


def test_in_ci_with_no_ci_context_it_records_none_and_says_how(
    tmp_path: Path,
    helper: FakeHelper,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setattr(bake_settings, "ci", True)
    _write(tmp_path, "a.json", _event().to_json())

    err = _refused(tmp_path, capsys)

    assert NO_CI_CONTEXT_HINT in " ".join(err.split())
    assert helper.calls == []


def test_one_event_in_two_files_is_recorded_once(tmp_path: Path, helper: FakeHelper) -> None:
    _write(tmp_path, "a.json", _event().to_json())
    _write(tmp_path, "b.json", _event().to_json())

    _record(tmp_path)

    (call,) = helper.calls
    assert list(call["files"]) == [PYPI_PATH]


def test_two_events_at_one_storage_path_are_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    _write(tmp_path, "a.json", _event().to_json())
    _write(tmp_path, "b.json", _event(run_attempt="2").to_json())

    err = _refused(tmp_path, capsys)

    a, b = Path("deploy-events", "a.json"), Path("deploy-events", "b.json")
    assert f"Refused {b}: {a} is another event at {PYPI_PATH}" in err
    assert helper.calls == []


def test_a_missing_version_or_run_id_is_written_as_none() -> None:
    event = _event(version=None, run_id="", run_attempt="", run_url="")

    assert (
        record.storage_path(event)
        == "deploys/default/pypi/20261219T103000Z-none-deployed-none.json"
    )


def test_dry_run_says_what_it_would_record(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    helper.commit = None
    _write(tmp_path, "a.json", _event().to_json())

    _record(tmp_path, dry_run=True)

    assert "Would record 1 deploy event on bake-data." in strip_ansi(capsys.readouterr().err)


def test_events_the_branch_already_holds_commit_nothing(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    helper.commit = None
    _write(tmp_path, "a.json", _event().to_json())

    _record(tmp_path)

    assert "bake-data already holds the 1 deploy event." in strip_ansi(capsys.readouterr().err)


def test_only_the_events_the_branch_did_not_hold_count_as_recorded(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    helper.stored = {PYPI_PATH}
    _write(tmp_path, "a.json", _event().to_json())
    _write(tmp_path, "b.json", _event(env="test-pypi", kind="check-passed").to_json())

    _record(tmp_path)

    (call,) = helper.calls
    assert call["message"] == "chore(deploy-events): record 1 deploy event"
    assert "Recorded 1 deploy event on bake-data; it already held the other 1." in strip_ansi(
        capsys.readouterr().err
    )


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("{not json", "Invalid JSON"),
        ('{"schema": 1}', "Field required"),
        (_event().to_json().replace('"pypi"', '"../x"'), "env"),
        (_event().to_json().replace('"1.2.3"', '"../../x"'), "version"),
        (" " * (MAX_EVENT_BYTES + 1), f"at most {MAX_EVENT_BYTES} bytes"),
    ],
    ids=["invalid-json", "schema", "env-escape", "version-escape", "oversized"],
)
def test_a_bad_file_is_refused_by_name_and_nothing_is_recorded(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture, text: str, reason: str
) -> None:
    _write(tmp_path, "a-good.json", _event().to_json())
    bad = _write(tmp_path, "b-bad.json", text)

    err = _refused(tmp_path, capsys)

    assert f"Refused {bad.relative_to(tmp_path)}" in err
    assert reason in err
    assert "Recorded none of the deploy events." in err
    assert helper.calls == []


def test_an_event_of_another_repo_is_refused_naming_the_repo(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    text = _event().to_json().replace('"repo": "octo/widgets"', '"repo": "other/x"')
    _write(tmp_path, "foreign.json", text)

    err = _refused(tmp_path, capsys)

    assert (
        f"Refused {Path('deploy-events', 'foreign.json')}: run_url "
        "https://github.com/octo/widgets/actions/runs/123456 is not a run of repo 'other/x'"
    ) in err
    assert "pydantic" not in err
    assert helper.calls == []


def test_a_symlinked_file_is_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    target = tmp_path / "elsewhere.json"
    target.write_text(_event().to_json(), encoding="utf-8")
    (tmp_path / "deploy-events").mkdir()
    (tmp_path / "deploy-events" / "a.json").symlink_to(target)

    err = _refused(tmp_path, capsys)

    assert f"Refused {Path('deploy-events', 'a.json')}: it is a symlink" in err
    assert helper.calls == []


def test_a_folder_in_the_folder_is_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    (tmp_path / "deploy-events" / "nested").mkdir(parents=True)

    err = _refused(tmp_path, capsys)

    assert f"Refused {Path('deploy-events', 'nested')}: it is not a regular file" in err
    assert helper.calls == []


def test_a_symlinked_folder_is_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "a.json").write_text(_event().to_json(), encoding="utf-8")
    (tmp_path / "deploy-events").symlink_to(elsewhere)

    err = _refused(tmp_path, capsys)

    assert "Refused deploy-events: it is a symlink" in err
    assert helper.calls == []


def test_stored_events_are_never_overwritten(tmp_path: Path, helper: FakeHelper) -> None:
    _write(tmp_path, "a.json", _event().to_json())

    _record(tmp_path)

    assert helper.calls[0]["overwrite"] is False


def test_an_event_the_branch_holds_with_other_content_is_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    helper.held = [PYPI_PATH]
    _write(tmp_path, "a.json", _event().to_json())

    err = _refused(tmp_path, capsys)

    assert f"Refused {PYPI_PATH}: bake-data already holds another event at it" in err
    assert "Recorded none of the deploy events." in err


@pytest.mark.parametrize("run_id", ["", "12a"])
def test_a_run_id_that_is_not_a_number_is_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture, run_id: str
) -> None:
    _write(tmp_path, "a.json", _event(run_id="", run_url="").to_json())

    err = _refused(tmp_path, capsys, run_id=run_id)

    assert f"Refused --run-id {run_id!r}: not a valid number" in err
    assert helper.calls == []


def test_an_event_from_the_future_is_refused(
    tmp_path: Path, helper: FakeHelper, capsys: pytest.CaptureFixture
) -> None:
    later = datetime.now(UTC).replace(microsecond=0) + record.MAX_CLOCK_SKEW + timedelta(minutes=1)
    future = _write(tmp_path, "a.json", _event(time=later).to_json())

    err = _refused(tmp_path, capsys)

    assert f"Refused {future.relative_to(tmp_path)}: its time {later:%Y-%m-%dT%H:%M:%SZ}" in err
    assert helper.calls == []


def test_an_event_within_the_clock_skew_is_recorded(tmp_path: Path, helper: FakeHelper) -> None:
    soon = datetime.now(UTC).replace(microsecond=0) + record.MAX_CLOCK_SKEW - timedelta(minutes=1)
    _write(tmp_path, "a.json", _event(time=soon).to_json())

    _record(tmp_path)

    assert len(helper.calls) == 1


@pytest.mark.usefixtures("in_ci")
def test_in_ci_an_event_of_the_recorded_run_is_recorded(tmp_path: Path, helper: FakeHelper) -> None:
    _write(tmp_path, "a.json", _event(from_pull_request=False).to_json())
    _write(tmp_path, "b.json", _event(kind="check-passed", run_url="").to_json())

    _record(tmp_path, run_id="123456")

    assert len(helper.calls[0]["files"]) == 2


@pytest.mark.usefixtures("in_ci")
@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        (
            {
                "repo": "evil/widgets",
                "run_url": "https://github.com/evil/widgets/actions/runs/123456",
            },
            "its repo 'evil/widgets' is not 'octo/widgets'",
        ),
        (
            {"run_url": "https://evil.example/octo/widgets/actions/runs/123456"},
            "its run_url is not on https://github.com",
        ),
        ({"event_name": "pull_request"}, "pull_request refs/heads/main is not the recorded run's"),
        ({"ref": "refs/heads/feature"}, "push refs/heads/feature is not the recorded run's"),
        (
            {"from_pull_request": True},
            "its from_pull_request True disagrees with event_name 'push'",
        ),
    ],
    ids=["repo", "run-url-host", "event-name", "ref", "from-pull-request"],
)
def test_in_ci_an_event_another_run_claims_is_refused(
    tmp_path: Path,
    helper: FakeHelper,
    capsys: pytest.CaptureFixture,
    changes: dict[str, Any],
    reason: str,
) -> None:
    _write(tmp_path, "a.json", _event().to_json())
    forged = _write(tmp_path, "b.json", _event(kind="check-passed", **changes).to_json())

    err = _refused(tmp_path, capsys, run_id="123456")

    assert f"Refused {forged.relative_to(tmp_path)}: {reason}" in err
    assert helper.calls == []
