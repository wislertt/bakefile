import json
import subprocess
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import typer
import zerv

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.deploy_events import RootDeployEventsSpace
from bakelib.spaces.deploy_events import space as space_module
from bakelib.spaces.deploy_events.event import Change, DeployEvent
from bakelib.spaces.deploy_events.record import storage_path
from bakelib.spaces.deploy_events.report import (
    MISPLACED,
    OLDER_EVENT,
    UNREADABLE,
    Pair,
    Period,
    StoredEvents,
    build_report,
    deploys_per_env,
    dora_metrics,
    month_period,
    prune_paths,
    read_stored_events,
    render_pruned,
    render_report,
)
from bakelib.spaces.deploy_events.space import ReportFormat
from bakelib.spaces.github_actions import ZERV_FLOW_PYTHON_LIB, ZervFlowGitHubActionsSpace
from bakelib.spaces.github_actions.ci_context import GitHubActionsContext
from bakelib.spaces.github_actions.zerv_flow import DEPLOY_REPORT
from bakelib.spaces.python import PythonLibSpace
from bakelib.utils.data_branch import DataBranchError, DataBranchWrite, TreeEntry
from tests.utils.deploy_events import older_format
from tests.utils.git import without_git_options
from tests.utils.runs import captured

WINDOW = timedelta(days=14)
NOW = datetime(2027, 1, 5, tzinfo=UTC)
DECEMBER = month_period("2026-12", NOW)
TIP = "7" * 40
BRANCH = "bake-data"
RENDERED = {
    "v1.2.3": "1.2.3",
    "v1.2.2": "1.2.2",
    "1.0.0a1": "1.0.0-alpha.1",
    "1.0.0.post1": "1.0.0-post.1",
    "1.2.3rc1": "1.2.3-rc.1",
    "2.0.0b1": "2.0.0-beta.1",
}


def _fake_render(version: str, output_format: str) -> str:
    assert output_format == "semver"
    if version in RENDERED:
        return RENDERED[version]
    if version[:1].isdigit():
        return version
    raise zerv.ZervError("InvalidVersion", f"Invalid version: {version}")


@pytest.fixture(autouse=True)
def zerv_render() -> Generator[MagicMock]:
    with patch("zerv.render", side_effect=_fake_render) as render:
        yield render


def _at(day: int, month: int = 12, hour: int = 0) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


def _january(day: int) -> datetime:
    return datetime(2027, 1, day, tzinfo=UTC)


def _event(
    kind: str, version: str | None, day: int, month: int = 12, hour: int = 0, **fields: Any
) -> DeployEvent:
    return DeployEvent.model_validate(
        {
            "repo": "octo/widgets",
            "unit": "default",
            "env": "pypi",
            "version": version,
            "sha": "",
            "ref": "refs/heads/main",
            "event_name": "push",
            "kind": kind,
            "time": _at(day, month, hour),
            "run_id": "1",
            "run_attempt": "1",
            "run_url": "",
            "production": True,
            "lead_time_source": "git",
        }
        | fields
    )


def _deployed(version: str | None, day: int, month: int = 12, **fields: Any) -> DeployEvent:
    return _event("deployed", version, day, month, **fields)


class _NamedChecks(DeployEvent):
    checks: tuple[str, ...] = ()
    failed_checks: tuple[str, ...] = ()


# a check run that names its checks, as check-deploy records them
def _named(
    kind: str,
    version: str,
    day: int,
    *,
    ran: tuple[str, ...],
    failed: tuple[str, ...] = (),
    **fields: Any,
) -> DeployEvent:
    event = _event(kind, version, day, **fields)
    return _NamedChecks.model_validate(
        event.model_dump(by_alias=True) | {"checks": ran, "failed_checks": failed}
    )


def _change(day: int, month: int = 12) -> Change:
    return Change(pr=1, first_commit_time=_at(day, month), source="pull-request")


class TestMonthPeriod:
    def test_default_is_the_previous_calendar_month(self) -> None:
        period = month_period(None, datetime(2027, 1, 1, 0, 30, tzinfo=UTC))

        assert period == Period("2026-12", _at(1), datetime(2027, 1, 1, tzinfo=UTC))

    def test_named_month(self) -> None:
        assert month_period("2026-02", _at(5)) == Period(
            "2026-02", _at(1, 2), datetime(2026, 3, 1, tzinfo=UTC)
        )

    def test_rejects_the_last_representable_month(self) -> None:
        with pytest.raises(ValueError, match="9999-12"):
            month_period("9999-12", _at(5))

    @pytest.mark.parametrize("month", ["2026-13", "2026-1", "december", "202\u0666-12"])
    def test_rejects_what_is_not_a_month(self, month: str) -> None:
        with pytest.raises(ValueError, match="YYYY-MM"):
            month_period(month, _at(5))


