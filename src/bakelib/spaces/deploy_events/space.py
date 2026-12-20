import dataclasses
import os
import subprocess
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Annotated, Any, ClassVar

import typer

from bake import Skip, Step, StepOutcome, Steps, Warn, command, console
from bake.steps.steps import StepFunction
from bake.ui.run.step import exit_code_of
from bake.utils.settings import bake_settings
from bakelib.spaces.base._versioning import _semver_normalize
from bakelib.spaces.base.ci_context import CiContext
from bakelib.spaces.base.deployable import (
    NAME_SEPARATOR,
    NO_CHECKS_STEP,
    SETTLE_PHASE,
    DeployCommand,
    _DeployableSpace,
    deploy_unit_in_name,
)
from bakelib.utils.data_branch import write_data_branch
from bakelib.utils.deploy_units import (
    ENV__BAKE_DECLARED_DEPLOY_UNITS,
    SubDeployUnitsHook,
    deploy_unit_problem,
)

from .changes import shipped_changes
from .event import (
    GIT_LEAD_TIME,
    DeployEvent,
    EventKind,
    check_event_name,
    check_number,
    check_ref,
    check_repo,
    check_run_url,
    check_sha,
    is_pre_release,
)
from .record import RefusedEventsError, record_events
from .regressed_in import TRAILER, check_body, squash_message
from .report import month_period, old_event_paths, read_events, render_report

DEPLOY_EVENTS_DIR = Path("deploy-events")
RECORD_STEP = "record-event"
PR_BODY_ENV = "PR_BODY"
PR_TITLE_ENV = "PR_TITLE"
PR_NUMBER_ENV = "PR_NUMBER"
# the event fields shipped_changes reads
LEAD_TIME_FIELDS = frozenset({"sha"})
NO_CI_CONTEXT_HINT = (
    "CI is set but the bakebook has no CI context: add GitHubActionsSpace to it, "
    "or override _get_ci_context() with your CI's CiContext"
)


def _checked_out_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def _failed(exc: BaseException) -> bool:
    return not isinstance(exc, KeyboardInterrupt) and exit_code_of(exc) != 0


def _noting_failure(run: StepFunction, on_failure: Callable[[], None]) -> StepFunction:
    def wrapped() -> StepOutcome | subprocess.CompletedProcess[Any] | None:
        try:
            return run()
        except BaseException as exc:
            if _failed(exc):
                on_failure()
            raise

    return wrapped


@dataclasses.dataclass
class _Recorder:
    space: "DeployEventsSpace"
    env: str
    version: str | None
    dry_run: bool
    lock: threading.Lock = dataclasses.field(default_factory=threading.Lock)
    failed: set[str] = dataclasses.field(default_factory=set)
    settle_recorded: bool = False

    def record(self, kind: EventKind) -> StepOutcome | None:
        ci = self.space._get_ci_context()
        if not ci.is_ci:
            if bake_settings.ci:
                return Warn(f"Recorded no {kind} event: {NO_CI_CONTEXT_HINT}")
            return Skip("events are recorded only in CI")
        if self.space.ctx.dry_run or self.dry_run:
            return Skip("a dry run records no event")
        try:
            event, unreadable = self.space._new_deploy_event(kind, self.env, self.version, ci)
        except Exception as exc:
            return Warn(f"Recorded no {kind} event: {exc}")
        warnings = [f"The {kind} event has an empty {f}: {why}" for f, why in unreadable.items()]
        if not LEAD_TIME_FIELDS & unreadable.keys():
            try:
                event, notes = self.space._with_lead_time(event, ci)
            except Exception as exc:
                warnings.append(f"The {kind} event has no lead time: {exc}")
            else:
                warnings += [f"The {kind} event's lead time: {note}" for note in notes]
        try:
            _write(event)
        except Exception as exc:
            return Warn(f"Recorded no {kind} event: {exc}")
        return Warn("; ".join(warnings)) if warnings else None

    def note_check_failed(self, name: str) -> None:
        with self.lock:
            self.failed.add(name)

    def settle_failed(self) -> None:
        # parallel settle steps may fail together: the release failed once
        with self.lock:
            if self.settle_recorded:
                return
            self.settle_recorded = True
        outcome = self.record("check-failed")
        if isinstance(outcome, Warn):
            console.warning(outcome.message, markup=False)

    def check_result(self) -> StepOutcome | None:
        return self.record("check-failed" if self.failed else "check-passed")


