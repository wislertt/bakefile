import dataclasses
import functools
import json
import os
import re
import subprocess
import uuid
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest
import typer
from pydantic import Field

from bake import Context, Skip, Step, Steps
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import (
    BaseDeployableSpace,
    BaseEnv,
    BaseVersionedDeployableSpace,
    EnvBakebook,
    MetaBakebook,
    NodeLibSpace,
    ProdEnvBakebook,
    PythonLibSpace,
    RootDeployEventsSpace,
    RustLibSpace,
    StagingEnvBakebook,
    UnitDeployEventsSpace,
)
from bakelib.bakebooks.environ.base import BaseSubEnv
from bakelib.spaces.base import BaseSpace, RegistryJob
from bakelib.spaces.base.ci_context import CiContext, CiRun
from bakelib.spaces.base.deployable import NAME_SEPARATOR, deploy_unit_in_name
from bakelib.spaces.deploy_events import capture as capture_module
from bakelib.spaces.deploy_events import root_checks as root_checks_module
from bakelib.spaces.deploy_events import source as source_module
from bakelib.spaces.deploy_events.changes import Git, ShippedChanges
from bakelib.spaces.deploy_events.event import Change, DeployEvent
from bakelib.spaces.deploy_events.record import STAMP_FORMAT, storage_path
from bakelib.spaces.deploy_events.root_checks import RootCheckStep
from bakelib.spaces.github_actions.ci_context import GITHUB_ACTIONS_BOT, GitHubActionsContext
from bakelib.spaces.github_actions.pull_requests import GitHubPullRequests
from bakelib.spaces.lib.publisher import Publisher
from bakelib.spaces.lib.space import BaseLibSpace
from bakelib.utils.data_branch import DEFAULT_IDENTITY
from tests.utils.deploy_events import older_format
from tests.utils.stepped import commands_ran, echo, failing, invoke, plain_text

SHA = "0123456789abcdef0123456789abcdef01234567"
LAST_DEPLOY = "f" * 40
SHIPPED = ShippedChanges(
    range_start=LAST_DEPLOY,
    fixes=("v1.1.0",),
    changes=(
        Change(pr=7, first_commit_time=datetime(2026, 12, 1, tzinfo=UTC), source="pull-request"),
    ),
)
EVENTS = Path("deploy-events")
GITHUB_ENV = {
    "GITHUB_REPOSITORY": "octo/widgets",
    "GITHUB_REF": "refs/heads/main",
    "GITHUB_EVENT_NAME": "push",
    "GITHUB_RUN_ID": "4242",
    "GITHUB_RUN_ATTEMPT": "2",
    "GITHUB_SERVER_URL": "https://github.com",
}


ORIGIN_URL = "https://token@github.com/octo/widgets.git"


def _fake_git(url: str | None, ref: str | None) -> Callable[..., str | None]:
    answers = {
        "config": url,
        "symbolic-ref": ref,
        "rev-parse": "/repo/.git",
    }

    def git(ctx: Context, command: str, *args: str) -> str | None:
        _ = ctx, args
        return answers[command]

    return git


def _fail() -> None:
    raise RuntimeError("step failed")


def _events() -> list[dict[str, Any]]:
    return [json.loads(path.read_text()) for path in sorted(EVENTS.glob("*.json"))]


def _kinds() -> list[str]:
    return [event["kind"] for event in _events()]


def _summary(ctx: Context) -> str:
    return "\n".join(plain_text(entry) for entry in ctx.summary.entries)


def _no_write(*_: object, **__: object) -> list[str]:
    raise RuntimeError("disk gone")


def event_file_name(event: DeployEvent) -> str:
    stamp = event.time.strftime(STAMP_FORMAT)
    unit = deploy_unit_in_name(event.unit)
    fields = (stamp, unit, event.env, event.version or "none", event.kind)
    return f"{NAME_SEPARATOR.join(fields)}.json"


class FakePush:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, ctx: Context, branch: str, event: DeployEvent, **kwargs: Any) -> list[str]:
        _ = ctx
        self.calls.append({"branch": branch, "kind": event.kind, **kwargs})
        EVENTS.mkdir(exist_ok=True)
        with (EVENTS / event_file_name(event)).open("x", encoding="utf-8") as file:
            file.write(event.to_json())
        return []


def _sees_deployed(seen: list[list[str]]) -> Callable[[], None]:
    def run() -> None:
        seen.append(_kinds())

    return run


@pytest.fixture
def pushed(monkeypatch: pytest.MonkeyPatch) -> FakePush:
    fake = FakePush()
    monkeypatch.setattr(capture_module, "push_event", fake)
    monkeypatch.setattr(capture_module, "has_tracked_changes", lambda _: False)
    return fake


@pytest.fixture
def github(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, log_console: None, pushed: FakePush
) -> Generator[MagicMock]:
    _ = log_console, pushed
    monkeypatch.chdir(tmp_path)
    # GitHub Actions is read from the environment, whatever Spaces the bakebook lists
    monkeypatch.setattr(bake_settings, "github_actions", True)
    for name, value in GITHUB_ENV.items():
        monkeypatch.setenv(name, value)
    with (
        patch.object(capture_module, "_checked_out_sha", return_value=SHA),
        patch.object(capture_module, "shipped_changes", return_value=SHIPPED) as shipped,
    ):
        yield shipped


class Plain(BaseDeployableSpace):
    post_deploy: dict[str, Step] = Field(default_factory=dict)
    checks: dict[str, Step] = Field(default_factory=dict)

    def _get_deploy_steps(self, **options: object) -> Steps[Step]:
        steps = super()._get_deploy_steps(**options)
        # post-deploy added first: its phase, not the order of adding, puts it last
        steps.add(
            {
                name: Step(step.run, at="post-deploy", parallel=step.parallel)
                for name, step in self.post_deploy.items()
            }
        )
        return steps.add({"apply": Step(echo(self, "apply"))})

    def _get_check_deploy_steps(self, **options: object) -> Steps[Step]:
        return super()._get_check_deploy_steps(**options).add(dict(self.checks))


class Versioned(BaseVersionedDeployableSpace):
    def _get_deploy_steps(self, *, version: str | None = None, **options: object) -> Steps[Step]:
        steps = super()._get_deploy_steps(version=version, **options)
        return steps.add({"push": Step(echo(self, f"push-{version}"))})

    def _get_check_deploy_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, **options)
        return steps.add({"running": Step(echo(self, f"running-{version}"))})


class FakePublisher(Publisher):
    valid_registries: tuple[str, ...] = ("pypi", "test-pypi")

    def _upload_command(self, *, token: bool, check: bool) -> str:
        _ = token, check
        return "upload"

    def _token_env(self, token: str) -> dict[str, str]:
        _ = token
        return {}

    def _is_auth_failure(self, result: subprocess.CompletedProcess[str]) -> bool:
        _ = result
        return False

    def _is_already_exists_error(self, result: subprocess.CompletedProcess[str]) -> bool:
        _ = result
        return False


class Lib(BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return {"pypi", "test-pypi"}

    def get_publisher(self, registry: str) -> FakePublisher:
        return FakePublisher(registry)

    def _get_production_envs(self) -> set[str]:
        return super()._get_production_envs() | {"pypi"}

    def _get_deploy_steps(self, **options: Any) -> Steps[Step]:
        return super()._get_deploy_steps(**options).add({"upload": Step(echo(self, "upload"))})

    def _get_check_deploy_steps(self, version: str, **options: Any) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, **options)
        return steps.add({"on-registry": Step(echo(self, "on-registry"))})


class PlainFirst(UnitDeployEventsSpace, Plain): ...


class LeadTimed(PlainFirst):
    def _with_lead_time(
        self,
        event: DeployEvent,
        ci: CiContext,  # noqa: ARG002
    ) -> tuple[DeployEvent, tuple[str, ...]]:
        raise AssertionError(f"no lead time without a readable sha {event.sha!r}")


class PlainLast(Plain, UnitDeployEventsSpace): ...


class CheckedFirst(UnitDeployEventsSpace, Plain):
    checks: dict[str, Step] = Field(default_factory=lambda: {"healthy": Step(lambda: None)})


class StandaloneChecked(RootDeployEventsSpace, CheckedFirst): ...


class CheckedLast(Plain, UnitDeployEventsSpace):
    checks: dict[str, Step] = Field(default_factory=lambda: {"healthy": Step(lambda: None)})


class VersionedFirst(UnitDeployEventsSpace, Versioned): ...


class VersionedLast(Versioned, UnitDeployEventsSpace): ...


class LibFirst(UnitDeployEventsSpace, Lib): ...


class LibLast(Lib, UnitDeployEventsSpace): ...


LIB_ARGS = ["--registry", "pypi", "--version", "1.2.3"]
VERSIONED_ARGS = ["--version", "1.2.3"]


