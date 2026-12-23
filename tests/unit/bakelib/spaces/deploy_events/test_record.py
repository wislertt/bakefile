import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bakelib.spaces.deploy_events import record
from bakelib.spaces.deploy_events.event import MAX_EVENT_BYTES, DeployEvent
from bakelib.utils.data_branch import (
    DEFAULT_IDENTITY,
    CommitIdentity,
    DataBranchError,
    DataBranchWrite,
    ExistingPathsError,
    PushOutcomeUnknownError,
)
from tests.utils.deploy_events import older_format

SHA = "a" * 40
PYPI_PATH = "deploys/default/pypi/20261219T103000Z-1.2.3-deployed-123456.json"
CHECK_PATH = "deploys/default/pypi/20261219T103000Z-1.2.3-check-passed-123456.json"
BOT = CommitIdentity("bot", "bot@example.com")


def _event(**changes: Any) -> DeployEvent:
    fields: dict[str, Any] = {
        "repo": "octo/widgets",
        "unit": "default",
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


class FakeHelper:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.held: list[str] = []
        self.error: Exception | None = None

    def __call__(self, ctx: Any, branch: str, **kwargs: Any) -> DataBranchWrite:
        _ = ctx
        files = {path: local.read_text(encoding="utf-8") for path, local in kwargs["add"].items()}
        self.calls.append(
            {
                "branch": branch,
                "message": kwargs["message"](tuple(files), ()),
                "files": files,
                "identity": kwargs["identity"],
                "overwrite": kwargs["overwrite"],
            }
        )
        if self.error is not None:
            raise self.error
        if held := [path for path in self.held if path in files]:
            raise ExistingPathsError(branch, held)
        return DataBranchWrite("c" * 40, tuple(files))


@pytest.fixture
def helper(monkeypatch: pytest.MonkeyPatch) -> FakeHelper:
    fake = FakeHelper()
    monkeypatch.setattr(record, "write_data_branch", fake)
    return fake


@pytest.fixture
def pending(tmp_path: Path) -> Path:
    return tmp_path / ".git" / record.PENDING_FOLDER


def _pending_events(folder: Path) -> list[DeployEvent]:
    return [DeployEvent.from_json(path.read_text()) for path in sorted(folder.glob("*.json"))]


def test_ci_pushes_the_validated_event_to_its_storage_path(
    real_ctx: Context, helper: FakeHelper
) -> None:
    event = _event()

    warnings = record.push_event(real_ctx, "bake-data", event, identity=BOT)

    assert warnings == []
    (call,) = helper.calls
    assert call == {
        "branch": "bake-data",
        "message": "chore(deploy-events): record 1 deploy event",
        "files": {PYPI_PATH: event.to_json()},
        "identity": BOT,
        "overwrite": False,
    }


def test_a_failed_push_in_ci_loses_the_event_and_warns(
    real_ctx: Context, helper: FakeHelper
) -> None:
    helper.error = DataBranchError("bake-data", "remote refused")

    (warning,) = record.push_event(real_ctx, "bake-data", _event())

    assert warning.startswith("Lost the deployed event, as it did not reach bake-data:")
    assert "remote refused" in warning


def test_a_push_that_timed_out_in_ci_does_not_call_the_event_lost(
    real_ctx: Context, helper: FakeHelper
) -> None:
    helper.error = PushOutcomeUnknownError("bake-data", "origin", "c" * 40)

    (warning,) = record.push_event(real_ctx, "bake-data", _event())

    assert warning == f"Unknown whether the deployed event reached bake-data: {helper.error}"


def test_ci_loses_an_event_the_branch_holds_other_content_for(
    real_ctx: Context, helper: FakeHelper
) -> None:
    helper.held = [PYPI_PATH]

    (warning,) = record.push_event(real_ctx, "bake-data", _event())

    assert warning == f"Lost an event: the branch holds another event at {PYPI_PATH}"
    assert len(helper.calls) == 1


def test_a_local_push_leaves_no_pending_event(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    warnings = record.push_event(real_ctx, "bake-data", _event(), pending=pending)

    assert warnings == []
    assert helper.calls[0]["identity"] == DEFAULT_IDENTITY
    assert list(pending.iterdir()) == []


def test_a_failed_local_push_keeps_the_event_pending(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    helper.error = DataBranchError("bake-data", "offline")
    event = _event()

    (warning,) = record.push_event(real_ctx, "bake-data", event, pending=pending)

    assert warning.startswith(f"Kept 1 deploy event in {pending} for the next deploy")
    assert _pending_events(pending) == [event]


def test_the_next_local_push_takes_the_pending_events_and_removes_them(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    helper.error = DataBranchError("bake-data", "offline")
    deployed, checked = _event(), _event(kind="check-passed")
    record.push_event(real_ctx, "bake-data", deployed, pending=pending)
    helper.error = None

    warnings = record.push_event(real_ctx, "bake-data", checked, pending=pending)

    assert warnings == []
    assert helper.calls[-1]["files"] == {
        CHECK_PATH: checked.to_json(),
        PYPI_PATH: deployed.to_json(),
    }
    assert helper.calls[-1]["message"] == "chore(deploy-events): record 2 deploy events"
    assert list(pending.iterdir()) == []


def test_a_pending_event_the_branch_holds_other_content_for_stays_and_the_rest_go(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    helper.error = DataBranchError("bake-data", "offline")
    record.push_event(real_ctx, "bake-data", _event(), pending=pending)
    (kept,) = pending.glob("*.json")
    helper.error, helper.held = None, [PYPI_PATH]
    checked = _event(kind="check-passed")

    (warning,) = record.push_event(real_ctx, "bake-data", checked, pending=pending)

    assert warning == f"Kept {kept}: the branch holds another event at {PYPI_PATH}"
    assert helper.calls[-1]["files"] == {CHECK_PATH: checked.to_json()}
    assert list(pending.glob("*.json")) == [kept]


def test_a_file_in_the_pending_folder_that_is_no_event_is_kept_and_named(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    pending.mkdir(parents=True)
    junk = pending / "junk.json"
    junk.write_text("{}")

    (warning,) = record.push_event(real_ctx, "bake-data", _event(), pending=pending)

    assert warning.startswith(f"Kept {junk}, which is not a deploy event:")
    assert list(helper.calls[0]["files"]) == [PYPI_PATH]
    assert junk.exists()


def test_a_partial_file_a_crash_left_is_removed_and_a_fresh_one_kept(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    pending.mkdir(parents=True)
    stale, fresh = pending / ".stale.tmp", pending / ".fresh.tmp"
    stale.write_text("{")
    fresh.write_text("{")
    old = time.time() - record.STALE_PARTIAL_SECONDS - 60
    os.utime(stale, (old, old))

    warnings = record.push_event(real_ctx, "bake-data", _event(), pending=pending)

    assert warnings == []
    assert list(helper.calls[0]["files"]) == [PYPI_PATH]
    assert sorted(pending.iterdir()) == [fresh]


@pytest.mark.parametrize("kind", ["symlink", "folder", "oversized"])
def test_a_pending_entry_that_is_not_a_small_regular_file_is_kept(
    real_ctx: Context, helper: FakeHelper, pending: Path, tmp_path: Path, kind: str
) -> None:
    pending.mkdir(parents=True)
    entry = pending / "entry.json"
    if kind == "symlink":
        target = tmp_path / "elsewhere.json"
        target.write_text(_event(env="test-pypi").to_json())
        entry.symlink_to(target)
    elif kind == "folder":
        entry.mkdir()
    else:
        entry.write_text(" " * (MAX_EVENT_BYTES + 1))

    (warning,) = record.push_event(real_ctx, "bake-data", _event(), pending=pending)

    assert warning.startswith(f"Kept {entry}, which is not a deploy event:")
    assert list(helper.calls[0]["files"]) == [PYPI_PATH]


@pytest.mark.parametrize(("count", "phrase"), [(1, "1 deploy event"), (2, "2 deploy events")])
def test_pending_events_of_an_older_format_are_kept_and_counted_in_one_warning(
    real_ctx: Context, helper: FakeHelper, pending: Path, count: int, phrase: str
) -> None:
    pending.mkdir(parents=True)
    older = [pending / f"{n}.json" for n in range(count)]
    for path in older:
        path.write_text(older_format(_event().to_json()))

    (warning,) = record.push_event(real_ctx, "bake-data", _event(), pending=pending)

    assert warning == f"Kept {phrase} of an older format this bake no longer reads in {pending}"
    assert sorted(pending.iterdir()) == older
    assert list(helper.calls[0]["files"]) == [PYPI_PATH]


def test_two_pending_events_for_one_storage_path_push_the_first_and_keep_the_other(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    helper.error = DataBranchError("bake-data", "offline")
    record.push_event(real_ctx, "bake-data", _event(), pending=pending)
    helper.error = None

    (warning,) = record.push_event(real_ctx, "bake-data", _event(run_attempt="2"), pending=pending)

    assert "another event goes to " + PYPI_PATH in warning
    assert len(list(pending.glob("*.json"))) == 1


def test_a_symlinked_pending_folder_is_not_written_and_the_event_still_pushes(
    real_ctx: Context, helper: FakeHelper, pending: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    pending.parent.mkdir(parents=True)
    pending.symlink_to(elsewhere)

    (warning,) = record.push_event(real_ctx, "bake-data", _event(), pending=pending)

    assert warning.startswith("Kept no copy of the deployed event:")
    assert list(helper.calls[0]["files"]) == [PYPI_PATH]
    assert list(elsewhere.iterdir()) == []


def test_a_missing_version_or_run_id_is_written_as_none() -> None:
    event = _event(version=None, run_id="", run_attempt="", run_url="")

    assert (
        record.storage_path(event)
        == "deploys/default/pypi/20261219T103000Z-none-deployed-none.json"
    )


def test_several_events_go_out_in_one_commit(
    real_ctx: Context, helper: FakeHelper, pending: Path
) -> None:
    events = [_event(unit="a", kind="check-failed"), _event(unit="b", kind="check-failed")]

    warnings = record.push_events(real_ctx, "bake-data", events, pending=pending)

    assert warnings == []
    (call,) = helper.calls
    assert call["message"] == "chore(deploy-events): record 2 deploy events"
    assert sorted(call["files"]) == [
        "deploys/a/pypi/20261219T103000Z-1.2.3-check-failed-123456.json",
        "deploys/b/pypi/20261219T103000Z-1.2.3-check-failed-123456.json",
    ]
    assert list(pending.iterdir()) == []


def test_several_events_lost_in_ci_are_counted(real_ctx: Context, helper: FakeHelper) -> None:
    helper.error = DataBranchError("bake-data", "remote refused")
    events = [_event(unit="a", kind="check-failed"), _event(unit="b", kind="check-failed")]

    (warning,) = record.push_events(real_ctx, "bake-data", events)

    assert warning.startswith("Lost 2 deploy events, as they did not reach bake-data:")