def event_file_name(event: DeployEvent) -> str:
    stamp = event.time.strftime("%Y%m%dT%H%M%SZ")
    unit = deploy_unit_in_name(event.unit)
    fields = (stamp, unit, event.env, event.version or "none", event.kind)
    return f"{NAME_SEPARATOR.join(fields)}.json"


def _write(event: DeployEvent) -> Path:
    DEPLOY_EVENTS_DIR.mkdir(exist_ok=True)
    path = DEPLOY_EVENTS_DIR / event_file_name(event)
    with path.open("x", encoding="utf-8") as file:
        file.write(event.to_json())
    return path


def _publish(report: str, summary: Path | None, *, dry_run: bool) -> None:
    if dry_run or summary is None:
        console.echo(report, end="", soft_wrap=True, **console.VERBATIM)
        return
    with summary.open("a", encoding="utf-8") as file:
        file.write(report)


def _record_phase(steps: Steps[Step]) -> str | None:
    phases = steps.phases
    if SETTLE_PHASE in phases[1:]:
        return phases[phases.index(SETTLE_PHASE) - 1]
    return phases[-1] if phases else None


class DeployEventsSpace(_DeployableSpace, SubDeployUnitsHook):
    bake_data_branch: ClassVar[str] = "bake-data"
    deploy_events_keep_days: ClassVar[int] = 183
    deploy_events_fix_window_days: ClassVar[int] = 14

    def _records_deploy_events(self) -> bool:
        return True

    def _get_deploy_units(self) -> set[str]:
        flow_units = self._get_flow_deploy_units()
        sub_units = self._get_sub_deploy_units()
        # a root that only runs its SubBakebooks deploys no unit of its own
        deploys_itself = (
            not sub_units
            or bool(flow_units)
            or bool(self.service_name)
            or type(self)._get_deploy_unit is not _DeployableSpace._get_deploy_unit
        )
        own = self._get_own_deploy_units() if deploys_itself else set()
        return own | flow_units | sub_units

    def _valid_deploy_units(self) -> set[str]:
        units = self._get_deploy_units()
        problems = [p for unit in sorted(units) if (p := deploy_unit_problem(unit)) is not None]
        for problem in problems:
            console.error(problem, markup=False)
        if problems:
            raise typer.Exit(1)
        return units

    @command(
        help="Check that the root MetaBakebook declares this bakebook's Deploy units, "
        "so its check-regressed-in knows them; run it with bake foreach check-deploy-units"
    )
    def check_deploy_units(self) -> None:
        declared = os.environ.get(ENV__BAKE_DECLARED_DEPLOY_UNITS)
        if declared is None:
            console.error(
                "No root MetaBakebook started this bakebook, so nothing is declared for it: "
                "run it from the root bakebook: bake foreach check-deploy-units",
                markup=False,
            )
            raise typer.Exit(1)
        named = [unit for unit in declared.split(",") if unit]
        own = sorted(self._valid_deploy_units())
        missing = [unit for unit in own if unit not in named]
        for unit in missing:
            console.error(
                f"Deploy unit {unit!r} is not declared by the root bakebook, "
                f"which check-regressed-in reads (it declares: {', '.join(named) or 'none'}): "
                "add it to deploy_units= of this bakebook's SubBakebook entry",
                markup=False,
            )
        if missing:
            raise typer.Exit(1)
        console.success(
            f"The root bakebook declares this bakebook's Deploy units: {', '.join(own)}"
        )

    @command(
        help="Check the Regressed-in trailers of a pull request body. Regressed-in: vX.Y.Z "
        "(<unit>@vX.Y.Z in a repo with several Deploy units) means users saw degraded service "
        "from vX.Y.Z and it needed an unplanned fix; a fix "
        "for a defect no user saw, or planned work, does not carry it"
    )
    def check_regressed_in(
        self,
        body: Annotated[
            str, typer.Option(envvar=PR_BODY_ENV, help="The pull request body to check")
        ] = "",
        title: Annotated[
            str,
            typer.Option(
                envvar=PR_TITLE_ENV,
                help="The pull request title, which the squash commit's message starts with",
            ),
        ] = "",
        number: Annotated[
            str | None,
            typer.Option(
                envvar=PR_NUMBER_ENV, help="The pull request number GitHub adds to the title"
            ),
        ] = None,
    ) -> None:
        message = squash_message(title, body, number=number)
        checked = check_body(self.ctx, message, units=self._valid_deploy_units())
        for problem in checked.problems:
            console.error(problem, markup=False)
        if checked.problems:
            raise typer.Exit(1)
        if checked.tags:
            console.success(f"{TRAILER} names tags on origin: {', '.join(checked.tags)}")

    @command(help="Commit the deploy events in deploy-events/ to the storage branch")
    def record_deploy_events(
        self,
        run_id: Annotated[
            str | None,
            typer.Option(help="Refuse every event whose run_id is not this CI run's id"),
        ] = None,
    ) -> None:
        ci = self._get_ci_context()
        try:
            if bake_settings.ci and not ci.is_ci:
                raise RefusedEventsError([NO_CI_CONTEXT_HINT])
            count, commit = record_events(
                self.ctx, DEPLOY_EVENTS_DIR, self.bake_data_branch, run_id=run_id, ci=ci
            )
        except RefusedEventsError as refused:
            for problem in refused.problems:
                console.error(problem, markup=False)
            console.error("Recorded none of the deploy events.", markup=False)
            raise typer.Exit(1) from None
        branch = self.bake_data_branch
        if count == 0:
            message = f"No deploy event in {DEPLOY_EVENTS_DIR}/ to record."
        elif self.ctx.dry_run:
            message = f"Would record {count} deploy events on {branch}."
        elif commit is None:
            message = f"{branch} already holds the {count} deploy events."
        else:
            message = f"Recorded {count} deploy events on {branch}."
        console.success(message, markup=False)

    @command(help="Report a month of DORA metrics from the deploy events, then delete old events")
    def deploy_report(
        self,
        month: Annotated[
            str | None,
            typer.Option(help="The month to report, as YYYY-MM [default: the previous month, UTC]"),
        ] = None,
    ) -> None:
        now = datetime.now(UTC)
        try:
            period = month_period(month, now)
        except ValueError as exc:
            raise typer.BadParameter(str(exc), param_hint="--month") from exc
        stored = read_events(self.ctx, self.bake_data_branch)
        for warning in stored.warnings:
            console.warning(warning, markup=False)
        fix_window = timedelta(days=self.deploy_events_fix_window_days)
        ci = self._get_ci_context()
        _publish(
            render_report(
                stored.events.values(), period, fix_window, now, self._get_production_envs()
            ),
            ci.summary_file(),
            dry_run=self.ctx.dry_run,
        )
        if stored.tip is None:
            return
        cutoff = now - timedelta(days=self.deploy_events_keep_days)
        old = old_event_paths(stored.events, cutoff)
        if not old:
            return
        if self.ctx.dry_run:
            console.info(f"Would delete {len(old)} events older than {cutoff:%Y-%m-%d}")
            return
        write_data_branch(
            self.ctx,
            self.bake_data_branch,
            message=f"chore(deploy-events): delete events older than {cutoff:%Y-%m-%d}",
            delete=old.__contains__,
            identity=ci.committer,
        )
        console.success(f"Deleted {len(old)} events older than {cutoff:%Y-%m-%d}")

    def _with_deploy_event(
        self,
        steps: Steps[Step],
        command: DeployCommand,
        env: str,
        version: str | None,
        *,
        dry_run: bool = False,
    ) -> Steps[Step]:
        recorder = _Recorder(self, env, version, dry_run)
        if command == "deploy":
            return self._with_deployed_event(steps, recorder)
        return self._with_check_event(steps, recorder)

    def _with_deployed_event(self, steps: Steps[Step], recorder: _Recorder) -> Steps[Step]:
        part_one = tuple(name for name, step in steps.items() if step.at != SETTLE_PHASE)
        for name, step in steps.items():
            if step.at == SETTLE_PHASE:
                steps.replace(name, run=_noting_failure(step.run, recorder.settle_failed))
        return steps.add(
            {
                RECORD_STEP: Step(
                    lambda: recorder.record("deployed"),
                    at=_record_phase(steps),
                    after=part_one,
                    help="Record the deployed event in deploy-events/ (in CI only)",
                )
            }
        )

    def _with_check_event(self, steps: Steps[Step], recorder: _Recorder) -> Steps[Step]:
        if list(steps) == [NO_CHECKS_STEP]:
            return steps
        checks = tuple(steps)
        for name in checks:
            noted = partial(recorder.note_check_failed, name)
            steps.replace(name, run=_noting_failure(steps[name].run, noted))
        return steps.add(
            {
                RECORD_STEP: Step(
                    recorder.check_result,
                    at=steps.phases[-1] if steps.phases else None,
                    after=checks,
                    help="Record the check result in deploy-events/ (in CI only)",
                )
            }
        )

    def _new_deploy_event(
        self, kind: EventKind, env: str, version: str | None, ci: CiContext
    ) -> tuple[DeployEvent, dict[str, str]]:
        run = ci.run()
        unreadable: dict[str, str] = dict(run.unreadable)

        def read(field: str, value: Callable[[], str], check: Callable[[str], str]) -> str:
            if field in unreadable:
                return ""
            try:
                return check(value())
            except Exception as exc:
                unreadable[field] = str(exc)
                return ""

        def given(field: str, check: Callable[[str], str]) -> str:
            return read(field, lambda: getattr(run, field), check)

        repo = given("repo", check_repo)
        run_id = given("run_id", check_number)
        event_name = given("event_name", check_event_name)
        # a URL naming a repo or run the event lacks would fail the event's own check
        named_run = run.run_url and repo and run_id
        # stored as SemVer whatever the stack, so PyPI's 1.0b2 and npm's 1.0.0-beta.2 agree
        stored_version = None if version is None else _semver_normalize(version)
        event = DeployEvent(
            repo=repo,
            unit=self._get_deploy_unit(),
            env=env,
            version=stored_version,
            sha=read("sha", lambda: ci.pull_request_head_sha() or _checked_out_sha(), check_sha),
            ref=given("ref", check_ref),
            event_name=event_name,
            from_pull_request=ci.is_pull_request(event_name) if event_name else None,
            kind=kind,
            time=datetime.now(UTC).replace(microsecond=0),
            run_id=run_id,
            run_attempt=given("run_attempt", check_number),
            run_url=given("run_url", check_run_url) if named_run else "",
            production=env in self._get_production_envs() and not is_pre_release(stored_version),
        )
        return event, unreadable

    def _with_lead_time(
        self, event: DeployEvent, ci: CiContext
    ) -> tuple[DeployEvent, tuple[str, ...]]:
        # a pull request's changes are counted when main deploys them
        if event.kind != "deployed" or event.from_pull_request:
            return event, ()
        shipped = shipped_changes(
            self.ctx,
            head=event.sha,
            unit=event.unit,
            env=event.env,
            branch=self.bake_data_branch,
            pull_request_ref=ci.pull_request_ref,
            production=event.production,
        )
        return DeployEvent.model_validate(
            event.model_dump()
            | {
                "range_start": shipped.range_start,
                "fixes": shipped.fixes,
                "changes": shipped.changes,
                "lead_time_source": GIT_LEAD_TIME,
            }
        ), shipped.warnings