class TestDeploymentFrequency:
    def test_counts_the_first_deployed_event_per_env_and_version(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _deployed("1.0.0", 2, hour=3),
            _deployed("1.0.0", 3, env="npm"),
            _deployed("1.1.0", 4),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 3

    def test_counts_only_production_deploys_in_the_month(self) -> None:
        events = [
            _deployed("1.0.0", 30, month=11),
            _deployed("1.1.0", 2, production=False, env="test-pypi"),
            _deployed("1.2.0", 3),
            _event("check-passed", "1.2.0", 3),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 1

    def test_counts_an_unversioned_deploy_once_per_run(self) -> None:
        events = [
            _deployed(None, 2, sha="a" * 40, run_id="11"),
            _deployed(None, 2, hour=1, sha="a" * 40, run_id="11", run_attempt="2"),
            _deployed(None, 3, sha="b" * 40, run_id="12"),
            _deployed(None, 4, sha="a" * 40, run_id="13"),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 3
        assert deploys_per_env(events, DECEMBER)[Pair("default", "pypi")].from_default_branch == 3

    def test_counts_each_unversioned_deploy_without_a_run_on_its_own(self) -> None:
        events = [_deployed(None, 4, run_id=""), _deployed(None, 4, run_id="")]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 2

    def test_a_re_run_in_the_next_month_counts_in_the_first_one(self) -> None:
        events = [_deployed("1.0.0", 30, month=11), _deployed("1.0.0", 1)]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 0


class TestLeadTime:
    def test_runs_from_each_change_to_its_first_deployed_event(self) -> None:
        changes = (_change(1), _change(3), _change(9))
        events = [
            _deployed("1.0.0", 10, changes=changes),
            _deployed("1.0.0", 12, changes=changes),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert metrics.lead_times == (timedelta(days=9), timedelta(days=7), timedelta(days=1))

    def test_leaves_out_deploys_without_lead_time_and_changes_without_a_time(self) -> None:
        untimed = Change(pr=2, first_commit_time=None, source="pull-request")
        events = [
            _deployed("1.0.0", 10, changes=(_change(9), untimed)),
            _deployed("1.1.0", 11, lead_time_source="none"),
            _deployed("1.2.0", 12, lead_time_source="none"),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert metrics.lead_times == (timedelta(days=1),)
        assert metrics.deploys_without_lead_time == 2
        assert metrics.changes_without_time == 1

    def test_an_unlinked_change_is_left_out_and_counted_in_a_note(self) -> None:
        unlinked = Change(pr=None, first_commit_time=_at(10), source="unlinked")
        old_author_date = Change(pr=None, first_commit_time=_at(8), source="author-date")
        events = [_deployed("1.0.0", 10, changes=(_change(9), old_author_date, unlinked))]

        metrics = dora_metrics(events, DECEMBER, WINDOW)
        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert metrics.lead_times == (timedelta(days=1), timedelta(days=2))
        assert metrics.unlinked_changes == 1
        assert "- Left out of lead time: 1 of 3 changes not linked to a pull request.\n" in report

    def test_a_month_of_only_unlinked_changes_shows_no_lead_time(self) -> None:
        unlinked = Change(pr=None, first_commit_time=_at(10), source="unlinked")
        events = [_deployed("1.0.0", 10, changes=(unlinked,))]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "| Lead time for changes (median) | n/a |\n" in report
        assert "- Left out of lead time: 1 of 1 change not linked to a pull request.\n" in report

    def test_a_dirty_deploy_counts_in_frequency_and_failures_but_not_lead_time(self) -> None:
        events = [
            _deployed("1.0.0", 10, changes=(_change(9),)),
            _deployed("1.1.0", 11, run_id="2", dirty=True, lead_time_source="none", source="local"),
            _event("check-failed", "1.1.0", 11, hour=1, run_id="2"),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)
        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert (metrics.deploys, len(metrics.failures)) == (2, 1)
        assert metrics.lead_times == (timedelta(days=1),)
        assert (metrics.dirty_deploys, metrics.deploys_without_lead_time) == (1, 0)
        assert (
            "- Left out of lead time: 1 dirty deploy, from a tree with uncommitted changes.\n"
            in report
        )


def _failures(events: list[DeployEvent]) -> dict[str | None, datetime | None]:
    failures = dora_metrics(events, DECEMBER, WINDOW).failures
    return {failure.deploy.version: failure.recovered_at for failure in failures}


class TestChangeFailures:
    def test_a_failed_check_after_the_deploy_fails_the_release(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "1.0.0", 2, hour=1),
            _deployed("1.0.1", 3),
            _event("check-passed", "1.0.1", 3, hour=1),
        ]

        assert _failures(events) == {"1.0.0": _at(3)}

    def test_a_non_production_failed_check_fails_nothing(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "1.0.0", 2, production=False, env="test-pypi"),
        ]

        assert _failures(events) == {}

    def test_a_fix_within_the_window_fails_the_release(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-passed", "1.0.0", 2),
            _deployed("1.0.1", 16, fixes=("v1.0.0",)),
        ]

        assert _failures(events) == {"1.0.0": _at(16)}

    def test_a_fix_after_the_window_fails_nothing(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _deployed("1.0.1", 16, hour=1, fixes=("v1.0.0",)),
        ]

        assert _failures(events) == {}

    def test_a_fix_in_another_env_fails_nothing(self) -> None:
        events = [_deployed("1.0.0", 2), _deployed("1.0.1", 3, env="npm", fixes=("v1.0.0",))]

        assert _failures(events) == {}

    def test_a_failed_check_and_two_fixes_fail_the_release_once(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "1.0.0", 2),
            _deployed("1.0.1", 3, fixes=("v1.0.0",)),
            _event("check-passed", "1.0.1", 3),
            _deployed("1.0.2", 5, fixes=("v1.0.0",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert _failures(events) == {"1.0.0": _at(5)}
        assert metrics.deploys == 3

    def test_the_next_deploy_ends_a_failed_check_s_recovery_even_when_it_fails(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "1.0.0", 2),
            _deployed("1.0.1", 3),
            _event("check-failed", "1.0.1", 3),
            _deployed("1.0.2", 6),
            _event("check-passed", "1.0.2", 6),
        ]

        assert _failures(events) == {"1.0.0": _at(3), "1.0.1": _at(6)}

    def test_a_failed_check_with_no_later_run_or_deploy_has_not_recovered(self) -> None:
        events = [_deployed("1.0.0", 2), _event("check-failed", "1.0.0", 2)]

        assert _failures(events) == {"1.0.0": None}

    def test_a_later_passing_run_of_the_same_deploy_ends_the_recovery(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-failed", "1.0.0", 2, hour=1, run_id="11"),
            _event("check-passed", "1.0.0", 2, hour=5, run_id="12"),
            _deployed("1.0.1", 4, run_id="13"),
        ]

        assert _failures(events) == {"1.0.0": _at(2, hour=5)}

    def test_a_passing_run_before_the_failed_one_ends_no_recovery(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-passed", "1.0.0", 2, hour=1, run_id="12"),
            _event("check-failed", "1.0.0", 2, hour=2, run_id="13"),
        ]

        assert _failures(events) == {"1.0.0": None}

    @pytest.mark.parametrize(
        ("ran", "recovered"),
        [(("smoke",), None), (("smoke", "health"), _at(2, hour=5)), ((), _at(2, hour=5))],
    )
    def test_recovery_ends_at_a_passing_run_that_covers_the_failed_checks(
        self, ran: tuple[str, ...], recovered: datetime | None
    ) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _named(
                "check-failed",
                "1.0.0",
                2,
                hour=1,
                run_id="11",
                ran=("smoke", "health"),
                failed=("health",),
            ),
            _named("check-passed", "1.0.0", 2, hour=5, run_id="12", ran=ran),
        ]

        assert _failures(events) == {"1.0.0": recovered}

    def test_a_run_naming_no_failed_check_is_covered_only_by_a_run_naming_none(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-failed", "1.0.0", 2, hour=1, run_id="11"),
            _named("check-passed", "1.0.0", 2, hour=3, run_id="12", ran=("smoke", "health")),
            _event("check-passed", "1.0.0", 2, hour=5, run_id="13"),
        ]

        assert _failures(events) == {"1.0.0": _at(2, hour=5)}

    def test_a_failure_after_a_recovery_starts_a_new_one(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _named("check-failed", "1.0.0", 2, hour=1, ran=("a", "b"), failed=("a",)),
            _named("check-passed", "1.0.0", 2, hour=2, ran=("a",)),
            _named("check-failed", "1.0.0", 2, hour=3, ran=("b",), failed=("b",)),
            _named("check-passed", "1.0.0", 2, hour=4, ran=("b",)),
        ]

        assert _failures(events) == {"1.0.0": _at(2, hour=4)}

    def test_a_passing_run_must_cover_every_check_failed_since_the_last_recovery(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _named("check-failed", "1.0.0", 2, hour=1, ran=("a",), failed=("a",)),
            _named("check-failed", "1.0.0", 2, hour=2, ran=("b",), failed=("b",)),
            _named("check-passed", "1.0.0", 2, hour=3, ran=("b",)),
            _named("check-passed", "1.0.0", 2, hour=4, ran=("a", "b")),
        ]

        assert _failures(events) == {"1.0.0": _at(2, hour=4)}

    def test_a_release_failed_only_by_a_fix_recovers_at_the_fix_with_no_checks(self) -> None:
        events = [_deployed("1.0.0", 2), _deployed("1.0.1", 4, fixes=("v1.0.0",))]

        assert _failures(events) == {"1.0.0": _at(4)}

    def test_a_redeploy_of_the_same_sha_in_a_new_run_is_its_own_deploy(self) -> None:
        sha_a, sha_b = "a" * 40, "b" * 40
        events = [
            _deployed(None, 2, sha=sha_a, run_id="11"),
            _deployed(None, 3, sha=sha_b, run_id="12"),
            _event("check-failed", None, 3, hour=1, sha=sha_b, run_id="12"),
            _deployed(None, 4, sha=sha_a, run_id="13"),
            _event("check-passed", None, 4, hour=1, sha=sha_a, run_id="13"),
        ]

        assert _failures(events) == {None: _at(4)}

    def test_a_rollback_redeploy_of_an_earlier_version_ends_the_recovery(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-passed", "1.0.0", 2, hour=1, run_id="11"),
            _deployed("1.1.0", 3, run_id="12"),
            _event("check-failed", "1.1.0", 3, hour=1, run_id="12"),
            _deployed("1.0.0", 4, run_id="13"),
            _event("check-passed", "1.0.0", 4, hour=1, run_id="13"),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert _failures(events) == {"1.1.0": _at(4)}
        assert metrics.deploys == 3

    def test_a_later_fix_fails_only_the_first_deploy_of_a_rolled_back_version(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-passed", "1.0.0", 2, hour=1, run_id="11"),
            _deployed("1.1.0", 3, run_id="12"),
            _event("check-passed", "1.1.0", 3, hour=1, run_id="12"),
            _deployed("1.0.0", 4, run_id="13"),
            _event("check-passed", "1.0.0", 4, hour=1, run_id="13"),
            _deployed("1.1.1", 5, run_id="14", fixes=("v1.0.0",)),
        ]

        failures = dora_metrics(events, DECEMBER, WINDOW).failures

        assert [(f.deploy.time, f.recovered_at) for f in failures] == [(_at(2), _at(5))]

    def test_a_check_from_another_run_of_the_version_fails_the_deploy(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-failed", "1.0.0", 3, run_id="12", source="local"),
        ]

        assert _failures(events) == {"1.0.0": None}

    @pytest.mark.parametrize("other", [{"unit": "api"}, {"env": "npm"}, {"version": "1.0.1"}])
    def test_a_check_of_another_unit_env_or_version_fails_nothing(
        self, other: dict[str, Any]
    ) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-failed", "1.0.0", 3, run_id="12").model_copy(update=other),
        ]

        assert _failures(events) == {}

    @pytest.mark.parametrize("version", [None, "1.0.0"])
    def test_a_check_with_no_run_pairs_by_version(self, version: str | None) -> None:
        events = [
            _deployed(version, 2, run_id=""),
            _event("check-failed", version, 2, hour=1, run_id=""),
        ]

        assert _failures(events) == {version: None}

    def test_a_deploy_with_a_passing_and_a_failing_check_run_is_failed(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-passed", "1.0.0", 2, hour=1, run_id="11"),
            _event("check-failed", "1.0.0", 2, hour=2, run_id="12"),
        ]

        assert _failures(events) == {"1.0.0": None}

    @pytest.mark.parametrize("order", [(1, 2), (2, 1)])
    def test_runs_of_the_same_second_read_the_failure_first_in_any_order(
        self, order: tuple[int, int]
    ) -> None:
        runs = {
            1: _event("check-failed", "1.0.0", 2, hour=1, run_id="12"),
            2: _event("check-passed", "1.0.0", 2, hour=1, run_id="13"),
        }
        events = [_deployed("1.0.0", 2, run_id="11"), *(runs[n] for n in order)]

        assert _failures(events) == {"1.0.0": _at(2, hour=1)}

    def test_a_check_pairs_with_the_latest_deploy_of_its_version_at_or_before_it(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _deployed("1.0.0", 4, run_id="12"),
            _event("check-failed", "1.0.0", 4, run_id="13"),
        ]

        failures = dora_metrics(events, DECEMBER, WINDOW).failures

        assert [(f.deploy.run_id, f.recovered_at) for f in failures] == [("12", None)]

    def test_a_check_between_two_deploys_of_its_version_pairs_with_the_earlier(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _event("check-failed", "1.0.0", 3, run_id="13"),
            _deployed("1.0.0", 4, run_id="12"),
        ]

        failures = dora_metrics(events, DECEMBER, WINDOW).failures

        assert [(f.deploy.run_id, f.recovered_at) for f in failures] == [("11", _at(4))]

    def test_a_check_failed_before_the_deploy_does_not_count(self) -> None:
        events = [_event("check-failed", "1.0.0", 1), _deployed("1.0.0", 2)]

        assert _failures(events) == {}


class TestLateRegressions:
    def test_a_fix_on_day_14_counts_as_failure_and_rework(self) -> None:
        events = [
            _deployed("1.0.0", 1, run_id="11"),
            _deployed("1.0.1", 15, run_id="12", fixes=("v1.0.0",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert (len(metrics.failures), metrics.rework, metrics.late_regressions) == (1, 1, ())

    def test_a_late_fix_is_listed_and_counted_nowhere(self) -> None:
        events = [
            _deployed("1.0.0", 1, run_id="11"),
            _deployed("1.0.1", 16, run_id="12", fixes=("v1.0.0",), changes=(_change(14),)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)
        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert (metrics.failures, metrics.rework) == ((), 0)
        assert [(late.release.version, late.fix.version) for late in metrics.late_regressions] == [
            ("1.0.0", "1.0.1")
        ]
        assert (
            "- Late regressions, in neither change fail rate nor rework: "
            "1.0.0 fixed by #1, 15 days after its deploy.\n"
        ) in report

    @pytest.mark.parametrize(
        ("sha", "named"), [("ab" * 20, "abababababab"), ("", "an unknown commit")]
    )
    def test_a_late_fix_with_no_pull_request_is_named_by_its_commit(
        self, sha: str, named: str
    ) -> None:
        events = [
            _deployed("1.0.0", 1, run_id="11"),
            _deployed("1.0.1", 20, run_id="12", fixes=("v1.0.0",), sha=sha),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert f"1.0.0 fixed by {named}, 19 days after its deploy." in report

    def test_a_gap_just_past_the_window_reads_as_more_than_its_days(self) -> None:
        events = [
            _deployed("1.0.0", 1, run_id="11"),
            _event("deployed", "1.0.1", 15, hour=5, run_id="12", fixes=("v1.0.0",)),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "1.0.0 fixed by an unknown commit, 15 days after its deploy." in report

    def test_a_deploy_with_a_late_and_an_on_time_fix_is_rework(self) -> None:
        events = [
            _deployed("1.0.0", 1, run_id="11"),
            _deployed("1.1.0", 10, run_id="12"),
            _deployed("1.1.1", 20, run_id="13", fixes=("v1.0.0", "v1.1.0")),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert (metrics.rework, len(metrics.late_regressions)) == (1, 1)


class TestRework:
    def test_a_deploy_with_fixes_is_rework(self) -> None:
        events = [_deployed("1.0.0", 2), _deployed("1.0.1", 3, fixes=("v0.9.0",))]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 1

    def test_only_the_first_deploy_after_a_failed_check_is_rework(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "1.0.0", 2),
            _deployed("1.0.1", 3),
            _event("check-passed", "1.0.1", 3),
            _deployed("1.0.2", 4),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 1

    def test_a_re_run_counts_once_in_both_numerator_and_denominator(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _deployed("1.0.1", 3, fixes=("v1.0.0",)),
            _deployed("1.0.1", 3, hour=2, fixes=("v1.0.0",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert (metrics.rework, metrics.deploys) == (1, 2)

    def test_a_check_failed_after_the_next_deploy_makes_it_no_rework(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _deployed("1.0.1", 3),
            _event("check-failed", "1.0.0", 4),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 0

    def test_the_first_deploy_of_a_month_after_a_failed_release_is_rework(self) -> None:
        events = [
            _deployed("1.0.0", 30, month=11),
            _event("check-failed", "1.0.0", 30, month=11),
            _deployed("1.0.1", 1),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 1

    def test_a_rollback_after_a_delayed_failure_is_rework_once(self) -> None:
        events = [
            _deployed("1.9.0", 2, run_id="11"),
            _deployed("1.10.0", 3, run_id="12"),
            _event("check-passed", "1.10.0", 3, hour=1, run_id="12"),
            _deployed("1.9.0", 5, run_id="13"),
            _deployed("1.9.0", 5, hour=2, run_id="13"),
            _deployed("1.10.1", 6, run_id="14", fixes=("v1.10.0",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert (metrics.rework, metrics.deploys) == (2, 4)

    def test_a_redeploy_of_the_same_version_is_no_rollback(self) -> None:
        events = [_deployed("1.0.0", 2, run_id="11"), _deployed("1.0.0", 3, run_id="12")]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 0

    @pytest.mark.parametrize(
        ("previous", "current"),
        [("1.1.0", None), (None, "1.0.0"), ("1.1.0", "release-1"), ("release-2", "1.0.0")],
    )
    def test_a_missing_or_unparseable_version_is_no_rollback(
        self, previous: str | None, current: str | None
    ) -> None:
        events = [_deployed(previous, 2, run_id="11"), _deployed(current, 3, run_id="12")]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 0

    def test_a_rollback_after_a_failed_check_is_rework_once(self) -> None:
        events = [
            _deployed("1.0.0", 2, run_id="11"),
            _deployed("1.1.0", 3, run_id="12"),
            _event("check-failed", "1.1.0", 3, hour=1, run_id="12"),
            _deployed("1.0.0", 4, run_id="13"),
        ]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 1

    @pytest.mark.parametrize(
        ("previous", "current", "rework"),
        [
            ("1.10.0", "1.9.0", 1),
            ("1.0.0", "1.0.0-1", 1),
            ("1.0.0-1", "1.0.0", 0),
            ("1.0.0-alpha.1.2", "1.0.0-alpha.1", 1),
            ("1.0.0-alpha.1", "1.0.0-alpha.1.2", 0),
            ("1.0.0-alpha.beta", "1.0.0-alpha.1", 1),
            ("1.0.0-alpha.10", "1.0.0-alpha.2", 1),
            ("1.0.0-beta", "1.0.0-alpha.1", 1),
            ("1.0.0", "1.0.0a1", 1),
            ("1.0.0+build.6", "1.0.0+build.5", 0),
            ("v1.2.3", "1.2.3", 0),
            ("1.2.3", "v1.2.2", 1),
        ],
    )
    def test_a_rollback_follows_semver_precedence(
        self, previous: str, current: str, rework: int
    ) -> None:
        events = [_deployed(previous, 2, run_id="11"), _deployed(current, 3, run_id="12")]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == rework

    def test_a_pep440_post_release_ranks_below_its_release(self) -> None:
        events = [_deployed("1.0.0", 2, run_id="11"), _deployed("1.0.0.post1", 3, run_id="12")]

        assert dora_metrics(events, DECEMBER, WINDOW).rework == 1

    def test_renders_each_version_once(self, zerv_render: MagicMock) -> None:
        events = [
            _deployed(version, day, run_id=str(day))
            for day, version in enumerate(["1.0.0", "1.1.0", "1.0.0", "1.1.0", "1.0.0"], 2)
        ]

        render_report(events, DECEMBER, WINDOW, NOW)

        assert sorted(call.kwargs["version"] for call in zerv_render.call_args_list) == [
            "1.0.0",
            "1.1.0",
        ]

    def test_a_version_zerv_cannot_render_as_semver_is_noted(self) -> None:
        version = "release-1"
        events = [_deployed("2.0.0", 2, run_id="11"), _deployed(version, 3, run_id="12")]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "| Rework rate | 0% (0 of 2) |" in report
        assert (
            f"- Left out of the rollback rule: {version}, which zerv cannot render as SemVer.\n"
            in report
        )

    def test_a_render_that_is_not_semver_is_noted(self, zerv_render: MagicMock) -> None:
        zerv_render.side_effect = None
        zerv_render.return_value = "not-semver"
        events = [_deployed("1.1.0", 2, run_id="11"), _deployed("1.0.0", 3, run_id="12")]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "- Left out of the rollback rule: 1.1.0, 1.0.0, which zerv" in report

    def test_a_failing_zerv_finds_no_rollback(self, zerv_render: MagicMock) -> None:
        zerv_render.side_effect = zerv.BinaryNotFoundError("no zerv binary", "zerv")
        events = [_deployed("1.1.0", 2, run_id="11"), _deployed("1.0.0", 3, run_id="12")]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "| Rework rate | 0% (0 of 2) |" in report
        assert "- Left out of the rollback rule: 1.1.0, 1.0.0, which zerv" in report

    def test_a_production_env_with_only_pre_release_deploys_shows_as_non_production(
        self,
    ) -> None:
        events = [
            _deployed("1.0.0", 2, month=11),
            _deployed("1.1.0-rc.1", 2, event_name="pull_request", production=False),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "(production)" not in report
        assert "<summary>Non-production envs (1)</summary>" in report
        assert "### default / pypi (pre-releases only)" in report
        assert "| Deployment frequency | 1 deploy |" in report
        assert "| pypi | 0 | 1 |" in report

    def test_a_pre_release_only_production_pair_does_not_make_a_repo_total(self) -> None:
        events = [
            _deployed("1.0.0", 2, unit="web"),
            _deployed("1.0.0", 2, month=11, unit="api"),
            _deployed("1.1.0-rc.1", 3, unit="api", event_name="pull_request", production=False),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "Repo total" not in report
        assert "### web / pypi (production)" in report
        assert "### api / pypi (production)" not in report
        assert "### api / pypi (pre-releases only)" in report

    def test_an_env_whose_release_was_not_production_is_not_a_production_env(self) -> None:
        release = _deployed("1.0.0", 2, env="test-pypi", production=False)

        report = render_report([release], DECEMBER, WINDOW, NOW)

        assert "### default / test-pypi (not a production env)" in report

    def test_an_env_with_no_release_ever_has_no_release_recorded(self) -> None:
        pre_release = _deployed("1.1.0-rc.1", 2, event_name="pull_request", production=False)

        report = render_report([pre_release], DECEMBER, WINDOW, NOW)

        assert "### default / pypi (no release recorded)" in report
        assert "pre-releases only" not in report

    def test_pre_releases_after_a_production_release_are_pre_releases_only(self) -> None:
        events = [
            _deployed("1.0.0", 2, month=11),
            _deployed("1.1.0-rc.1", 2, production=False),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "### default / pypi (pre-releases only)" in report

    def test_pre_releases_after_a_non_production_release_are_not_a_production_env(
        self,
    ) -> None:
        events = [
            _deployed("1.0.0", 2, month=11, env="test-pypi", production=False),
            _deployed("1.1.0-rc.1", 2, env="test-pypi", production=False),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert "### default / test-pypi (not a production env)" in report


class TestDeploysPerEnv:
    def test_splits_successful_deploys_from_prs_and_from_the_default_branch(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _deployed("1.1.0b1", 3, env="test-pypi", event_name="pull_request", production=False),
            _deployed("1.1.0b1", 3, hour=1, env="test-pypi", event_name="pull_request"),
            _deployed("1.1.0rc1", 4, event_name="pull_request", production=False),
            _deployed("1.1.0", 5, env="test-pypi", production=False),
            _event("check-passed", "1.1.0", 5, env="test-pypi"),
            _deployed("0.9.0", 30, month=11, env="test-pypi"),
        ]

        table = deploys_per_env(events, DECEMBER)

        assert {
            pair.env: (row.from_default_branch, row.from_prs) for pair, row in table.items()
        } == {
            "pypi": (1, 1),
            "test-pypi": (1, 1),
        }

    def test_the_ci_context_s_pull_request_mark_decides_over_the_event_name(self) -> None:
        events = [
            _deployed("1.0.0", 2, event_name="merge_request_event", from_pull_request=True),
            _deployed("1.0.1", 3, event_name="pull_request", from_pull_request=False),
        ]

        (row,) = deploys_per_env(events, DECEMBER).values()

        assert (row.from_default_branch, row.from_prs) == (1, 1)

    def test_an_event_recorded_before_the_mark_counts_pull_request_target_from_the_default_branch(
        self,
    ) -> None:
        events = [
            _deployed("1.0.0", 2, event_name="pull_request_target"),
            _deployed("1.0.1", 3, event_name="pull_request"),
        ]

        (row,) = deploys_per_env(events, DECEMBER).values()

        assert (row.from_default_branch, row.from_prs) == (1, 1)

    def test_pre_releases_stay_out_of_dora(self) -> None:
        events = [_deployed("1.1.0rc1", 4, event_name="pull_request", production=False)]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 0


class TestDeployUnits:
    def test_each_unit_deployed_in_one_run_is_its_own_deploy(self) -> None:
        units = [f"svc{n}" for n in range(10)]
        events = [_deployed("1.2.3", 2, unit=unit, env="prod") for unit in units]
        events.append(_event("check-failed", "1.2.3", 2, hour=1, unit="svc3", env="prod"))

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert metrics.deploys == 10
        assert [(f.deploy.unit, f.deploy.version) for f in metrics.failures] == [("svc3", "1.2.3")]

    def test_a_fix_naming_a_unit_fails_only_that_unit_s_first_deploy(self) -> None:
        events = [
            _deployed("1.2.3", 2, unit="api", env="prod", run_id="11"),
            _deployed("1.2.3", 2, unit="web", env="prod", run_id="11"),
            _deployed("1.2.3", 3, unit="api", env="prod", run_id="12"),
            _deployed("1.2.4", 5, unit="api", env="prod", run_id="13", fixes=("api@v1.2.3",)),
            _deployed("1.2.4", 5, unit="web", env="prod", run_id="13", fixes=("api@v1.2.3",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert [(f.deploy.unit, f.deploy.time) for f in metrics.failures] == [("api", _at(2))]
        assert metrics.rework == 1

    def test_a_fix_naming_a_unit_of_a_folder_fails_only_that_unit(self) -> None:
        api, web = "services/api", "services/web"
        events = [
            _deployed("1.2.0", 2, unit=api, env="prod"),
            _deployed("1.2.0", 2, unit=web, env="prod"),
            _deployed("1.2.1", 5, unit=api, env="prod", run_id="2", fixes=(f"{api}@v1.2.0",)),
            _deployed("1.2.1", 5, unit=web, env="prod", run_id="2", fixes=(f"{api}@v1.2.0",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert [(f.deploy.unit, f.deploy.version) for f in metrics.failures] == [(api, "1.2.0")]

    def test_the_fix_window_ends_at_each_unit_s_own_deploy_plus_the_window(self) -> None:
        events = [
            _deployed("1.2.3", 2, unit="api", env="prod"),
            _event("deployed", "1.2.3", 1, hour=23, unit="web", env="prod"),
            _deployed("1.2.4", 16, unit="api", env="prod", run_id="2", fixes=("api@v1.2.3",)),
            _deployed("1.2.4", 16, unit="web", env="prod", run_id="2", fixes=("web@v1.2.3",)),
        ]

        failures = dora_metrics(events, DECEMBER, WINDOW).failures

        assert [(f.deploy.unit, f.recovered_at) for f in failures] == [("api", _at(16))]

    def test_a_bare_fix_counts_for_the_unit_of_the_deploy_carrying_it(self) -> None:
        events = [
            _deployed("1.2.3", 2, unit="api", env="prod"),
            _deployed("1.2.3", 2, unit="web", env="prod"),
            _deployed("1.2.4", 5, unit="web", env="prod", run_id="2", fixes=("v1.2.3",)),
        ]

        failures = dora_metrics(events, DECEMBER, WINDOW).failures

        assert [(f.deploy.unit, f.recovered_at) for f in failures] == [("web", _at(5))]

    def test_a_single_unit_repo_counts_its_own_unit_name_as_a_bare_fix(self) -> None:
        bare = [_deployed("1.0.0", 2), _deployed("1.0.1", 4, run_id="2", fixes=("v1.0.0",))]
        named = [bare[0], bare[1].model_copy(update={"fixes": ("default@v1.0.0",)})]

        assert dora_metrics(bare, DECEMBER, WINDOW) == dora_metrics(named, DECEMBER, WINDOW)

    def test_rework_compares_with_the_previous_deploy_of_the_same_unit_only(self) -> None:
        events = [
            _deployed("2.0.0", 2, unit="api", env="prod", run_id="11"),
            _event("check-failed", "2.0.0", 2, hour=1, unit="api", env="prod", run_id="11"),
            _deployed("1.0.0", 3, unit="web", env="prod", run_id="12"),
            _deployed("2.0.1", 4, unit="api", env="prod", run_id="13"),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert (metrics.deploys, metrics.rework) == (3, 1)

    def test_a_version_that_broke_two_units_is_two_failures_in_the_total(self) -> None:
        events = [
            _deployed("1.2.3", 2, unit="api", env="prod"),
            _deployed("1.2.3", 2, unit="web", env="prod"),
            _deployed("1.2.4", 4, run_id="2", unit="api", env="prod", fixes=("api@v1.2.3",)),
            _deployed("1.2.4", 4, run_id="2", unit="web", env="prod", fixes=("web@v1.2.3",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW)

        assert (metrics.deploys, len(metrics.failures), metrics.rework) == (4, 2, 2)

    def test_a_pep440_event_and_a_semver_one_of_the_same_run_are_one_deploy(self) -> None:
        events = [_deployed("1.2.3rc1", 2), _deployed("1.2.3-rc.1", 2, hour=1)]

        assert dora_metrics(events, DECEMBER, WINDOW).deploys == 1
        assert list(deploys_per_env(events, DECEMBER)) == [Pair("default", "pypi")]

    def test_a_non_production_env_counts_every_deploy_and_only_its_checks(self) -> None:
        events = [
            _deployed("1.0.0", 2, env="staging", production=False),
            _event("check-failed", "1.0.0", 2, hour=1, env="staging", production=False),
            _deployed(
                "1.1.0-beta.1",
                3,
                run_id="2",
                env="staging",
                production=False,
                event_name="pull_request",
            ),
            _deployed("1.1.0", 4, run_id="3", env="staging", production=False, fixes=("v1.0.0",)),
        ]

        metrics = dora_metrics(events, DECEMBER, WINDOW, production=False)

        assert metrics.deploys == 3
        assert [f.deploy.version for f in metrics.failures] == ["1.0.0"]
        assert metrics.rework == 1


def _two_units() -> list[DeployEvent]:
    return [
        _deployed("1.2.3", 2, unit="web", env="prod", changes=(_change(1),)),
        _deployed("1.2.3", 2, unit="api", env="prod", changes=(_change(1),)),
        _event("check-failed", "1.2.3", 2, hour=1, unit="api", env="prod"),
        _deployed("1.2.4", 3, run_id="2", unit="api", env="prod", changes=(_change(2),)),
        _event("check-passed", "1.2.4", 3, hour=1, run_id="2", unit="api", env="prod"),
        _deployed("1.2.4", 3, run_id="2", unit="web", env="prod", changes=(_change(2),)),
        _deployed(
            "1.3.0-alpha.1",
            4,
            run_id="3",
            unit="api",
            env="prod",
            production=False,
            event_name="pull_request",
        ),
        _deployed(
            "1.3.0-alpha.1",
            4,
            run_id="3",
            unit="api",
            env="staging",
            production=False,
            event_name="pull_request",
        ),
        _event(
            "check-failed",
            "1.3.0-alpha.1",
            4,
            hour=1,
            run_id="3",
            unit="api",
            env="staging",
            production=False,
        ),
        _deployed("1.2.4", 5, run_id="4", unit="api", env="staging", production=False),
    ]


def test_report_with_two_units_shows_a_total_then_each_pair() -> None:
    report = render_report(_two_units(), DECEMBER, WINDOW, NOW)

    assert report == (
        "## Deploy report for 2026-12: Early figures (can change until 2027-01-15)\n"
        "\n"
        "A fix counts against its release only when deployed within 14 days of it.\n"
        "\n"
        "### Repo total (production)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 4 deploys |\n"
        "| Lead time for changes (median) | 1d over 4 changes |\n"
        "| Change fail rate | 25% (1 of 4) |\n"
        "| Failed deployment recovery time (median) | 1d over 1 recovered release |\n"
        "| Rework rate | 25% (1 of 4) |\n"
        "\n"
        "### api / prod (production)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 2 deploys |\n"
        "| Lead time for changes (median) | 1d over 2 changes |\n"
        "| Change fail rate | 50% (1 of 2) |\n"
        "| Failed deployment recovery time (median) | 1d over 1 recovered release |\n"
        "| Rework rate | 50% (1 of 2) |\n"
        "\n"
        "### web / prod (production)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 2 deploys |\n"
        "| Lead time for changes (median) | 1d over 2 changes |\n"
        "| Change fail rate | 0% (0 of 2) |\n"
        "| Failed deployment recovery time (median) | n/a |\n"
        "| Rework rate | 0% (0 of 2) |\n"
        "\n"
        "<details><summary>Non-production envs (1)</summary>\n"
        "\n"
        "### api / staging (not a production env)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 2 deploys |\n"
        "| Lead time for changes (median) | n/a |\n"
        "| Change fail rate | 50% (1 of 2) |\n"
        "| Failed deployment recovery time (median) | 1d over 1 recovered release |\n"
        "| Rework rate | 50% (1 of 2) |\n"
        "\n"
        "</details>\n"
        "\n"
        "### Deploy breakdown\n"
        "\n"
        "| Deploy unit | Env | From default branch | From PRs |\n"
        "| --- | --- | --- | --- |\n"
        "| api | prod | 2 | 1 |\n"
        "| api | staging | 1 | 1 |\n"
        "| web | prod | 2 | 0 |\n"
        "\n"
        "| Source | Deploys |\n"
        "| --- | --- |\n"
        "| github-actions | 7 |\n"
    )


def test_the_report_never_shows_an_event_s_run_url() -> None:
    url = "https://github.com/octo/widgets/actions/runs/1"
    events = [_deployed("1.0.0", 2, run_url=url), _event("check-failed", "1.0.0", 2, run_url=url)]

    assert "actions/runs" not in render_report(events, DECEMBER, WINDOW, NOW)


class TestPrunePaths:
    def test_keeps_an_event_at_its_own_path_kept_long_enough(self) -> None:
        event = _deployed("1.0.0", 3)

        assert prune_paths(_stored_events({storage_path(event): event}), _at(2)) == {}

    def test_deletes_an_event_older_than_the_cutoff(self) -> None:
        event = _deployed("1.0.0", 1)
        path = storage_path(event)

        assert prune_paths(_stored_events({path: event}), _at(2)) == {path: "older than 2026-12-02"}

    def test_deletes_a_file_the_read_left_out_once_older_than_the_cutoff(self) -> None:
        bad, misplaced = "deploys/default/pypi/bad.json", "deploys/pypi/a.json"
        stored = _stored_events(
            {},
            strays={misplaced: MISPLACED, bad: UNREADABLE},
            stray_times={misplaced: _at(1), bad: _at(1, hour=23)},
        )

        assert prune_paths(stored, _at(2)) == {bad: UNREADABLE, misplaced: MISPLACED}

    def test_keeps_a_file_the_read_left_out_younger_than_the_cutoff(self) -> None:
        bad, misplaced = "deploys/default/pypi/bad.json", "deploys/pypi/a.json"
        stored = _stored_events(
            {},
            strays={misplaced: MISPLACED, bad: UNREADABLE},
            stray_times={misplaced: _at(2), bad: _at(3)},
        )

        assert prune_paths(stored, _at(2)) == {}

    def test_keeps_a_file_the_read_left_out_with_no_age(self) -> None:
        stored = _stored_events({}, strays={"deploys/pypi/a.json": UNREADABLE})

        assert prune_paths(stored, _at(2)) == {}

    def test_deletes_an_event_of_an_older_format_whatever_its_age(self) -> None:
        path = "deploys/pypi/a.json"

        assert prune_paths(_stored_events({}, older=(path,)), _at(2)) == {path: OLDER_EVENT}


def _entries(*paths: str) -> dict[str, TreeEntry]:
    return {path: TreeEntry(path, "blob", f"id-{path}") for path in paths}


def _stored_events(
    events: dict[str, DeployEvent],
    strays: dict[str, str] | None = None,
    stray_times: dict[str, datetime] | None = None,
    older: tuple[str, ...] = (),
) -> StoredEvents:
    strays = strays or {}
    return StoredEvents(
        TIP,
        events,
        strays=strays,
        stray_times=stray_times or {},
        older=older,
        entries=_entries(*events, *strays, *older),
    )


def _notes_under(heading: str, events: list[DeployEvent]) -> list[str]:
    report = render_report(events, DECEMBER, WINDOW, NOW)
    table = report.split(f"### {heading} (", 1)[1].split("\n##", 1)[0]
    return [line for line in table.splitlines() if line.startswith("- ")]


LEFT_OUT = "- Left out of lead time: "
UNKNOWN_IN_MONTH = "so the change fail and rework rates may be too low."

ABSENT = "- Release with no deploy stored under its exact version: named by "
MAY_BE_WRONG = "so the change fail rate, recovery time and rework rate may be wrong."
MAY_BE_WRONG_AFTER = (
    "so the change fail rate and recovery time may be wrong if the release deployed in the month."
)


class TestMissingDataNotes:
    def test_a_dirty_deploy_notes_its_unknown_fixes(self) -> None:
        events = [_deployed("1.0.0", 2), _deployed("1.0.1", 4, run_id="2", dirty=True)]

        assert _notes_under("default / pypi", events) == [
            f"{LEFT_OUT}1 dirty deploy, from a tree with uncommitted changes.",
            f"- Fixes unknown: 1 dirty deploy, {UNKNOWN_IN_MONTH}",
        ]

    def test_a_dirty_deploy_of_a_non_production_table_notes_only_lead_time(self) -> None:
        events = [_deployed("1.0.0", 2, env="staging", production=False, dirty=True)]

        assert _notes_under("default / staging", events) == [
            f"{LEFT_OUT}1 dirty deploy, from a tree with uncommitted changes."
        ]

    @pytest.mark.parametrize("unknown", [{"dirty": True}, {"lead_time_source": "none"}])
    def test_a_deploy_after_the_month_with_unknown_fixes_is_noted(
        self, unknown: dict[str, Any]
    ) -> None:
        events = [
            _deployed("1.0.0", 25),
            _deployed("1.0.1", 26, run_id="2"),
            _event("deployed", "1.0.2", 30, run_id="3", time=_january(4), **unknown),
            _event("deployed", "1.0.3", 30, run_id="4", time=_january(5), **unknown),
        ]

        assert _notes_under("default / pypi", events) == [
            "- Fixes unknown: 2 deploys after the month, so the change fail rate may be too low."
        ]

    @pytest.mark.parametrize(
        "after",
        [
            pytest.param({"time": _january(9)}, id="past the fix window of every release"),
            pytest.param({"unit": "api"}, id="another unit"),
            pytest.param({"env": "prod"}, id="another env"),
            pytest.param({"from_pull_request": True}, id="from a pull request"),
            pytest.param({"production": False}, id="not a release"),
            pytest.param({"lead_time_source": "git"}, id="fixes known"),
        ],
    )
    def test_a_deploy_after_the_month_that_can_fail_no_release_is_not_noted(
        self, after: dict[str, Any]
    ) -> None:
        late: dict[str, Any] = {
            "run_id": "2",
            "time": _january(4),
            "lead_time_source": "none",
        } | after
        events = [_deployed("1.0.0", 25), _event("deployed", "1.0.1", 30, **late)]

        assert _notes_under("default / pypi", events) == []

    def test_the_repo_total_notes_what_its_own_figures_lack(self) -> None:
        events = [
            _deployed("1.0.0", 20, unit="api"),
            _event("check-failed", "1.0.0", 20, hour=1, unit="api"),
            _deployed("1.0.0", 20, unit="web", lead_time_source="none"),
            _deployed("1.0.1", 21, unit="web", run_id="2", dirty=True),
            _event("deployed", "1.0.2", 30, unit="web", run_id="3", time=_january(2), dirty=True),
        ]

        gaps = [
            f"{LEFT_OUT}1 deploy with `lead_time_source: none`.",
            f"- Fixes unknown: 1 deploy with `lead_time_source: none`, {UNKNOWN_IN_MONTH}",
            f"{LEFT_OUT}1 dirty deploy, from a tree with uncommitted changes.",
            f"- Fixes unknown: 1 dirty deploy, {UNKNOWN_IN_MONTH}",
            "- Fixes unknown: 1 deploy after the month, so the change fail rate may be too low.",
        ]
        assert _notes_under("Repo total", events) == gaps
        assert _notes_under("web / pypi", events) == gaps
        assert _notes_under("api / pypi", events) == ["- Not recovered yet: 1.0.0."]

    def test_fixes_and_checks_of_a_release_with_no_stored_deploy_are_noted(self) -> None:
        events = [
            _deployed("1.1.0", 5, fixes=("v1.0.0", "v1.0.1")),
            _deployed("1.1.1", 6, run_id="2", fixes=("v1.1.0",)),
            _event("check-passed", "1.1.1", 6, hour=1, run_id="2"),
            _event("check-failed", "1.0.9", 7, run_id="3"),
        ]

        assert _notes_under("default / pypi", events) == [
            f"{ABSENT}2 fixes and 1 check, {MAY_BE_WRONG}"
        ]

    def test_a_fix_after_the_month_of_a_release_with_no_stored_deploy_is_noted(self) -> None:
        fix: dict[str, Any] = {"run_id": "2", "fixes": ("v1.0.1",)}
        events = [
            _deployed("1.0.0", 2),
            _event("deployed", "1.0.2", 30, time=_january(14), **fix),
            _event("deployed", "1.0.3", 30, time=_january(16), **fix),
        ]

        assert _notes_under("default / pypi", events) == [
            f"{ABSENT}1 fix after the month, {MAY_BE_WRONG_AFTER}"
        ]

    def test_a_check_after_the_month_of_a_release_with_no_stored_deploy_is_noted(self) -> None:
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "1.0.1", 30, time=_january(1)),
            _event("check-passed", "1.0.1", 30, time=_january(14)),
            _event("check-passed", "1.0.1", 30, time=_january(15)),
        ]

        assert _notes_under("default / pypi", events) == [
            f"{ABSENT}2 checks after the month, {MAY_BE_WRONG_AFTER}"
        ]

    def test_an_absent_release_named_in_and_after_the_month_gets_a_note_for_each(self) -> None:
        events = [
            _deployed("1.1.0", 5, fixes=("v1.0.0",)),
            _event("check-failed", "1.0.9", 30, time=_january(3)),
        ]

        assert _notes_under("default / pypi", events) == [
            f"{ABSENT}1 fix, {MAY_BE_WRONG}",
            f"{ABSENT}1 check after the month, {MAY_BE_WRONG_AFTER}",
        ]

    def test_a_fix_of_a_release_stored_only_with_build_metadata_is_noted(self) -> None:
        events = [_deployed("1.0.0+b1", 2), _deployed("1.0.1", 3, run_id="2", fixes=("v1.0.0",))]

        assert _notes_under("default / pypi", events) == [f"{ABSENT}1 fix, {MAY_BE_WRONG}"]

    def test_a_fix_of_another_unit_or_before_the_month_is_not_noted(self) -> None:
        events = [
            _deployed("0.9.0", 20, month=11, fixes=("v0.8.0",)),
            _event("check-failed", "0.8.0", 21, month=11),
            _deployed("1.0.0", 2, run_id="2", fixes=("api@v3.0.0",)),
        ]

        assert _notes_under("default / pypi", events) == []

    def test_a_non_production_table_notes_only_the_checks_of_an_absent_release(self) -> None:
        staging: dict[str, Any] = {"env": "staging", "production": False}
        events = [
            _deployed("1.1.0", 5, fixes=("v1.0.0",), **staging),
            _event("check-failed", "1.0.0", 5, run_id="2", **staging),
        ]

        assert _notes_under("default / staging", events) == [f"{ABSENT}1 check, {MAY_BE_WRONG}"]

    def test_a_fix_window_runs_from_the_first_deploy_of_a_version(self) -> None:
        events = [
            _deployed("1.0.0", 10),
            _deployed("1.0.0", 30, run_id="2"),
            _event("deployed", "1.0.1", 30, run_id="3", time=_january(4), lead_time_source="none"),
        ]

        assert _notes_under("default / pypi", events) == []


MISSING_THERE = "so the report may be missing a deploy of the month there."


class TestAbsentReleasesOutsideTheTables:
    def test_a_unit_and_env_with_no_deploy_in_the_month_is_noted_once_per_report(self) -> None:
        prod: dict[str, Any] = {"unit": "web", "env": "prod"}
        events = [
            _deployed("1.0.0", 2),
            _event("check-failed", "0.9.0", 3),
            _event("check-failed", "2.0.0", 4, **prod),
            _event("check-passed", "2.0.0", 30, time=_january(3), **prod),
            _event("deployed", "2.0.1", 30, time=_january(4), fixes=("v2.0.0",), **prod),
            _event("check-failed", "2.0.0", 4, unit="web", env="staging", production=False),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert (
            "within 14 days of it.\n"
            "\n"
            f"{ABSENT}1 fix and 3 checks in web / prod, web / staging, {MISSING_THERE}\n"
            "\n"
            "### default / pypi (production)\n"
        ) in report
        assert report.count(ABSENT) == 2
        assert _notes_under("default / pypi", events) == [f"{ABSENT}1 check, {MAY_BE_WRONG}"]

    def test_a_month_with_no_deploy_at_all_still_notes_them(self) -> None:
        report = render_report(
            [_event("check-failed", "1.0.0", 4)], DECEMBER, WINDOW, datetime(2027, 3, 1, tzinfo=UTC)
        )

        assert report == (
            "## Deploy report for 2026-12: Final figures\n"
            "\n"
            "No deploys in this month.\n"
            "\n"
            f"{ABSENT}1 check in default / pypi, {MISSING_THERE}\n"
        )

    def test_a_fix_after_a_month_of_only_pull_request_pre_releases_is_noted(self) -> None:
        events = [
            _deployed("1.1.0-rc.1", 5, production=False, event_name="pull_request"),
            _event("deployed", "1.1.0", 30, time=_january(3), run_id="2", fixes=("v1.0.0",)),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert _notes_under("default / pypi", events) == []
        assert f"\n{ABSENT}1 fix in default / pypi, {MISSING_THERE}\n" in report

    def test_what_a_production_table_leaves_out_is_noted_at_the_top(self) -> None:
        events = [
            _deployed("1.1.0", 5, unit="api", fixes=("v1.0.0",)),
            _event("check-failed", "1.2.0-rc.1", 6, unit="api", production=False),
            _deployed("2.0.0", 5, unit="web"),
        ]

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert f"\n{ABSENT}1 check in api / pypi, {MISSING_THERE}\n" in report
        assert report.count(ABSENT) == 3
        assert _notes_under("Repo total", events) == [f"{ABSENT}1 fix, {MAY_BE_WRONG}"]
        assert _notes_under("api / pypi", events) == [f"{ABSENT}1 fix, {MAY_BE_WRONG}"]
        assert _notes_under("web / pypi", events) == []

    @pytest.mark.parametrize(
        "month",
        [
            pytest.param([_deployed("1.1.0", 10, run_id="7")], id="released"),
            pytest.param(
                [_deployed("1.1.0-rc.1", 10, run_id="7", production=False)], id="pre-release-only"
            ),
            pytest.param([], id="no-deploy"),
        ],
    )
    @pytest.mark.parametrize(
        ("release_at", "named_at"),
        [
            pytest.param(_at(2), _at(20), id="in-month"),
            pytest.param(_at(28), _january(5), id="in-window-after"),
            pytest.param(_at(25, 11), _at(5), id="earlier-release-in-month"),
            pytest.param(_at(25, 11), _january(5), id="earlier-release-in-window-after"),
        ],
    )
    @pytest.mark.parametrize(
        ("suffix", "gaps"),
        [
            pytest.param("", 0, id="stored-exact"),
            pytest.param("+b1", 1, id="stored-other-build"),
            pytest.param(None, 1, id="not-stored"),
        ],
    )
    @pytest.mark.parametrize("named_by", ["fix", "check", "pre-release check"])
    def test_every_gap_is_named_exactly_once(
        self,
        month: list[DeployEvent],
        release_at: datetime,
        named_at: datetime,
        suffix: str | None,
        gaps: int,
        named_by: str,
    ) -> None:
        production = named_by != "pre-release check"
        version = "1.0.0" if production else "1.0.0-rc.1"
        naming: dict[str, Any] = {"time": named_at, "production": production, "run_id": "2"}
        events = [*month]
        if suffix is not None:
            stored: dict[str, Any] = {"time": release_at, "production": production}
            events.append(_deployed(version + suffix, 1, **stored))
        if named_by == "fix":
            events.append(_deployed("1.0.1", 1, fixes=("v1.0.0",), **naming))
        else:
            events.append(_event("check-failed", version, 1, **naming))

        report = render_report(events, DECEMBER, WINDOW, NOW)

        assert report.count(ABSENT) == gaps
        assert report.count(f"{ABSENT}1 {named_by.split()[-1]}") == gaps

    def test_a_check_of_a_stored_release_or_outside_the_fix_window_is_not_noted(self) -> None:
        events = [
            _deployed("1.0.0", 20, month=11),
            _event("check-passed", "1.0.0", 4),
            _event("check-failed", "0.9.0", 30, month=11),
            _event("check-failed", "0.9.0", 30, time=_january(15)),
        ]

        assert ABSENT not in render_report(events, DECEMBER, WINDOW, NOW)


def test_report_renders_every_metric_and_note() -> None:
    untimed = Change(pr=2, first_commit_time=None, source="pull-request")
    late = Change(pr=3, first_commit_time=_at(6) - timedelta(minutes=90), source="merge")
    events = [
        _deployed("1.0.0", 2, changes=(_change(1), untimed)),
        _event("check-failed", "1.0.0", 2),
        _deployed("1.0.1", 4, fixes=("v1.0.0",), lead_time_source="none"),
        _event("check-passed", "1.0.1", 4, hour=1),
        _deployed("1.0.2", 6, changes=(late,)),
        _event("check-failed", "1.0.2", 6),
        _deployed("2.0.0b1", 7, env="test-pypi", production=False, event_name="pull_request"),
    ]

    report = render_report(events, DECEMBER, WINDOW, NOW)

    assert report == (
        "## Deploy report for 2026-12: Early figures (can change until 2027-01-15)\n"
        "\n"
        "A fix counts against its release only when deployed within 14 days of it.\n"
        "\n"
        "### default / pypi (production)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 3 deploys |\n"
        "| Lead time for changes (median) | 12h 45m over 2 changes |\n"
        "| Change fail rate | 67% (2 of 3) |\n"
        "| Failed deployment recovery time (median) | 2d over 1 recovered release |\n"
        "| Rework rate | 33% (1 of 3) |\n"
        "\n"
        "- Left out of lead time: 1 deploy with `lead_time_source: none`.\n"
        "- Fixes unknown: 1 deploy with `lead_time_source: none`, "
        "so the change fail and rework rates may be too low.\n"
        "- Left out of lead time: 1 change with no first-commit time.\n"
        "- Not recovered yet: 1.0.2.\n"
        "\n"
        "<details><summary>Non-production envs (1)</summary>\n"
        "\n"
        "### default / test-pypi (no release recorded)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 1 deploy |\n"
        "| Lead time for changes (median) | n/a |\n"
        "| Change fail rate | 0% (0 of 1) |\n"
        "| Failed deployment recovery time (median) | n/a |\n"
        "| Rework rate | 0% (0 of 1) |\n"
        "\n"
        "</details>\n"
        "\n"
        "### Deploy breakdown\n"
        "\n"
        "| Env | From default branch | From PRs |\n"
        "| --- | --- | --- |\n"
        "| pypi | 3 | 0 |\n"
        "| test-pypi | 0 | 1 |\n"
        "\n"
        "| Source | Deploys |\n"
        "| --- | --- |\n"
        "| github-actions | 4 |\n"
    )


def test_a_non_production_table_shows_lead_time_of_its_deploys_from_the_default_branch() -> None:
    staging: dict[str, Any] = {"env": "staging", "production": False}
    events = [
        _deployed("1.0.0", 3, run_id="1", changes=(_change(1),), **staging),
        _deployed("1.0.1", 5, run_id="2", changes=(_change(4),), **staging),
        # recorded before non-production deploys read their changes
        _deployed("0.9.0", 2, run_id="3", lead_time_source="none", **staging),
        _deployed(
            "1.1.0-alpha.1",
            6,
            run_id="4",
            lead_time_source="none",
            from_pull_request=True,
            **staging,
        ),
    ]

    report = render_report(events, DECEMBER, WINDOW, NOW)

    assert report.split("<details>", 1)[1].split("</details>", 1)[0] == (
        "<summary>Non-production envs (1)</summary>\n"
        "\n"
        "### default / staging (not a production env)\n"
        "\n"
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Deployment frequency | 4 deploys |\n"
        "| Lead time for changes (median) | 1d 12h over 2 changes |\n"
        "| Change fail rate | 0% (0 of 4) |\n"
        "| Failed deployment recovery time (median) | n/a |\n"
        "| Rework rate | 0% (0 of 4) |\n"
        "\n"
        "- Left out of lead time: 1 deploy with `lead_time_source: none`.\n"
        "\n"
    )


def test_report_counts_deploys_by_source_and_lists_only_sources_seen() -> None:
    events = [
        # recorded before source existed, when only GitHub Actions recorded
        _deployed("1.0.0", 2, run_id="1"),
        _deployed("1.0.1", 3, run_id="2", source="github-actions"),
        _deployed("1.0.2", 4, run_id="3", source="local", env="staging", production=False),
        _deployed("1.0.2", 5, run_id="4", source="local"),
        _event("check-passed", "1.0.2", 5, run_id="5", source="ci"),
        _deployed("0.9.0", 2, month=11, run_id="6", source="ci"),
    ]

    report = render_report(events, DECEMBER, WINDOW, NOW)

    assert report.endswith(
        "| staging | 1 | 0 |\n"
        "\n"
        "| Source | Deploys |\n"
        "| --- | --- |\n"
        "| github-actions | 2 |\n"
        "| local | 2 |\n"
    )


def test_report_with_no_events_says_so() -> None:
    report = render_report([], DECEMBER, WINDOW, NOW)

    assert report == (
        "## Deploy report for 2026-12: Early figures (can change until 2027-01-15)\n"
        "\n"
        "No deploys in this month.\n"
    )


@pytest.mark.parametrize(
    ("now", "window_days", "expected"),
    [
        (datetime(2026, 12, 1, 6, tzinfo=UTC), 14, "Early figures (can change until 2026-12-15)"),
        (
            datetime(2026, 12, 14, 23, 59, tzinfo=UTC),
            14,
            "Early figures (can change until 2026-12-15)",
        ),
        (datetime(2026, 12, 15, tzinfo=UTC), 14, "Final figures"),
        (datetime(2026, 12, 15, 6, tzinfo=UTC), 14, "Final figures"),
        (datetime(2026, 12, 15, 6, tzinfo=UTC), 20, "Early figures (can change until 2026-12-21)"),
        (datetime(2026, 12, 21, tzinfo=UTC), 20, "Final figures"),
        (datetime(2027, 6, 1, tzinfo=UTC), 14, "Final figures"),
    ],
)
def test_figures_are_final_once_the_fix_window_after_the_month_has_passed(
    now: datetime, window_days: int, expected: str
) -> None:
    november = month_period("2026-11", now)

    assert build_report([], november, timedelta(days=window_days), now).figures == expected
    assert render_report([], november, timedelta(days=window_days), now).startswith(
        f"## Deploy report for 2026-11: {expected}\n"
    )


ROOT = "a" * 40


class FakeGit:
    def __init__(
        self,
        files: dict[str, str] | None,
        gitlinks: tuple[str, ...] = (),
        lost: str | None = None,
        log: str = "",
        cut: bool = False,
    ) -> None:
        self.files = files
        self.gitlinks = gitlinks
        self.lost = lost
        self.log = log
        self.cut = cut
        self.commands: list[tuple[str, ...]] = []

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        args = tuple(without_git_options(cmd)[1:])
        self.commands.append(args)
        out, code = "", 0
        if args[0] == "ls-remote":
            out, code = (f"{TIP}\trefs/heads/{BRANCH}\n", 0) if self.files is not None else ("", 2)
        elif args[0] == "rev-list":
            out = f"{ROOT}\n"
        elif args == ("cat-file", "commit", ROOT):
            parent = f"parent {TIP}\n" if self.cut else ""
            out = f"tree {TIP}\n{parent}author a\n\nevents\n\nparent of all\n"
        elif args[0] == "rev-parse":
            out = TIP
        elif args[0] == "log":
            out = self.log
        elif args[0] == "ls-tree":
            blobs = [f"100644 blob id-{path}\t{path}\0" for path in self.files or {}]
            links = [f"160000 commit {'c' * 40}\t{path}\0" for path in self.gitlinks]
            out = "".join([*blobs, *links])
        elif args[0] == "cat-file":
            path = args[-1].removeprefix("id-")
            out, code = ((self.files or {})[path], 0) if path != self.lost else ("", 128)
        if code and kwargs.get("check", True):
            raise subprocess.CalledProcessError(code, cmd)
        return captured(cmd, code, out)


def _read(
    files: dict[str, str] | None,
    gitlinks: tuple[str, ...] = (),
    lost: str | None = None,
    log: str = "",
    cut: bool = False,
) -> tuple[StoredEvents, FakeGit]:
    git = FakeGit(files, gitlinks, lost, log, cut)
    ctx = context()
    with patch.object(type(ctx), "run", lambda _self, cmd, **kw: git.run(cmd, **kw)):
        return read_stored_events(ctx, BRANCH), git


def test_read_stored_events_reads_every_file_under_deploys() -> None:
    event = _deployed("1.0.0", 2)
    path = storage_path(event)
    stored, git = _read({path: event.to_json(), "deploys/pypi/b.json": "{"})

    assert stored.tip == TIP
    assert stored.events == {path: event}
    assert stored.strays == {"deploys/pypi/b.json": UNREADABLE}
    assert stored.entries[path] == TreeEntry(path, "blob", f"id-{path}")
    assert stored.warnings[0].startswith("skipped the unreadable deploy event deploys/pypi/b.json")
    assert ("ls-tree", "-r", "-z", "--full-tree", TIP, "--", "deploys/") in git.commands
    assert ("cat-file", "blob", f"id-{path}") in git.commands


@pytest.mark.parametrize(
    "path",
    [
        "deploys/npm/20261203T000000Z-1.0.0-deployed-1.json",
        "deploys/pypi/20261203T000000Z-1.0.1-deployed-1.json",
        "deploys/api/pypi/20261203T000000Z-1.0.0-deployed-1.json",
        "deploys/default/npm/20261203T000000Z-1.0.0-deployed-1.json",
        "deploys/default/pypi/20261203T000000Z-1.0.1-deployed-1.json",
        "deploys/default/pypi/event.json",
    ],
)
def test_read_stored_events_leaves_out_an_event_not_at_its_canonical_path(path: str) -> None:
    event = _deployed("1.0.0", 3)

    stored, _ = _read({path: event.to_json()})

    assert (stored.events, stored.strays) == ({}, {path: MISPLACED})
    assert stored.warnings == (f"skipped {path}: its content belongs at {storage_path(event)}",)


OLD_LAYOUT = "deploys/pypi/20261203T000000Z-1.0.0-deployed-1.json"


def test_read_stored_events_skips_events_of_an_older_format_in_one_warning() -> None:
    event = _deployed("1.0.0", 3)
    files = {
        OLD_LAYOUT: older_format(event.to_json()),
        "deploys/pypi/b.json": older_format(event.to_json(), schema=0),
        "deploys/default/pypi/c.json": older_format(event.to_json(), schema=0, unit="default"),
        storage_path(event): event.to_json(),
    }

    stored, git = _read(files)

    assert (stored.events, stored.strays) == ({storage_path(event): event}, {})
    assert stored.older == tuple(files)[:3]
    assert stored.warnings == (
        "skipped 3 deploy events of an older format this bake no longer reads",
    )
    assert not [args for args in git.commands if args[0] == "log"]


def test_read_stored_events_leaves_out_an_event_with_a_unit_in_the_old_layout() -> None:
    event = _deployed("1.0.0", 3)

    stored, _ = _read({OLD_LAYOUT: event.to_json()})

    assert (stored.events, stored.strays, stored.older) == ({}, {OLD_LAYOUT: MISPLACED}, ())


def test_read_stored_events_never_takes_a_truncated_file_for_an_older_event() -> None:
    text = older_format(_deployed("1.0.0", 3).to_json())

    stored, _ = _read({OLD_LAYOUT: text[:-1]})

    assert (stored.strays, stored.older) == ({OLD_LAYOUT: UNREADABLE}, ())
    assert prune_paths(stored, _at(9)) == {}


def test_read_stored_events_leaves_out_an_entry_that_is_not_a_file() -> None:
    event = _deployed("1.0.0", 2)
    stored, git = _read({storage_path(event): event.to_json()}, gitlinks=("deploys/sub",))

    assert stored.events == {storage_path(event): event}
    assert stored.strays == {"deploys/sub": UNREADABLE}
    assert stored.warnings == ("skipped deploys/sub, a commit entry, not a deploy event",)
    assert not [args for args in git.commands if args[-1] == "c" * 40]


def test_read_stored_events_stops_when_git_cannot_read_a_blob() -> None:
    event = _deployed("1.0.0", 2)

    with pytest.raises(subprocess.CalledProcessError):
        _read({storage_path(event): event.to_json()}, lost=storage_path(event))


@pytest.mark.parametrize(
    "text",
    [
        json.dumps({"schema": 1, "env": 3}),
        json.dumps({"schema": 0}),
        json.dumps({"env": 3}),
        "[]",
        '{"schema": 1, "kind": ',
    ],
)
def test_read_stored_events_reads_a_bad_file_of_no_newer_schema_as_unreadable(text: str) -> None:
    stored, _ = _read({"deploys/pypi/a.json": text})

    assert (stored.events, stored.strays) == ({}, {"deploys/pypi/a.json": UNREADABLE})


@pytest.mark.parametrize(
    ("text", "schema"),
    [
        ('{"schema": 2.0}', "2.0"),
        ('{"schema": 1.0}', "1.0"),
        ('{"schema": "2"}', '"2"'),
        ('{"schema": true}', "true"),
        ('{"schema": null}', "null"),
        ('{"schema": [2]}', "[2]"),
        ('{"schema": "2", "kind": ', '"2"'),
        ('{"schema": ', "?"),
        pytest.param('{"schema": [' + "1" * 5000 + "]}", "?", id="long-int-in-a-list"),
    ],
)
def test_read_stored_events_skips_a_schema_it_cannot_read_as_newer(text: str, schema: str) -> None:
    stored, _ = _read({"deploys/pypi/new.json": text})

    assert (stored.events, stored.strays) == ({}, {})
    assert stored.warnings == (
        f"skipped deploys/pypi/new.json, of schema {schema}, newer than the 1 this bake reads: "
        "a newer bake reads it, and --prune leaves it",
    )


def test_read_stored_events_skips_a_deeply_nested_schema() -> None:
    # at this depth Python 3.15 parses the file but cannot render its schema
    nested = "[" * 60_000 + "]" * 60_000
    stored, _ = _read({"deploys/pypi/deep.json": f'{{"schema": {nested}}}'})

    assert (stored.events, stored.strays) == ({}, {})
    assert len(stored.warnings) == 1
    assert stored.warnings[0].startswith("skipped deploys/pypi/deep.json, of schema ")


@pytest.mark.parametrize(
    "newer",
    [
        json.dumps({"schema": 99, "pad": "x" * 70_000}),
        "\ufeff" + json.dumps({"schema": 99}),
        '{"schema": 99, "n": ' + "1" * 5000 + "}",
        '{"schema": 99, "kind": ',
    ],
    ids=["large", "bom", "long-int", "broken"],
)
@pytest.mark.parametrize(
    "text", ["[]", "[" * 100_000, json.dumps({"schema": 99, "pad": "x" * 70_000})]
)
def test_read_stored_events_skips_a_newer_schema_whatever_it_holds(newer: str, text: str) -> None:
    stored, _ = _read({"deploys/pypi/new.json": newer, "deploys/pypi/other.json": text})

    assert "deploys/pypi/new.json" not in (*stored.events, *stored.strays)
    assert stored.warnings[0] == (
        "skipped deploys/pypi/new.json, of schema 99, newer than the 1 this bake reads: "
        "a newer bake reads it, and --prune leaves it"
    )


class TestStrayTimes:
    @pytest.mark.parametrize("year", [1970, 2999])
    def test_ignore_the_content_time_and_the_name_s_stamp(self, year: int) -> None:
        path = f"deploys/pypi/{year}0101T000000Z-x.json"
        files = {path: json.dumps({"time": f"{year}-01-01T00:00:00Z"})}

        known, _ = _read(files, log=f"commit {int(_at(9).timestamp())}\0\n{path}\0")
        unknown, _ = _read(files)

        assert (known.stray_times, unknown.stray_times) == ({path: _at(9)}, {})

    def test_come_from_the_commit_that_added_the_file_last(self) -> None:
        bad, other = "deploys/pypi/20261399T000000Z-x.json", "deploys/pypi/other.json"
        log = (
            f"commit {int(_at(9).timestamp())}\0\n{bad}\0{other}\0"
            f"commit {int(_at(4).timestamp())}\0\n{bad}\0deploys/gone.json\0"
        )

        stored, git = _read({bad: "{", other: "{"}, gitlinks=("deploys/sub",), log=log)

        assert stored.stray_times == {bad: _at(9), other: _at(9)}
        assert (
            "log",
            "-z",
            "--root",
            "--no-show-signature",
            "--full-history",
            "--diff-merges=separate",
            "--no-renames",
            "--no-relative",
            "--diff-filter=A",
            "--format=commit %ct",
            "--name-only",
            TIP,
            "--",
            ":(top,literal)deploys/",
        ) in git.commands

    def test_are_unknown_when_the_branch_s_own_history_is_cut(self) -> None:
        log = f"commit {int(_at(1).timestamp())}\0\ndeploys/pypi/a.json\0"

        stored, git = _read({"deploys/pypi/a.json": "{"}, log=log, cut=True)

        assert stored.stray_times == {}
        assert not [args for args in git.commands if args[0] == "log"]


def test_read_stored_events_warns_about_a_deploy_with_no_run() -> None:
    deploy = _deployed(None, 2, run_id="")
    check = _event("check-passed", None, 2, run_id="")
    stored, _ = _read(
        {storage_path(deploy): deploy.to_json(), storage_path(check): check.to_json()}
    )

    assert stored.events == {storage_path(deploy): deploy, storage_path(check): check}
    assert stored.warnings == (
        f"the deploy {storage_path(deploy)} has no run_id, so it is counted on its own",
    )


def test_read_stored_events_without_the_branch_reads_nothing() -> None:
    stored, git = _read(None)

    assert stored == StoredEvents(tip=None, events={})
    assert [args[0] for args in git.commands] == ["ls-remote"]


OLD_EVENT = _deployed("0.9.0", 1, month=1)
NEW_EVENT = _deployed("1.0.0", 2)
OLD = storage_path(OLD_EVENT)
NEW = storage_path(NEW_EVENT)
MOVED = "deploys/default/pypi/event.json"
BAD = "deploys/default/pypi/bad.json"
ENTRIES = _entries(OLD, NEW, MOVED, BAD)


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[MagicMock]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    stored = StoredEvents(
        TIP,
        {OLD: OLD_EVENT, NEW: NEW_EVENT},
        ("skipped the unreadable deploy event x",),
        strays={BAD: UNREADABLE, MOVED: MISPLACED},
        entries=ENTRIES,
        stray_times=dict.fromkeys([BAD, MOVED], OLD_EVENT.time),
    )
    with (
        patch.object(space_module, "read_stored_events", return_value=stored) as read,
        patch.object(space_module, "datetime") as clock,
    ):
        clock.now.return_value = datetime(2027, 1, 5, tzinfo=UTC)
        yield read


@pytest.fixture
def write() -> Generator[MagicMock]:
    with patch.object(space_module, "write_data_branch") as write:
        write.return_value = DataBranchWrite("c" * 40, (), (OLD, BAD, MOVED))
        yield write


def _report(
    *,
    dry_run: bool = False,
    month: str | None = None,
    prune: bool = False,
    output_format: ReportFormat = "pretty",
) -> None:
    with context(dry_run=dry_run):
        RootDeployEventsSpace().deploy_report(month=month, prune=prune, output_format=output_format)


PRETTY_TITLE = "= Deploy report 2026-12: Early figures (can change until 2027-01-15) =\n"
PRETTY_PRUNED = (
    f"  {OLD:<{len(OLD)}}  older than 2026-07-06\n"
    f"  {BAD:<{len(OLD)}}  not a readable deploy event\n"
    f"  {MOVED:<{len(OLD)}}  not at the path its content gives\n"
    f"{'=' * 70}\n"
)


PRUNED = (
    f"- `{OLD}`: older than 2026-07-06\n"
    f"- `{BAD}`: not a readable deploy event\n"
    f"- `{MOVED}`: not at the path its content gives\n"
)


def test_command_without_prune_reports_and_writes_nothing(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    _report()

    out, err = capsys.readouterr()
    write.assert_not_called()
    assert out.startswith(PRETTY_TITLE)
    assert "  Deployment frequency                      1 deploy\n" in out
    assert "Pruned" not in out
    assert "skipped the unreadable deploy event x" in strip_ansi(err)
    assert stored.call_args.args[1] == "bake-data"


def test_prune_deletes_the_cleanup_set_in_one_write_and_lists_each_path(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = stored

    _report(prune=True)

    out, err = capsys.readouterr()
    write.assert_called_once()
    kwargs = write.call_args.kwargs
    delete = kwargs["delete"]
    assert [path for path, entry in ENTRIES.items() if delete(entry)] == [OLD, MOVED, BAD]
    assert not delete(ENTRIES[OLD]._replace(object_id="another blob at the same path"))
    assert kwargs["message"]((), [OLD, BAD]) == "chore(deploy-events): prune 2 files from deploys/"
    assert out.endswith(
        "======================= Pruned from bake-data ========================\n"
        f"Deleted 3 files under deploys/ in cccccccccccc:\n{PRETTY_PRUNED}"
    )
    assert "Deleted 3 files under deploys/ from bake-data" in strip_ansi(err)


def test_prune_writes_its_list_to_the_step_summary_when_set(
    stored: MagicMock,
    write: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _ = stored
    summary = tmp_path / "summary.md"
    summary.write_text("earlier\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(RootDeployEventsSpace, "_get_ci_context", lambda _: GitHubActionsContext())

    _report(month="2026-11", prune=True)

    assert write.call_args.kwargs["identity"].name == "github-actions[bot]"
    text = summary.read_text()
    assert text.startswith("earlier\n## Deploy report for 2026-11: Final figures\n")
    assert text.endswith(PRUNED)
    out = capsys.readouterr().out
    assert "Deploy report 2026-11: Final figures" in out
    assert out.endswith(PRETTY_PRUNED)


def test_a_dry_run_prune_lists_what_it_would_delete_and_deletes_nothing(
    stored: MagicMock,
    write: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _ = stored
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    _report(dry_run=True, prune=True)

    write.assert_not_called()
    out = capsys.readouterr().out
    assert out.startswith(PRETTY_TITLE)
    assert out.endswith(f"Would delete 3 files under deploys/:\n{PRETTY_PRUNED}")
    assert not summary.exists()


@pytest.mark.parametrize("dry_run", [False, True])
def test_markdown_format_prints_the_report_and_pruned_list_as_markdown(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str], dry_run: bool
) -> None:
    _ = stored, write

    _report(dry_run=dry_run, prune=True, output_format="markdown")

    out = capsys.readouterr().out
    title = "## Deploy report for 2026-12: Early figures (can change until 2027-01-15)\n"
    assert out.startswith(title)
    assert "| Deployment frequency | 1 deploy |" in out
    head = "Would delete 3 files under `deploys/`:" if dry_run else "Deleted 3 files"
    assert f"\n### Pruned from `bake-data`\n\n{head}" in out
    assert out.endswith(PRUNED)


def test_a_pruned_name_renders_its_control_characters_as_visible_escapes() -> None:
    doomed = {"deploys/x\x1b[2J\n::stop-commands::t\n.json": "misplaced"}

    rendered = render_pruned("bake-data", doomed, None, done=False)

    assert rendered.endswith("- `deploys/x\\x1b[2J\\n::stop-commands::t\\n.json`: misplaced\n")


def test_prune_with_nothing_to_delete_pushes_nothing(stored: MagicMock, write: MagicMock) -> None:
    stored.return_value = StoredEvents(TIP, {NEW: NEW_EVENT})

    _report(prune=True)

    write.assert_not_called()


def test_prune_lists_only_the_files_its_write_removed(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = stored
    # another session rewrote OLD into a valid event between the scan and the write
    write.return_value = DataBranchWrite("c" * 40, (), (BAD, MOVED))

    _report(prune=True)

    out, err = capsys.readouterr()
    assert out.endswith(
        "Deleted 2 files under deploys/ in cccccccccccc:\n"
        f"  {BAD:<{len(MOVED)}}  not a readable deploy event\n"
        f"  {MOVED:<{len(MOVED)}}  not at the path its content gives\n"
        f"{'=' * 70}\n"
    )
    assert "Deleted 2 files under deploys/ from bake-data" in strip_ansi(err)


def test_prune_says_so_when_the_branch_no_longer_held_the_files(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = stored
    write.return_value = DataBranchWrite(None, ())

    _report(prune=True)

    out, err = capsys.readouterr()
    assert out.endswith(
        " Pruned from bake-data ========================\n"
        f"Nothing to delete: the branch no longer held these files.\n{'=' * 70}\n"
    )
    assert "Deleted" not in strip_ansi(err)


def test_a_prune_the_branch_refuses_fails_with_one_error_after_the_report(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = stored
    write.side_effect = DataBranchError("bake-data", "git could not sign the commit", hint=False)

    with pytest.raises(typer.Exit) as exited:
        _report(prune=True)

    out, err = capsys.readouterr()
    assert exited.value.exit_code == 1
    assert out.startswith(PRETTY_TITLE)
    assert "Pruned" not in out
    assert (
        strip_ansi(err).count(
            "Could not write to branch 'bake-data': git could not sign the commit"
        )
        == 1
    )


@pytest.mark.parametrize("prune", [False, True])
def test_an_absent_branch_reports_no_deploys_and_pushes_nothing(
    stored: MagicMock, write: MagicMock, capsys: pytest.CaptureFixture[str], prune: bool
) -> None:
    stored.return_value = StoredEvents(None, {})

    _report(prune=prune)

    write.assert_not_called()
    assert "No deploys in this month." in capsys.readouterr().out


def test_a_bad_month_is_a_usage_error(stored: MagicMock) -> None:
    with pytest.raises(typer.BadParameter, match="YYYY-MM"):
        _report(month="2026-13")
    stored.assert_not_called()


class Flow(ZervFlowGitHubActionsSpace, PythonLibSpace):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW_PYTHON_LIB


class OptedInFlow(RootDeployEventsSpace, Flow): ...


@pytest.mark.parametrize(("space", "rendered"), [(Flow, False), (OptedInFlow, True)])
def test_deploy_report_workflow_is_rendered_only_when_opted_in(
    space: type[Flow], rendered: bool
) -> None:
    with context():
        assert (DEPLOY_REPORT in space()._get_managed_files()) is rendered