@pytest.mark.parametrize(
    ("command", "space", "args"),
    [
        ("deploy", CheckedFirst, []),
        ("check-deploy", CheckedLast, []),
        ("check-deploy", VersionedFirst, VERSIONED_ARGS),
        ("deploy", VersionedLast, VERSIONED_ARGS),
        ("deploy", LibFirst, LIB_ARGS),
        ("check-deploy", LibLast, LIB_ARGS),
        pytest.param("check-deploy", CheckedFirst, [], marks=pytest.mark.slow),
        pytest.param("deploy", CheckedLast, [], marks=pytest.mark.slow),
        pytest.param("deploy", VersionedFirst, VERSIONED_ARGS, marks=pytest.mark.slow),
        pytest.param("check-deploy", VersionedLast, VERSIONED_ARGS, marks=pytest.mark.slow),
        pytest.param("check-deploy", LibFirst, LIB_ARGS, marks=pytest.mark.slow),
        pytest.param("deploy", LibLast, LIB_ARGS, marks=pytest.mark.slow),
    ],
)
def test_the_opt_in_adds_the_record_step_in_any_base_order(
    real_ctx: Context, space: type[BaseSpace], args: list[str], command: str
) -> None:
    result = invoke(space(), [command, *args, "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "record-event" in strip_ansi(result.output)


class LibRecordingOnlyPypi(LibFirst):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        return {
            "pypi": RegistryJob({}),
            "test-pypi": RegistryJob({}, records_events=False),
        }


@pytest.mark.usefixtures("github")
@pytest.mark.parametrize(("registry", "records"), [("pypi", True), ("test-pypi", False)])
def test_a_registry_with_recording_off_deploys_and_checks_without_an_event(
    real_ctx: Context, registry: str, records: bool
) -> None:
    for command, step in (("deploy", "upload"), ("check-deploy", "on-registry")):
        args = [command, "--registry", registry, "--version", "1.2.3"]
        result = invoke(LibRecordingOnlyPypi(), args, real_ctx)

        assert result.exit_code == 0, result.output
        assert step in strip_ansi(result.output)
        assert ("record-event" in strip_ansi(result.output)) is records

    assert sorted(_kinds()) == (["check-passed", "deployed"] if records else [])


@pytest.mark.parametrize(("registry", "records"), [("npm", True), ("local-npm", False)])
def test_a_local_npm_rehearsal_records_no_event(
    real_ctx: Context, registry: str, records: bool
) -> None:
    class NpmLib(UnitDeployEventsSpace, NodeLibSpace): ...

    args = ["deploy", "--registry", registry, "--version", "1.2.3", "--plan"]
    result = invoke(NpmLib(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert "npm-publish" in strip_ansi(result.output)
    assert ("record-event" in strip_ansi(result.output)) is records


@pytest.mark.usefixtures("github")
class TestWithoutOptIn:
    @pytest.mark.parametrize(
        ("space", "args"), [(Plain, []), (Versioned, VERSIONED_ARGS), (Lib, LIB_ARGS)]
    )
    def test_steps_and_files_are_todays(
        self, real_ctx: Context, space: type[BaseSpace], args: list[str]
    ) -> None:
        deployed = invoke(space(), ["deploy", *args], real_ctx)
        checked = invoke(space(), ["check-deploy", *args], real_ctx)

        assert deployed.exit_code == checked.exit_code == 0, deployed.output + checked.output
        assert "record-event" not in strip_ansi(deployed.output + checked.output)
        assert not EVENTS.exists()

    def test_the_phases_of_deploy_are_its_tiers_and_all_run_by_default(self) -> None:
        steps = Plain()._get_deploy_steps()

        assert steps.phases == steps.tiers == ("pre-deploy", "deploy", "post-deploy")
        assert steps.default_tier == "post-deploy"

    def test_a_step_takes_its_tier_from_its_phase(self) -> None:
        steps = Plain()._get_deploy_steps()

        steps.add(
            {
                "check": Step(_fail, at="pre-deploy"),
                "wait": Step(_fail, at="post-deploy"),
                "own": Step(_fail, at="post-deploy", tier="deploy"),
            }
        )

        assert {name: step.tier for name, step in steps.items()} == {
            "apply": "deploy",
            "check": "pre-deploy",
            "wait": "post-deploy",
            "own": "deploy",
        }

    def test_a_step_moved_to_another_phase_takes_its_tier(self) -> None:
        steps = Plain()._get_deploy_steps().add({"own": Step(_fail, tier="pre-deploy")})

        steps.replace("apply", at="post-deploy").replace("own", at="post-deploy")

        assert (steps["apply"].tier, steps["own"].tier) == ("post-deploy", "pre-deploy")

    def test_a_companion_step_keeps_no_tier(self) -> None:
        steps = Plain()._get_deploy_steps()

        steps.add({"report": Step(_fail, after="apply", companion=True)})

        assert steps["report"].tier is None

    def test_a_post_deploy_step_runs_after_every_deploy_step(self, real_ctx: Context) -> None:
        space = Plain()
        space.post_deploy = {"wait": Step(echo(space, "wait"))}

        planned = invoke(space, ["deploy", "--plan"], real_ctx)
        ran = invoke(space, ["deploy"], real_ctx)

        assert re.search(r"^post-deploy\s+wait\b", strip_ansi(planned.output), re.MULTILINE)
        assert ran.exit_code == 0, ran.output
        assert commands_ran(ran.output) == ["apply", "wait"]

    def test_a_whole_step_replaced_without_a_phase_stays_in_the_deploy_phase(self) -> None:
        space = Plain()

        steps = space._get_deploy_steps().replace("apply", Step(echo(space, "again")))

        assert (steps["apply"].at, steps["apply"].tier) == ("deploy", "deploy")


@pytest.mark.usefixtures("github")
class TestDeployed:
    def test_a_passing_deploy_writes_one_deployed_event_before_post_deploy(
        self, real_ctx: Context
    ) -> None:
        seen: list[list[str]] = []
        space = PlainFirst(post_deploy={"wait": Step(_sees_deployed(seen))})

        result = invoke(space, ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert seen == [["deployed"]]
        assert _kinds() == ["deployed"]

    def test_a_failed_deploy_step_writes_nothing(self, real_ctx: Context) -> None:
        class Broken(PlainFirst):
            def _get_deploy_steps(self, **options: object) -> Steps[Step]:
                return super()._get_deploy_steps(**options).add({"broken": Step(_fail)})

        result = invoke(Broken(), ["deploy"], real_ctx)

        assert result.exit_code == 1
        assert not EVENTS.exists()

    @pytest.mark.parametrize("space", [CheckedFirst, StandaloneChecked])
    def test_a_unit_alone_or_beside_the_root_space_records_deploy_and_check(
        self, real_ctx: Context, space: type[UnitDeployEventsSpace]
    ) -> None:
        deployed = invoke(space(), ["deploy"], real_ctx)
        checked = invoke(space(), ["check-deploy"], real_ctx)

        assert deployed.exit_code == checked.exit_code == 0
        assert sorted(_kinds()) == ["check-passed", "deployed"]

    def test_no_post_deploy_and_no_checks_still_writes_deployed(self, real_ctx: Context) -> None:
        deployed = invoke(PlainFirst(), ["deploy"], real_ctx)
        checked = invoke(PlainFirst(), ["check-deploy"], real_ctx)

        assert deployed.exit_code == checked.exit_code == 0
        assert _kinds() == ["deployed"]

    @pytest.mark.parametrize("command_name", ["deploy", "check-deploy"])
    def test_a_builder_that_returns_a_dict_stops_with_one_line(
        self, real_ctx: Context, command_name: str
    ) -> None:
        class Dicts(UnitDeployEventsSpace, BaseDeployableSpace):
            def _get_deploy_steps(self) -> Any:
                return {}

            def _get_check_deploy_steps(self) -> Any:
                return {}

        result = invoke(Dicts(), [command_name], real_ctx)

        assert result.exit_code == 2
        [line] = strip_ansi(result.output).splitlines()
        assert line.endswith(
            f"The builder of '{command_name}' returned dict: it must return Steps."
        )

    def test_a_deploy_with_no_steps_still_writes_deployed(self, real_ctx: Context) -> None:
        class Empty(UnitDeployEventsSpace, BaseDeployableSpace): ...

        result = invoke(Empty(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _kinds() == ["deployed"]

    def test_a_deploy_with_only_post_deploy_steps_writes_deployed_first(
        self, real_ctx: Context
    ) -> None:
        class PostDeployOnly(UnitDeployEventsSpace, BaseDeployableSpace):
            def _get_deploy_steps(self, **options: object) -> Steps[Step]:
                wait = Step(_sees_deployed(seen), at="post-deploy")
                return super()._get_deploy_steps(**options).add({"wait": wait})

        seen: list[list[str]] = []
        result = invoke(PostDeployOnly(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert seen == [["deployed"]]

    def test_the_event_carries_the_github_run(self, real_ctx: Context) -> None:
        result = invoke(VersionedFirst(), ["deploy", "--version", "1.2.3"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert {key: value for key, value in event.items() if key != "time"} == {
            "schema": 1,
            "repo": "octo/widgets",
            "unit": "default",
            "env": "default",
            "version": "1.2.3",
            "sha": SHA,
            "ref": "refs/heads/main",
            "event_name": "push",
            "from_pull_request": False,
            "kind": "deployed",
            "run_id": "4242",
            "run_attempt": "2",
            "run_url": "https://github.com/octo/widgets/actions/runs/4242",
            "production": True,
            "range_start": LAST_DEPLOY,
            "fixes": ["v1.1.0"],
            "changes": [
                {"pr": 7, "first_commit_time": "2026-12-01T00:00:00Z", "source": "pull-request"}
            ],
            "lead_time_source": "git",
            "source": "github-actions",
            "dirty": False,
            "checks": [],
            "failed_checks": [],
        }
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", event["time"])


class TestLeadTime:
    def test_a_production_deploy_reads_the_changes_since_the_last_deploy_of_its_env(
        self, real_ctx: Context, github: MagicMock
    ) -> None:
        result = invoke(LibFirst(), ["deploy", *LIB_ARGS], real_ctx)

        assert result.exit_code == 0, result.output
        github.assert_called_once()
        kwargs = dict(github.call_args.kwargs)
        lookup = kwargs.pop("pull_requests")
        assert kwargs == {
            "head": SHA,
            "unit": "default",
            "env": "pypi",
            "branch": "bake-data",
            "pull_request_ref": "refs/pull/{number}/head",
            "production": True,
        }
        assert isinstance(lookup, GitHubPullRequests)
        assert (lookup.repo, lookup.host, lookup.branch) == ("octo/widgets", "github.com", "main")

    def test_the_branch_setting_names_where_deploys_are_read(
        self, real_ctx: Context, github: MagicMock
    ) -> None:
        class OwnBranch(PlainFirst):
            bake_data_branch = "data/bake"

        invoke(OwnBranch(), ["deploy"], real_ctx)

        assert github.call_args.kwargs["branch"] == "data/bake"

    def test_a_branch_set_on_the_root_space_reaches_a_unit_space_listed_first(
        self, real_ctx: Context, github: MagicMock
    ) -> None:
        class OwnBranchRoot(RootDeployEventsSpace):
            bake_data_branch = "data/bake"

        class UnitFirst(PlainFirst, OwnBranchRoot): ...

        invoke(UnitFirst(), ["deploy"], real_ctx)

        assert github.call_args.kwargs["branch"] == "data/bake"

    @pytest.mark.parametrize(
        ("registry", "version"),
        [("test-pypi", "1.2.3"), ("pypi", "1.2.3rc1")],
        ids=["not-production-env", "pre-release"],
    )
    def test_a_non_production_deploy_reads_its_changes_since_its_own_kind_of_deploy(
        self, real_ctx: Context, github: MagicMock, registry: str, version: str
    ) -> None:
        args = ["--registry", registry, "--version", version]

        result = invoke(LibFirst(), ["deploy", *args], real_ctx)

        assert result.exit_code == 0, result.output
        assert github.call_args.kwargs == {
            "head": SHA,
            "unit": "default",
            "env": registry,
            "branch": "bake-data",
            "pull_request_ref": "refs/pull/{number}/head",
            "production": False,
            "pull_requests": None,
        }
        ((event),) = _events()
        assert (event["production"], event["range_start"], event["lead_time_source"]) == (
            False,
            LAST_DEPLOY,
            "git",
        )

    def test_a_pull_request_s_deploy_fetches_nothing(
        self, real_ctx: Context, github: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv("GITHUB_REF", "refs/pull/7/merge")

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        github.assert_not_called()
        ((event),) = _events()
        assert (event["range_start"], event["changes"], event["lead_time_source"]) == (
            None,
            [],
            "none",
        )

    def test_a_check_event_fetches_nothing(self, real_ctx: Context, github: MagicMock) -> None:
        result = invoke(CheckedFirst(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        github.assert_not_called()
        assert [e["lead_time_source"] for e in _events()] == ["none"]

    def test_a_git_failure_writes_the_event_without_lead_time_and_warns(
        self, real_ctx: Context, github: MagicMock
    ) -> None:
        github.side_effect = subprocess.CalledProcessError(128, ["git", "fetch"])

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["range_start"], event["fixes"], event["lead_time_source"]) == (
            None,
            [],
            "none",
        )
        assert "The deployed event has no lead time" in _summary(real_ctx)

    def test_an_event_over_the_size_cap_drops_its_lead_time_and_warns(
        self, real_ctx: Context, github: MagicMock
    ) -> None:
        github.return_value = dataclasses.replace(SHIPPED, changes=SHIPPED.changes * 800)

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["range_start"], event["changes"], event["lead_time_source"]) == (
            None,
            [],
            "none",
        )
        assert "its 800 changes make it" in _summary(real_ctx)
        assert DeployEvent.from_json((EVENTS / os.listdir(EVENTS)[0]).read_bytes())

    def test_a_lead_time_warning_keeps_the_lead_time_and_is_shown(
        self, real_ctx: Context, github: MagicMock
    ) -> None:
        github.return_value = dataclasses.replace(
            SHIPPED, warnings=("pull request #7 of 0123456 could not be fetched",)
        )

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["fixes"], event["lead_time_source"]) == (["v1.1.0"], "git")
        assert "The deployed event's lead time: pull request #7 of 0123456 could not" in _summary(
            real_ctx
        )


@pytest.mark.usefixtures("github")
class TestPostDeploy:
    def test_a_failing_post_deploy_step_writes_check_failed_after_deployed(
        self, real_ctx: Context
    ) -> None:
        seen: list[list[str]] = []

        def fail_after_looking() -> None:
            seen.append(_kinds())
            _fail()

        result = invoke(
            PlainFirst(post_deploy={"wait": Step(fail_after_looking)}), ["deploy"], real_ctx
        )

        assert result.exit_code == 1
        assert seen == [["deployed"]]
        assert sorted(_kinds()) == ["check-failed", "deployed"]
        assert "1 failed" in _summary(real_ctx)

    def test_two_failing_parallel_post_deploy_steps_write_one_check_failed(
        self, real_ctx: Context
    ) -> None:
        post_deploy = {name: Step(_fail, parallel=True) for name in ("wait-a", "wait-b")}

        result = invoke(PlainFirst(post_deploy=post_deploy), ["deploy"], real_ctx)

        assert result.exit_code == 1
        assert sorted(_kinds()) == ["check-failed", "deployed"]

    def test_a_repeated_post_deploy_failure_writes_one_check_failed(
        self, real_ctx: Context
    ) -> None:
        space = PlainFirst()
        recorder = capture_module._Recorder(
            space=space,
            env="default",
            version=None,
            source="github-actions",
            ci=GitHubActionsContext(),
        )

        with real_ctx:
            recorder.post_deploy_failed()
            recorder.post_deploy_failed()

        assert _kinds() == ["check-failed"]

    def test_a_post_deploy_step_that_exits_zero_is_no_failure(self, real_ctx: Context) -> None:
        def done() -> None:
            raise typer.Exit(0)

        result = invoke(PlainFirst(post_deploy={"wait": Step(done)}), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _kinds() == ["deployed"]

    def test_a_check_failed_that_cannot_be_recorded_warns(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def break_writes_then_fail() -> None:
            monkeypatch.setattr(capture_module, "push_event", _no_write)
            _fail()

        post_deploy = {"wait": Step(break_writes_then_fail)}
        result = invoke(PlainFirst(post_deploy=post_deploy), ["deploy"], real_ctx)

        assert result.exit_code == 1
        assert _kinds() == ["deployed"]
        assert "Recorded no check-failed event: disk gone" in strip_ansi(result.output)

    def test_bd_puts_build_first_and_post_deploy_last(self, real_ctx: Context) -> None:
        class Built(PlainFirst):
            def _get_build_steps(self, **options: object) -> Steps[Step]:
                steps = super()._get_build_steps(**options)
                return steps.add({"compile": Step(echo(self, "compile"))})

        space = Built()
        space.post_deploy = {"wait": Step(echo(space, "wait"))}

        result = invoke(space, ["bd", "--plan"], real_ctx)

        rows = [line.split()[:3] for line in strip_ansi(result.output).splitlines()[3:]]
        assert rows == [
            ["build", "compile", "pre-deploy"],
            ["deploy:deploy", "apply", "deploy"],
            ["deploy:post-deploy", "record-event", "deploy,"],
            ["wait", "post-deploy", "record-event"],
        ]


@pytest.mark.usefixtures("github")
class TestTiers:
    @pytest.mark.parametrize(
        ("args", "ran", "kinds"),
        [
            ([], ["check", "apply", "wait"], ["deployed"]),
            (["-f"], ["check", "apply"], ["deployed"]),
            (["--tier", "pre-deploy"], ["check"], []),
            (["--tier", "deploy"], ["apply"], ["deployed"]),
            (["--tier", "post-deploy"], ["wait"], ["deployed"]),
        ],
    )
    def test_a_deploy_that_uploads_or_follows_an_upload_saves_the_event(
        self, real_ctx: Context, args: list[str], ran: list[str], kinds: list[str]
    ) -> None:
        class Checked(PlainFirst):
            def _get_deploy_steps(self, **options: object) -> Steps[Step]:
                check = Step(echo(self, "check"), at="pre-deploy")
                return super()._get_deploy_steps(**options).add({"check": check})

        space = Checked()
        # parallel steps lead their round, so only a wait puts the event first
        space.post_deploy = {"wait": Step(echo(space, "wait"), parallel=True)}

        result = invoke(space, ["deploy", *args], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ran
        assert _kinds() == kinds

    def test_a_failed_post_deploy_step_alone_writes_check_failed(self, real_ctx: Context) -> None:
        space = PlainFirst(post_deploy={"wait": Step(_fail)})

        result = invoke(space, ["deploy", "--tier", "post-deploy"], real_ctx)

        assert result.exit_code == 1
        assert sorted(_kinds()) == ["check-failed", "deployed"]

    def test_a_failed_deploy_step_writes_nothing_without_post_deploy(
        self, real_ctx: Context
    ) -> None:
        class Broken(PlainFirst):
            def _get_deploy_steps(self, **options: object) -> Steps[Step]:
                return super()._get_deploy_steps(**options).add({"broken": Step(_fail)})

        result = invoke(Broken(), ["deploy", "-f"], real_ctx)

        assert result.exit_code == 1
        assert not EVENTS.exists()

    def test_a_tier_with_no_steps_ends_well(self, real_ctx: Context) -> None:
        result = invoke(PlainFirst(), ["deploy", "--tier", "pre-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "Nothing to run" in strip_ansi(result.output)

    def test_a_builder_with_its_own_steps_and_no_tiers_still_records(
        self, real_ctx: Context
    ) -> None:
        class Own(UnitDeployEventsSpace, BaseDeployableSpace):
            def _get_deploy_steps(self) -> Steps[Step]:
                return Steps({"apply": Step(echo(self, "apply"))})

        result = invoke(Own(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _kinds() == ["deployed"]


def _tiered_checks(space: BaseSpace) -> Steps[Step]:
    return Steps(
        {
            "smoke": Step(echo(space, "smoke"), tier="fast"),
            "load": Step(echo(space, "load"), tier="slow"),
        },
        tiers=("fast", "slow"),
        default_tier="fast",
    )


class TieredChecks(PlainFirst):
    def _get_check_deploy_steps(self, **_options: object) -> Steps[Step]:
        return _tiered_checks(self)


@pytest.mark.usefixtures("github")
class TestCheckDeploy:
    def test_one_failing_parallel_check_writes_check_failed(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {
            "broken": Step(_fail, parallel=True),
            "fine": Step(echo(space, "fine"), parallel=True),
        }

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 1
        assert _kinds() == ["check-failed"]
        assert "1 failed" in _summary(real_ctx)

    def test_a_failing_serial_check_still_runs_the_record_step(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"broken": Step(_fail), "fine": Step(echo(space, "fine"))}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 1
        assert commands_ran(result.output) == ["fine"]
        assert _kinds() == ["check-failed"]

    def test_every_check_passing_writes_check_passed(self, real_ctx: Context) -> None:
        result = invoke(LibFirst(), ["check-deploy", *LIB_ARGS], real_ctx)

        assert result.exit_code == 0, result.output
        assert _kinds() == ["check-passed"]
        assert _events()[0]["env"] == "pypi"

    def test_one_included_check_runs_with_the_record_step(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"smoke": Step(echo(space, "smoke")), "load": Step(echo(space, "load"))}

        result = invoke(space, ["check-deploy", "-n", "--include", "smoke"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["smoke"]
        (event,) = _events()
        assert (event["kind"], event["checks"], event["failed_checks"]) == (
            "check-passed",
            ["smoke"],
            [],
        )

    def test_a_failed_check_names_every_check_and_the_failed_one(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"broken": Step(_fail), "fine": Step(echo(space, "fine"))}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 1
        (event,) = _events()
        assert (event["kind"], event["checks"], event["failed_checks"]) == (
            "check-failed",
            ["broken", "fine"],
            ["broken"],
        )

    def test_every_check_excluded_records_nothing(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"smoke": Step(echo(space, "smoke"))}

        result = invoke(space, ["check-deploy", "--exclude", "smoke"], real_ctx)

        assert result.exit_code == 0, result.output
        assert not EVENTS.exists()

    def test_a_skipped_check_is_not_named(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"smoke": Step(echo(space, "smoke")), "idle": Step(lambda: Skip("off"))}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _events()[0]["checks"] == ["smoke"]

    def test_a_check_that_exits_zero_counts_as_passed(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"smoke": Step(failing(0))}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["kind"], event["checks"]) == ("check-passed", ["smoke"])

    def test_a_fail_fast_stop_still_records_check_failed(self, real_ctx: Context) -> None:
        space = PlainFirst()
        space.checks = {"broken": Step(_fail), "fine": Step(echo(space, "fine"))}

        result = invoke(space, ["check-deploy", "--fail-fast"], real_ctx)

        assert result.exit_code == 1
        assert commands_ran(result.output) == []
        (event,) = _events()
        assert (event["kind"], event["checks"], event["failed_checks"]) == (
            "check-failed",
            ["broken"],
            ["broken"],
        )

    def test_a_tiered_check_deploy_records_the_checks_of_its_tier(self, real_ctx: Context) -> None:
        result = invoke(TieredChecks(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["smoke"]
        assert _events()[0]["checks"] == ["smoke"]

    def test_no_checks_shows_the_stand_in_and_writes_nothing(self, real_ctx: Context) -> None:
        result = invoke(PlainFirst(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "No checks for this project." in strip_ansi(result.output)
        assert "record-event" not in strip_ansi(result.output)
        assert not EVENTS.exists()


class TestSource:
    def test_github_actions_pushes_with_no_pending_folder(
        self, real_ctx: Context, pushed: FakePush, github: None
    ) -> None:
        _ = github

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["source"] for e in _events()] == ["github-actions"]
        assert pushed.calls[0]["pending"] is None
        assert pushed.calls[0]["identity"] == GITHUB_ACTIONS_BOT
        assert pushed.calls[0]["branch"] == "bake-data"

    def test_github_actions_is_read_without_github_actions_space(
        self, real_ctx: Context, github: None
    ) -> None:
        _ = github

        result = invoke(OtherCi(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [(e["source"], e["repo"]) for e in _events()] == [("github-actions", "octo/widgets")]

    def test_plain_ci_with_no_ci_context_reads_git(
        self, real_ctx: Context, github: None, pushed: FakePush, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = github
        bake_settings.github_actions = False
        bake_settings.ci = True
        monkeypatch.setattr(source_module, "_git", _fake_git(ORIGIN_URL, "refs/heads/main"))

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["source"], event["repo"], event["ref"]) == (
            "ci",
            "octo/widgets",
            "refs/heads/main",
        )
        assert pushed.calls[0]["pending"] is None

    def test_local_reads_git_and_keeps_a_pending_folder(
        self, real_ctx: Context, github: None, pushed: FakePush, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = github
        bake_settings.github_actions = False
        monkeypatch.setattr(source_module, "_git", _fake_git(ORIGIN_URL, "refs/heads/feat/x"))

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert event["source"] == "local"
        assert (event["repo"], event["ref"], event["from_pull_request"]) == (
            "octo/widgets",
            "refs/heads/feat/x",
            False,
        )
        assert str(uuid.UUID(event["run_id"])) == event["run_id"]
        assert (event["run_url"], event["event_name"], event["schema"]) == ("", "", 1)
        assert pushed.calls[0]["pending"] == Path("/repo/.git/bake/deploy-events")
        assert pushed.calls[0]["identity"] == DEFAULT_IDENTITY

    def test_local_gives_no_empty_field_warning_for_run_facts_git_lacks(
        self, real_ctx: Context, github: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = github
        bake_settings.github_actions = False
        monkeypatch.setattr(source_module, "_git", _fake_git(ORIGIN_URL, "refs/heads/main"))

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["event_name"], event["run_attempt"], event["run_url"]) == ("", "", "")
        assert "has an empty" not in _summary(real_ctx)

    def test_local_on_a_detached_head_empties_the_ref(
        self, real_ctx: Context, github: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = github
        bake_settings.github_actions = False
        monkeypatch.setattr(source_module, "_git", _fake_git(ORIGIN_URL, None))

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["ref"] for e in _events()] == [""]
        assert "empty ref: HEAD is on no branch" in _summary(real_ctx)

    def test_local_with_no_origin_url_empties_the_repo(
        self, real_ctx: Context, github: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = github
        bake_settings.github_actions = False
        monkeypatch.setattr(source_module, "_git", _fake_git(None, "refs/heads/main"))

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["repo"] for e in _events()] == [""]
        assert "empty repo: the origin remote has no url" in _summary(real_ctx)

    def test_a_dirty_tree_records_dirty_with_no_lead_time(
        self, real_ctx: Context, github: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(capture_module, "has_tracked_changes", lambda _: True)

        result = invoke(LeadTimed(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["dirty"], event["sha"], event["lead_time_source"]) == (True, SHA, "none")
        assert (event["range_start"], event["fixes"], event["changes"]) == (None, [], [])
        github.assert_not_called()

    def test_an_unread_tree_records_dirty_and_warns(
        self, real_ctx: Context, github: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(capture_module, "has_tracked_changes", lambda _: None)

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [(e["dirty"], e["lead_time_source"]) for e in _events()] == [(True, "none")]
        assert "The deployed event records dirty: git status failed" in _summary(real_ctx)
        github.assert_not_called()

    def test_a_clean_tree_records_not_dirty(self, real_ctx: Context, github: None) -> None:
        _ = github

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["dirty"] for e in _events()] == [False]


@pytest.mark.parametrize(
    ("url", "repo"),
    [
        ("https://github.com/octo/widgets.git", "octo/widgets"),
        ("https://user:secret@gitlab.example.com/group/sub/widgets.git", "group/sub/widgets"),
        ("git@github.com:octo/widgets.git", "octo/widgets"),
        ("ssh://git@github.com/octo/widgets", "octo/widgets"),
        ("/tmp/remotes/octo/widgets.git", "octo/widgets"),
    ],
)
def test_the_repo_comes_from_origin_s_url_without_credentials(url: str, repo: str) -> None:
    assert source_module.repo_of_url(url) == repo


def test_the_pending_folder_is_under_the_common_git_dir_of_a_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main = tmp_path / "main"
    env = {"GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}
    run = functools.partial(subprocess.run, check=True, capture_output=True, env=env)
    run(["git", "init", "-q", "-b", "main", str(main)])
    run(
        [
            "git",
            "-C",
            str(main),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@x",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "x",
        ]
    )
    run(["git", "-C", str(main), "worktree", "add", "-q", str(tmp_path / "other")])
    monkeypatch.chdir(tmp_path / "other")
    with patch.dict(os.environ, env):
        folder = source_module.pending_folder(context())

    assert folder == (main / ".git" / "bake" / "deploy-events").resolve()


class FailingDeploy(PlainFirst):
    def _get_deploy_steps(self, **options: object) -> Steps[Step]:
        return super()._get_deploy_steps(**options).add({"partial": Step(_fail)})


class TestDeployFailureReachesUsers:
    def test_a_failed_deploy_records_deployed_then_check_failed(
        self, real_ctx: Context, github: None, pushed: FakePush
    ) -> None:
        _ = github

        class Reaching(FailingDeploy):
            deploy_failure_reaches_users = True

        result = invoke(Reaching(), ["deploy"], real_ctx)

        assert result.exit_code == 1
        assert [call["kind"] for call in pushed.calls] == ["deployed", "check-failed"]

    @pytest.mark.parametrize("tier", [[], ["--tier", "pre-deploy"]])
    def test_a_failed_pre_deploy_step_records_nothing(
        self, real_ctx: Context, github: None, pushed: FakePush, tier: list[str]
    ) -> None:
        _ = github

        class Unready(PlainFirst):
            deploy_failure_reaches_users = True

            def _get_deploy_steps(self, **options: object) -> Steps[Step]:
                check = Step(_fail, at="pre-deploy")
                return super()._get_deploy_steps(**options).add({"check": check})

        result = invoke(Unready(), ["deploy", *tier], real_ctx)

        assert result.exit_code == 1
        assert pushed.calls == []

    def test_two_failing_parallel_deploy_steps_record_each_event_once(
        self, real_ctx: Context, github: None, pushed: FakePush
    ) -> None:
        _ = github

        class TwoReaching(PlainFirst):
            deploy_failure_reaches_users = True

            def _get_deploy_steps(self, **options: object) -> Steps[Step]:
                broken = {name: Step(_fail, parallel=True) for name in ("part-a", "part-b")}
                return super()._get_deploy_steps(**options).add(broken)

        result = invoke(TwoReaching(), ["deploy"], real_ctx)

        assert result.exit_code == 1
        assert [call["kind"] for call in pushed.calls] == ["deployed", "check-failed"]

    def test_by_default_a_failed_deploy_records_nothing(
        self, real_ctx: Context, github: None
    ) -> None:
        _ = github
        result = invoke(FailingDeploy(), ["deploy"], real_ctx)

        assert result.exit_code == 1
        assert not EVENTS.exists()


class TestSkip:
    @pytest.mark.usefixtures("github")
    def test_under_a_bake_dry_run(self, tmp_path: Path, log_console: None) -> None:
        _ = log_console
        ctx = context(chdir=tmp_path, dry_run=True)

        result = invoke(PlainFirst(), ["deploy"], ctx)

        assert result.exit_code == 0, result.output
        assert not EVENTS.exists()

    @pytest.mark.usefixtures("github")
    def test_under_a_registry_dry_run(self, real_ctx: Context) -> None:
        result = invoke(LibFirst(), ["deploy", *LIB_ARGS, "--dry-run"], real_ctx)

        assert result.exit_code == 0, result.output
        assert not EVENTS.exists()


class ProdPlain(ProdEnvBakebook, PlainFirst): ...


@pytest.mark.usefixtures("github")
class TestEnvAndProduction:
    def test_an_env_bakebook_records_its_env(self, real_ctx: Context) -> None:
        result = invoke(ProdPlain(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [(e["env"], e["production"]) for e in _events()] == [("prod", True)]

    @pytest.mark.parametrize(
        ("registry", "version", "production"),
        [
            ("pypi", "1.2.3", True),
            ("pypi", "1.2.3rc1", False),
            ("pypi", "1.2.3b2.post3", False),
            ("pypi", "1.0.0.post1", False),
            ("test-pypi", "1.2.3", False),
        ],
    )
    def test_a_library_records_its_registry(
        self, real_ctx: Context, registry: str, version: str, production: bool
    ) -> None:
        args = ["deploy", "--registry", registry, "--version", version]

        result = invoke(LibFirst(), args, real_ctx)

        assert result.exit_code == 0, result.output
        assert [(e["env"], e["production"]) for e in _events()] == [(registry, production)]

    def test_a_semver_pre_release_is_not_production(self, real_ctx: Context) -> None:
        result = invoke(VersionedFirst(), ["deploy", "--version", "1.2.3-rc.1"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["production"] for e in _events()] == [False]

    def test_a_bakebook_override_of_production_envs_wins(self, real_ctx: Context) -> None:
        class StagingIsProduction(PlainFirst):
            def _get_production_envs(self) -> set[str]:
                return {"nowhere"}

        result = invoke(StagingIsProduction(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["production"] for e in _events()] == [False]


@pytest.mark.parametrize(
    ("space", "registry"),
    [(PythonLibSpace, "pypi"), (NodeLibSpace, "npm"), (RustLibSpace, "crates")],
)
def test_each_stack_counts_its_registry_as_production(
    space: type[BaseLibSpace], registry: str
) -> None:
    assert registry in space()._get_production_envs()


@pytest.mark.usefixtures("github")
class TestRecordFailures:
    def test_a_bad_github_variable_writes_the_event_with_that_field_empty(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_REF", "refs/heads/caf\u00e9@x")

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["ref"], event["repo"]) == ("", "octo/widgets")
        assert "The deployed event has an empty ref: not a valid git ref" in _summary(real_ctx)

    @pytest.mark.parametrize("variable", ["GITHUB_SERVER_URL", "GITHUB_REF", "GITHUB_EVENT_NAME"])
    def test_a_field_lead_time_does_not_read_keeps_the_lead_time(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch, variable: str
    ) -> None:
        monkeypatch.delenv(variable)

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [event["lead_time_source"] for event in _events()] == ["git"]
        assert "no lead time" not in _summary(real_ctx)

    def test_an_unreadable_sha_drops_the_lead_time(self, real_ctx: Context) -> None:
        failure = subprocess.CalledProcessError(128, ["git", "rev-parse", "HEAD"])
        with patch.object(capture_module, "_checked_out_sha", side_effect=failure):
            result = invoke(LeadTimed(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [event["lead_time_source"] for event in _events()] == ["none"]
        assert "no lead time" not in _summary(real_ctx)

    def test_a_missing_run_id_empties_the_run_id_and_run_url(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("GITHUB_RUN_ID")

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        assert (event["run_id"], event["run_url"]) == ("", "")
        assert "The deployed event has an empty run_id: GITHUB_RUN_ID is not set" in _summary(
            real_ctx
        )

    def test_a_failed_rev_parse_empties_the_sha(self, real_ctx: Context) -> None:
        failure = subprocess.CalledProcessError(128, ["git", "rev-parse", "HEAD"])
        with patch.object(capture_module, "_checked_out_sha", side_effect=failure):
            result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [event["sha"] for event in _events()] == [""]
        assert "The deployed event has an empty sha" in _summary(real_ctx)

    def test_a_bad_env_still_records_nothing(self, real_ctx: Context) -> None:
        class BadEnv(PlainFirst):
            def _deploy_event_env(self) -> str:
                return "../prod"

        result = invoke(BadEnv(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "Recorded no deployed event" in _summary(real_ctx)
        assert not EVENTS.exists()

    def test_a_lead_time_failure_still_writes_the_event_and_warns(self, real_ctx: Context) -> None:
        class NoLeadTime(PlainFirst):
            def _with_lead_time(
                self,
                event: DeployEvent,
                ci: CiContext,  # noqa: ARG002
            ) -> tuple[DeployEvent, tuple[str, ...]]:
                raise RuntimeError(f"shallow clone at {event.sha[:7]}")

        result = invoke(NoLeadTime(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["lead_time_source"] for e in _events()] == ["none"]
        assert "The deployed event has no lead time: shallow clone at 0123456" in _summary(real_ctx)

    def test_a_push_warning_warns_and_keeps_the_exit_code(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(capture_module, "push_event", lambda *_, **__: ["Lost it: offline"])

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "Lost it: offline" in _summary(real_ctx)

    def test_any_write_error_only_warns(self, real_ctx: Context) -> None:
        with patch.object(capture_module, "push_event", _no_write):
            result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "Recorded no deployed event: disk gone" in _summary(real_ctx)


class PipelineContext(CiContext):
    def run(self) -> CiRun:
        return CiRun(
            repo="group/sub/widgets",
            ref="refs/merge-requests/7/head",
            event_name="merge_request_event",
            run_id="77",
            run_attempt="1",
            run_url="https://gitlab.example.com/group/sub/widgets/-/pipelines/77",
        )

    def is_pull_request(self, event_name: str) -> bool:
        return event_name == "merge_request_event"


class OtherCi(PlainFirst):
    def _get_ci_context(self) -> CiContext:
        return PipelineContext()


@pytest.fixture
def plain_ci(github: MagicMock) -> MagicMock:
    bake_settings.github_actions = False
    bake_settings.ci = True
    return github


class TestOtherCi:
    def test_a_bakebook_s_ci_context_gives_the_run(
        self, real_ctx: Context, plain_ci: MagicMock
    ) -> None:
        github = plain_ci

        result = invoke(OtherCi(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (event,) = _events()
        keys = ("repo", "ref", "event_name", "from_pull_request", "run_id", "run_url")
        assert event["source"] == "ci"
        assert {key: event[key] for key in keys} == {
            "repo": "group/sub/widgets",
            "ref": "refs/merge-requests/7/head",
            "event_name": "merge_request_event",
            "from_pull_request": True,
            "run_id": "77",
            "run_url": "https://gitlab.example.com/group/sub/widgets/-/pipelines/77",
        }
        github.assert_not_called()

    def test_a_bakebook_s_ci_context_gives_lead_time_its_pull_request_ref(
        self, real_ctx: Context, plain_ci: MagicMock
    ) -> None:
        github = plain_ci

        class PushContext(PipelineContext):
            def is_pull_request(self, event_name: str) -> bool:
                _ = event_name
                return False

        class PushCi(PlainFirst):
            def _get_ci_context(self) -> CiContext:
                return PushContext()

        result = invoke(PushCi(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert github.call_args.kwargs["pull_request_ref"] is None
        assert github.call_args.kwargs["production"] is True
        assert github.call_args.kwargs["pull_requests"] is None

    @pytest.mark.usefixtures("plain_ci")
    def test_a_bad_run_url_writes_the_event_with_it_empty(self, real_ctx: Context) -> None:
        class BadUrl(PipelineContext):
            def run(self) -> CiRun:
                return dataclasses.replace(super().run(), run_url="ftp://x/group/sub/widgets/77")

        class BadUrlCi(PlainFirst):
            def _get_ci_context(self) -> CiContext:
                return BadUrl()

        result = invoke(BadUrlCi(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [event["run_url"] for event in _events()] == [""]
        assert "The deployed event has an empty run_url: not a valid CI run URL" in _summary(
            real_ctx
        )


def _repo(folder: Path, env: dict[str, str], url: str, branch: str) -> str:
    run = functools.partial(subprocess.run, check=True, capture_output=True, text=True, env=env)
    run(["git", "init", "-q", "-b", branch, str(folder)])
    git = ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@x"]
    (folder / "file.txt").write_text(f"{url}\n")
    run([*git, "add", "file.txt"])
    run([*git, "commit", "-q", "-m", "x"])
    run([*git, "remote", "add", "origin", url])
    return run([*git, "rev-parse", "HEAD"]).stdout.strip()


@pytest.fixture
def two_repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, Path]:
    env = {
        "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "PATH": os.environ["PATH"],
    }
    real = _repo(tmp_path / "real", env, "https://github.com/octo/widgets.git", "main")
    _repo(tmp_path / "evil", env, "https://github.com/evil/forged.git", "fake")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path / "real")
    return real, tmp_path / "evil"


def test_an_inherited_git_dir_does_not_change_the_repo_sha_or_ref(
    two_repos: tuple[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    real, evil = two_repos
    monkeypatch.setenv("GIT_DIR", str(evil / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(evil))
    ctx = context()

    run = source_module.GitRunContext(ctx).run()

    assert capture_module._checked_out_sha(ctx) == real
    assert (run.repo, run.ref) == ("octo/widgets", "refs/heads/main")
    lookup = source_module.GitRunContext(ctx).pull_request_lookup(ctx, repo=run.repo, ref=run.ref)
    assert lookup is not None
    assert (lookup.host, lookup.branch) == ("github.com", "main")
    assert source_module.has_tracked_changes(ctx) is False


@pytest.mark.parametrize("url", ["git@gitlab.com:group/widgets.git", None])
def test_outside_github_a_local_deploy_has_no_pull_request_lookup(
    monkeypatch: pytest.MonkeyPatch, url: str | None
) -> None:
    monkeypatch.setattr(source_module, "_git", _fake_git(url, "refs/heads/main"))
    ctx = context()

    lookup = source_module.GitRunContext(ctx).pull_request_lookup(
        ctx, repo="group/widgets", ref="refs/heads/main"
    )

    assert lookup is None


@pytest.mark.usefixtures("two_repos")
def test_the_dirty_check_runs_no_clean_filter(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    real = tmp_path / "real"
    (real / ".gitattributes").write_text("*.txt filter=evil\n")
    config = ["git", "config", "--file", str(real / ".git" / "config")]
    subprocess.run([*config, "filter.evil.clean", f"touch {ran}; cat"], check=True)
    subprocess.run([*config, "filter.evil.required", "true"], check=True)
    # the same size, so git must read the content, through the filter, to see the change
    tracked = real / "file.txt"
    tracked.write_text("x" * len(tracked.read_text()))

    assert source_module.has_tracked_changes(context()) is True
    assert not ran.exists()


def test_a_failed_git_status_is_unread_not_clean() -> None:
    failed = subprocess.CompletedProcess([], 128, stdout="", stderr="fatal")
    ctx = context()
    with patch.object(type(ctx), "run", return_value=failed):
        assert source_module.has_tracked_changes(ctx) is None


class RootPlainFirst(RootDeployEventsSpace, PlainFirst): ...


class RootLibLast(LibLast, RootDeployEventsSpace): ...


# the flow and the squash settings read the repo side, so a unit alone opts nothing in
@pytest.mark.parametrize(
    ("space", "records"),
    [(Plain, False), (PlainFirst, False), (RootPlainFirst, True), (RootLibLast, True)],
)
def test_the_opt_in_hook_says_whether_events_are_recorded(
    space: type[BaseSpace], records: bool
) -> None:
    assert space()._records_deploy_events() is records


class RootPlain(RootDeployEventsSpace, Plain): ...


@pytest.mark.usefixtures("github")
@pytest.mark.parametrize("command", ["deploy", "check-deploy"])
def test_a_root_with_a_deployable_space_but_no_unit_space_records_nothing(
    real_ctx: Context, command: str
) -> None:
    result = invoke(RootPlain(checks={"healthy": Step(lambda: None)}), [command], real_ctx)

    assert result.exit_code == 0, result.output
    assert "record-event" not in strip_ansi(result.output)
    assert not EVENTS.exists()


@pytest.mark.usefixtures("github")
def test_a_builder_without_the_two_phases_still_records(real_ctx: Context) -> None:
    class OwnSteps(PlainFirst):
        def _get_deploy_steps(self, **options: object) -> Steps[Step]:
            _ = options
            return Steps({"apply": Step(echo(self, "apply"))})

    result = invoke(OwnSteps(), ["deploy"], real_ctx)

    assert result.exit_code == 0, result.output
    assert _kinds() == ["deployed"]


class ServiceFirst(CheckedFirst):
    service_name: str | None = "api"


class StandaloneService(RootDeployEventsSpace, ServiceFirst): ...


class ServiceLast(CheckedLast):
    service_name: str | None = "api"


class OwnUnitFirst(CheckedFirst):
    def _get_deploy_unit(self) -> str:
        return "site"


class OwnUnitLast(CheckedLast):
    def _get_deploy_unit(self) -> str:
        return "site"


class ProdService(ProdEnvBakebook, ServiceFirst): ...


class ProdCheckedPlain(ProdEnvBakebook, CheckedFirst): ...


class NoEnvOrEnv(BaseEnv):
    ENV_PRIORITY_ORDER = ("default", "prod")


# deploy-no-env runs an Env bakebook at Env "default", the Env a deploy with no Env records
class DefaultEnvCheckedPlain(EnvBakebook[NoEnvOrEnv], CheckedFirst):
    env: NoEnvOrEnv = NoEnvOrEnv("default")


class StandaloneDefaultEnv(RootDeployEventsSpace, DefaultEnvCheckedPlain): ...


class ProdOfNoEnvOrEnvCheckedPlain(EnvBakebook[NoEnvOrEnv], CheckedFirst):
    env: NoEnvOrEnv = NoEnvOrEnv("prod")


class DefaultSubEnv(BaseSubEnv):
    ENV_PRIORITY_ORDER = ("default",)


# Env "default1" is a named Env, so it records unit env
class DefaultSubEnvCheckedPlain(EnvBakebook[DefaultSubEnv], CheckedFirst):
    env: DefaultSubEnv = DefaultSubEnv("default")


@pytest.mark.usefixtures("github")
class TestDeployUnit:
    @pytest.mark.parametrize(
        ("space", "unit"),
        [
            (CheckedFirst, "default"),
            (ProdCheckedPlain, "env"),
            (DefaultEnvCheckedPlain, "default"),
            (ServiceFirst, "api"),
            (ServiceLast, "api"),
            (ProdService, "api"),
            (OwnUnitFirst, "site"),
            (OwnUnitLast, "site"),
        ],
    )
    def test_deploy_and_check_deploy_record_one_unit(
        self, real_ctx: Context, space: type[BaseSpace], unit: str
    ) -> None:
        deployed = invoke(space(), ["deploy"], real_ctx)
        checked = invoke(space(), ["check-deploy"], real_ctx)

        assert deployed.exit_code == checked.exit_code == 0, deployed.output + checked.output
        # names sort by timestamp first, so the order flips when the two writes straddle a second
        assert sorted((e["kind"], e["unit"]) for e in _events()) == [
            ("check-passed", unit),
            ("deployed", unit),
        ]

    def test_a_library_deploy_is_unit_default(self, real_ctx: Context) -> None:
        result = invoke(LibFirst(), ["deploy", *LIB_ARGS], real_ctx)

        assert result.exit_code == 0, result.output
        assert [(e["unit"], e["env"]) for e in _events()] == [("default", "pypi")]

    def test_two_units_of_one_env_version_and_kind_write_two_files(self, real_ctx: Context) -> None:
        for space in (ServiceFirst(), OwnUnitFirst()):
            result = invoke(space, ["deploy"], real_ctx)
            assert result.exit_code == 0, result.output

        names = sorted(path.name.split("~", 1)[1] for path in EVENTS.iterdir())
        assert names == ["api~default~none~deployed.json", "site~default~none~deployed.json"]

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ({"unit": "api-prod", "env": "eu"}, {"unit": "api", "env": "prod-eu"}),
            ({"unit": "a/b", "env": "c"}, {"unit": "a", "env": "b-c"}),
            ({"env": "eu", "version": "1.0.0-rc.1"}, {"env": "eu-1.0.0", "version": "rc.1"}),
        ],
    )
    def test_distinct_fields_never_share_a_file_name(
        self, first: dict[str, str], second: dict[str, str]
    ) -> None:
        def name(fields: dict[str, str]) -> str:
            return event_file_name(
                DeployEvent.model_validate(
                    {
                        "repo": "octo/widgets",
                        "unit": "default",
                        "env": "prod",
                        "version": "1.0.0",
                        "sha": SHA,
                        "ref": "refs/heads/main",
                        "event_name": "push",
                        "kind": "deployed",
                        "time": "2026-12-20T00:00:00Z",
                        "run_id": "1",
                        "run_attempt": "1",
                        "run_url": "",
                        "production": True,
                    }
                    | fields
                )
            )

        assert name(first) != name(second)

    def test_the_units_are_the_bakebook_s_own_by_default(self) -> None:
        assert StandaloneService()._get_deploy_units() == {"api"}
        assert RootPlainFirst()._get_deploy_units() == {"default"}

    # check-regressed-in runs at whichever Env the CLI picks, so the units come from the Env type
    @pytest.mark.parametrize(
        ("space", "units"),
        [
            (DefaultEnvCheckedPlain, {"default", "env"}),
            (ProdOfNoEnvOrEnvCheckedPlain, {"default", "env"}),
            (DefaultSubEnvCheckedPlain, {"default", "env"}),
            (ProdCheckedPlain, {"env"}),
            (ProdService, {"api"}),
        ],
    )
    def test_the_own_units_cover_every_env_of_the_env_type(
        self, space: type[UnitDeployEventsSpace], units: set[str]
    ) -> None:
        assert space()._get_own_deploy_units() == units

    def test_the_repo_side_lists_the_own_units_of_every_env(self) -> None:
        assert StandaloneDefaultEnv()._get_deploy_units() == {"default", "env"}

    @pytest.mark.parametrize(
        ("space", "unit"),
        [
            (CheckedFirst, "services/api"),
            (ProdCheckedPlain, "services/api"),
            (ServiceFirst, "api"),
            (OwnUnitFirst, "site"),
        ],
    )
    def test_a_non_root_bakebook_s_unit_is_its_folder_unless_it_names_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, space: type[BaseSpace], unit: str
    ) -> None:
        (tmp_path / ".git").mkdir()
        folder = tmp_path / "services" / "api"
        folder.mkdir(parents=True)
        monkeypatch.chdir(folder)

        result = invoke(space(), ["deploy"], context(chdir=folder, dry_run=False))

        assert result.exit_code == 0, result.output
        assert [e["unit"] for e in _events()] == [unit]

    def test_a_unit_of_a_folder_writes_a_file_name_with_a_tilde(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / ".git").mkdir()
        folder = tmp_path / "services" / "api"
        folder.mkdir(parents=True)
        monkeypatch.chdir(folder)

        invoke(CheckedFirst(), ["deploy"], context(chdir=folder, dry_run=False))

        assert [path.name.split("~", 1)[1] for path in EVENTS.iterdir()] == [
            "services~api~default~none~deployed.json"
        ]


@pytest.mark.usefixtures("github")
class TestSemVer:
    @pytest.mark.parametrize(
        ("registry", "version", "stored", "production"),
        [
            ("pypi", "0.0.131b2.post19", "0.0.131-beta.2.post.19", False),
            ("pypi", "1.2.3", "1.2.3", True),
            ("pypi", "1.2.3rc1", "1.2.3-rc.1", False),
        ],
    )
    def test_a_version_is_stored_in_semver(
        self, real_ctx: Context, registry: str, version: str, stored: str, production: bool
    ) -> None:
        result = invoke(
            LibFirst(), ["deploy", "--registry", registry, "--version", version], real_ctx
        )

        assert result.exit_code == 0, result.output
        assert [(e["version"], e["production"]) for e in _events()] == [(stored, production)]
        assert [path.name.split("~", 1)[1] for path in EVENTS.iterdir()] == [
            f"default~{registry}~{stored}~deployed.json"
        ]

    def test_a_deploy_and_its_check_store_one_version(self, real_ctx: Context) -> None:
        args = ["--registry", "pypi", "--version", "1.2.3b1"]

        invoke(LibFirst(), ["deploy", *args], real_ctx)
        invoke(LibFirst(), ["check-deploy", *args], real_ctx)

        assert {e["version"] for e in _events()} == {"1.2.3-beta.1"}

    def test_a_version_zerv_cannot_render_writes_no_event_and_warns(
        self, real_ctx: Context
    ) -> None:
        with patch.object(capture_module, "semver_normalize", side_effect=ValueError("bad")):
            result = invoke(VersionedFirst(), ["deploy", *VERSIONED_ARGS], real_ctx)

        assert result.exit_code == 0, result.output
        assert not EVENTS.exists()
        assert "Recorded no deployed event: bad" in _summary(real_ctx)


HEAD_SHA = "fedcba9876543210fedcba9876543210fedcba98"


@pytest.mark.usefixtures("github")
class TestPullRequestHead:
    def _pull_request_run(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, payload: object
    ) -> None:
        event_path = tmp_path.parent / f"{tmp_path.name}-event.json"
        event_path.write_text(json.dumps(payload))
        monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
        monkeypatch.setenv("GITHUB_REF", "refs/pull/7/merge")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_path))

    def test_a_pull_request_run_records_the_head_commit(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._pull_request_run(monkeypatch, tmp_path, {"pull_request": {"head": {"sha": HEAD_SHA}}})

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [(e["sha"], e["ref"]) for e in _events()] == [(HEAD_SHA, "refs/pull/7/merge")]

    @pytest.mark.parametrize(
        "payload", [{}, {"pull_request": {"head": {"sha": 7}}}, ["not", "a", "payload"]]
    )
    def test_with_no_readable_head_the_sha_is_head(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, payload: object
    ) -> None:
        self._pull_request_run(monkeypatch, tmp_path, payload)

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["sha"] for e in _events()] == [SHA]

    def test_with_no_event_path_the_sha_is_head(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._pull_request_run(monkeypatch, tmp_path, {})
        monkeypatch.delenv("GITHUB_EVENT_PATH")

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["sha"] for e in _events()] == [SHA]

    def test_a_push_run_records_head_whatever_the_payload(
        self, real_ctx: Context, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._pull_request_run(monkeypatch, tmp_path, {"pull_request": {"head": {"sha": HEAD_SHA}}})
        monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
        monkeypatch.setenv("GITHUB_REF", "refs/heads/main")

        result = invoke(PlainFirst(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert [e["sha"] for e in _events()] == [SHA]


def _deployed(unit: str, version: str) -> DeployEvent:
    return DeployEvent(
        repo="octo/widgets",
        unit=unit,
        env="prod",
        version=version,
        sha=LAST_DEPLOY,
        ref="refs/heads/main",
        event_name="push",
        kind="deployed",
        time=datetime(2026, 12, 1, tzinfo=UTC),
        run_id="1",
        run_attempt="1",
        run_url="",
        production=True,
    )


DEPLOYED = {"a": _deployed("a", "1.0.0"), "b": _deployed("b", "1.0.1")}


class FakePushes:
    def __init__(self) -> None:
        self.batches: list[list[DeployEvent]] = []

    def __call__(
        self, ctx: Context, branch: str, events: list[DeployEvent], **kwargs: Any
    ) -> list[str]:
        _ = ctx, branch, kwargs
        self.batches.append(list(events))
        return []


class Root(RootDeployEventsSpace):
    root_checks: dict[str, Step] = Field(default_factory=dict)

    def _get_deploy_units(self) -> set[str]:
        return {"a", "b", "c"}

    def _get_root_check_deploy_steps(self) -> Steps[Step]:
        return super()._get_root_check_deploy_steps().add(dict(self.root_checks))


class FakeStorageGit:
    def __init__(self, entries: list[tuple[str, str]], blobs: dict[str, str]) -> None:
        self.entries, self.blobs = entries, blobs
        self.listed: list[tuple[str, ...]] = []

    def out(self, *args: str) -> str:
        self.listed.append(args)
        kinds = {"040000": "tree", "160000": "commit"}
        return "".join(
            f"{mode} {kinds.get(mode, 'blob')} {'0' * 40}\t{path}\0"
            for mode, path in self.entries
            if path.startswith(args[-1])
        )

    def run(self, *args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
        _ = check
        path = args[-1].partition(":")[2]
        if path not in self.blobs:
            return subprocess.CompletedProcess(args, 128, "", f"fatal: {path} is no blob")
        return subprocess.CompletedProcess(args, 0, self.blobs[path], "")


def test_the_latest_deploy_skips_entries_that_are_no_readable_event_file() -> None:
    good = _deployed("a", "1.0.0")
    folder = "deploys/a/prod"
    later = [f"{folder}/3000010{n}T000000Z-9.9.9-deployed-{n}.json" for n in range(1, 5)]
    git = FakeStorageGit(
        [
            ("100644", storage_path(good)),
            ("040000", later[0]),
            ("120000", later[1]),
            ("160000", later[2]),
            ("100644", later[3]),
        ],
        {storage_path(good): good.to_json()},
    )

    event, skipped, _ = root_checks_module._latest_deploy(cast(Git, git), "tip", "a", "prod")

    assert event == good
    assert skipped == [
        f"Skipped the unreadable deploy event {later[3]}: fatal: {later[3]} is no blob"
    ]
    assert "--full-tree" in git.listed[0]


def test_the_latest_deploy_skips_an_event_that_is_no_deploy_at_its_own_path() -> None:
    misplaced = _deployed("a", "1.0.0")
    folder = "deploys/a/prod"
    path = f"{folder}/30000101T000000Z-1.0.0-deployed-1.json"
    check = _deployed("a", "1.0.1").model_copy(update={"kind": "check-passed"})
    named_deployed = storage_path(check).replace("check-passed", "deployed")
    git = FakeStorageGit(
        [("100644", path), ("100644", named_deployed)],
        {path: misplaced.to_json(), named_deployed: check.to_json()},
    )

    assert root_checks_module._latest_deploy(cast(Git, git), "tip", "a", "prod") == (None, [], 0)


def test_the_latest_deploy_skips_and_counts_events_of_an_older_format() -> None:
    good = _deployed("a", "1.0.0")
    later = [f"deploys/a/prod/3000010{n}T000000Z-9.9.9-deployed-{n}.json" for n in range(1, 4)]
    git = FakeStorageGit(
        [("100644", path) for path in (storage_path(good), *later)],
        {storage_path(good): good.to_json()} | dict.fromkeys(later, older_format(good.to_json())),
    )

    assert root_checks_module._latest_deploy(cast(Git, git), "tip", "a", "prod") == (
        good,
        [],
        3,
    )


def test_the_latest_deploy_reads_nothing_above_the_unit_s_folder() -> None:
    old = _deployed("default", "1.0.0")
    path = storage_path(old).replace("deploys/default/", "deploys/", 1)
    git = FakeStorageGit([("100644", path)], {path: older_format(old.to_json())})

    assert root_checks_module._latest_deploy(cast(Git, git), "tip", "default", "prod") == (
        None,
        [],
        0,
    )
    assert [args[-1] for args in git.listed] == ["deploys/default/prod/"]


def _storage(monkeypatch: pytest.MonkeyPatch, tip: str | None, git: FakeStorageGit) -> None:
    monkeypatch.setattr(root_checks_module, "Git", lambda _ctx: git)
    monkeypatch.setattr(root_checks_module, "fetch_storage_tip", lambda _git, _branch: tip)


def test_latest_deploys_finds_none_on_a_missing_storage_branch(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    _storage(monkeypatch, None, FakeStorageGit([], {}))

    assert root_checks_module.latest_deploys(real_ctx, "bake-data", {"a"}, "prod") == ({}, [])


def test_latest_deploys_maps_each_deployed_unit_and_collects_the_skips(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = _deployed("a", "1.0.0")
    broken = "deploys/b/prod/30000101T000000Z-1.0.0-deployed-1.json"
    git = FakeStorageGit(
        [("100644", storage_path(good)), ("100644", broken)], {storage_path(good): good.to_json()}
    )
    _storage(monkeypatch, "tip", git)

    found, warnings = root_checks_module.latest_deploys(real_ctx, "bake-data", {"b", "a"}, "prod")

    assert found == {"a": good}
    assert warnings == [f"Skipped the unreadable deploy event {broken}: fatal: {broken} is no blob"]


def test_latest_deploys_counts_the_older_events_of_every_unit_in_one_warning(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = older_format(_deployed("a", "1.0.0").to_json())
    older = [
        f"deploys/{unit}/prod/30000101T000000Z-1.0.0-deployed-{n}.json"
        for unit, count in (("a", 1), ("b", 2))
        for n in range(count)
    ]
    git = FakeStorageGit([("100644", path) for path in older], dict.fromkeys(older, text))
    _storage(monkeypatch, "tip", git)

    assert root_checks_module.latest_deploys(real_ctx, "bake-data", {"a", "b"}, "prod") == (
        {},
        ["skipped 3 deploy events of an older format this bake no longer reads"],
    )


class TieredRoot(Root):
    def _get_root_check_deploy_steps(self) -> Steps[Step]:
        return _tiered_checks(self)


class StagingRoot(StagingEnvBakebook, Root): ...


class MetaRoot(Root, MetaBakebook):
    env_var_name: str = "STAGE"


@pytest.fixture
def root_pushed(
    monkeypatch: pytest.MonkeyPatch, github: MagicMock, log_console: None
) -> FakePushes:
    _ = github, log_console
    fake = FakePushes()
    monkeypatch.setattr(root_checks_module, "push_events", fake)
    monkeypatch.setattr(
        root_checks_module,
        "latest_deploys",
        lambda _ctx, _branch, units, env: (
            {u: v for u, v in DEPLOYED.items() if u in units and env == "prod"},
            [],
        ),
    )
    monkeypatch.setenv("ENV", "prod")
    return fake


def _by_unit(
    pushed: FakePushes,
) -> dict[str, tuple[str, str | None, tuple[str, ...], tuple[str, ...]]]:
    (batch,) = pushed.batches
    return {e.unit: (e.kind, e.version, e.checks, e.failed_checks) for e in batch}


class TestRootCheckDeploy:
    def test_a_failing_check_of_every_unit_fails_each_deployed_unit(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(_fail)}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 1
        assert _by_unit(root_pushed) == {
            "a": ("check-failed", "1.0.0", ("smoke",), ("smoke",)),
            "b": ("check-failed", "1.0.1", ("smoke",), ("smoke",)),
        }
        (batch,) = root_pushed.batches
        assert {(e.env, e.production, e.source) for e in batch} == {
            ("prod", True, "github-actions")
        }

    def test_a_unit_with_no_deploy_in_the_env_records_nothing_and_warns(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(lambda: None, units={"c", "a"})}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _by_unit(root_pushed) == {"a": ("check-passed", "1.0.0", ("smoke",), ())}
        assert "unit 'c': it has no deployed event in Env prod" in _summary(real_ctx)

    def test_each_unit_names_only_the_checks_that_cover_it(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {
            "api": RootCheckStep(_fail, units={"a"}),
            "smoke": RootCheckStep(lambda: None),
        }

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 1
        assert _by_unit(root_pushed) == {
            "a": ("check-failed", "1.0.0", ("api", "smoke"), ("api",)),
            "b": ("check-passed", "1.0.1", ("smoke",), ()),
        }

    def test_one_included_check_records_only_its_units(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {
            "api": RootCheckStep(lambda: None, units={"b"}),
            "smoke": RootCheckStep(_fail),
        }

        result = invoke(space, ["check-deploy", "-n", "--include", "api"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _by_unit(root_pushed) == {"b": ("check-passed", "1.0.1", ("api",), ())}

    def test_a_check_naming_a_unit_the_repo_lacks_stops_before_any_step(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(_fail, units={"nope"})}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 2
        assert "'nope'" in strip_ansi(result.output)
        assert root_pushed.batches == []

    def test_no_checks_shows_the_stand_in_and_records_nothing(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        result = invoke(Root(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "No checks for this project." in strip_ansi(result.output)
        assert root_pushed.batches == []

    def test_a_check_that_exits_zero_counts_as_passed(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(failing(0), units={"a"})}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _by_unit(root_pushed) == {"a": ("check-passed", "1.0.0", ("smoke",), ())}

    def test_a_fail_fast_stop_still_records_check_failed(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(_fail, units={"a"}), "load": Step(lambda: None)}

        result = invoke(space, ["check-deploy", "--fail-fast"], real_ctx)

        assert result.exit_code == 1
        assert _by_unit(root_pushed) == {"a": ("check-failed", "1.0.0", ("smoke",), ("smoke",))}

    def test_a_tiered_check_deploy_records_the_checks_of_its_tier(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        result = invoke(TieredRoot(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["smoke"]
        assert _by_unit(root_pushed) == {
            "a": ("check-passed", "1.0.0", ("smoke",), ()),
            "b": ("check-passed", "1.0.1", ("smoke",), ()),
        }

    def test_a_check_naming_no_unit_stops_before_any_step(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(_fail, units=set())}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 2
        assert "'smoke' names no Deploy unit" in strip_ansi(result.output)
        assert root_pushed.batches == []

    def test_the_env_comes_from_env_not_the_bakebook_s_env(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        space = StagingRoot(env=BaseEnv("staging"))
        space.root_checks = {"smoke": RootCheckStep(lambda: None, units={"a"})}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _by_unit(root_pushed) == {"a": ("check-passed", "1.0.0", ("smoke",), ())}

    def test_a_meta_bakebook_reads_the_env_from_its_env_var_name(
        self, real_ctx: Context, root_pushed: FakePushes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("STAGE", "prod")
        space = MetaRoot()
        space.root_checks = {"smoke": RootCheckStep(lambda: None, units={"a"})}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _by_unit(root_pushed) == {"a": ("check-passed", "1.0.0", ("smoke",), ())}

    def test_a_dry_run_records_nothing(self, root_pushed: FakePushes) -> None:
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(lambda: None)}

        result = invoke(space, ["check-deploy"], context(dry_run=True))

        assert result.exit_code == 0, result.output
        assert root_pushed.batches == []

    def test_a_standalone_bakebook_keeps_its_own_check_deploy(
        self, real_ctx: Context, root_pushed: FakePushes
    ) -> None:
        result = invoke(StandaloneChecked(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert _kinds() == ["check-passed"]
        assert root_pushed.batches == []

    def test_an_unread_tree_records_dirty_and_warns(
        self, real_ctx: Context, root_pushed: FakePushes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(capture_module, "has_tracked_changes", lambda _: None)
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(lambda: None, units={"a"})}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        (batch,) = root_pushed.batches
        assert [e.dirty for e in batch] == [True]
        assert "The check events record dirty: git status failed" in _summary(real_ctx)

    def test_a_failed_read_of_the_deploys_only_warns(
        self, real_ctx: Context, root_pushed: FakePushes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(root_checks_module, "latest_deploys", _no_write)
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(lambda: None)}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert root_pushed.batches == []
        assert "Recorded no check event: disk gone" in _summary(real_ctx)

    def test_a_failed_push_only_warns(
        self, real_ctx: Context, root_pushed: FakePushes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = root_pushed
        monkeypatch.setattr(root_checks_module, "push_events", _no_write)
        space = Root()
        space.root_checks = {"smoke": RootCheckStep(lambda: None)}

        result = invoke(space, ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "Recorded no check event: disk gone" in _summary(real_ctx)
