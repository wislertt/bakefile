import dataclasses
import os
import subprocess
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any, ClassVar, Generic, Self, TypeVar

import typer

from bake import Context, Skip, Step, StepOutcome, Steps, Warn, command, console
from bake.steps.steps import StepFunction
from bake.ui.run.step import exit_code_of
from bakelib.spaces.base._versioning import semver_normalize
from bakelib.spaces.base.ci_context import CiContext
from bakelib.spaces.base.deployable import (
    DEPLOY_PHASE,
    NO_CHECKS_STEP,
    POST_DEPLOY_PHASE,
    PRE_DEPLOY_PHASE,
    DeployCommand,
    _DeployableSpace,
    _DeployUnitSpace,
    require_steps,
)
from bakelib.utils.data_branch import run_git
from bakelib.utils.deploy_units import ENV__BAKE_DECLARED_DEPLOY_UNITS, require_valid_deploy_units

from .changes import shipped_changes
from .event import (
    GIT_LEAD_TIME,
    MAX_EVENT_BYTES,
    DeployEvent,
    EventKind,
    EventSource,
    check_event_name,
    check_number,
    check_ref,
    check_repo,
    check_run_id,
    check_run_url,
    check_sha,
    is_pre_release,
)
from .record import push_event
from .source import has_tracked_changes, pending_folder, recording_context

DATA_BRANCH = "bake-data"
RECORD_STEP = "record-event"
SpaceT = TypeVar("SpaceT", bound=_DeployUnitSpace)
# the event fields shipped_changes reads
LEAD_TIME_FIELDS = frozenset({"sha"})


def _checked_out_sha(ctx: Context) -> str:
    return (run_git(ctx, "rev-parse", "HEAD", check=True).stdout or "").strip()


def noting_failure(
    run: StepFunction,
    on_failure: Callable[[], None],
    on_run: Callable[[], None] = lambda: None,
) -> StepFunction:
    def wrapped() -> StepOutcome | subprocess.CompletedProcess[Any] | None:
        try:
            outcome = run()
        except BaseException as exc:
            if not isinstance(exc, KeyboardInterrupt):
                on_run()
                # typer.Exit(0) ends a step that passed
                if exit_code_of(exc) != 0:
                    on_failure()
            raise
        # a skipped check checked nothing
        if not isinstance(outcome, Skip):
            on_run()
        return outcome

    return wrapped


def new_deploy_event(
    ctx: Context,
    ci: CiContext,
    kind: EventKind,
    *,
    unit: str,
    env: str,
    version: str | None,
    production: bool,
) -> tuple[DeployEvent, dict[str, str]]:
    run = ci.run()
    unreadable: dict[str, str] = dict(run.unreadable)

    def read(field: str, value: Callable[[], str], check: Callable[[str], str]) -> str:
        try:
            return check(value())
        except Exception as exc:
            unreadable[field] = str(exc)
            return ""

    def given(field: str, check: Callable[[str], str]) -> str:
        value: str = getattr(run, field)
        # an empty value is one the CI does not give; a context that should give it says so
        return read(field, lambda: value, check) if value else ""

    repo = given("repo", check_repo)
    run_id = given("run_id", check_run_id)
    event_name = given("event_name", check_event_name)
    # a URL naming a repo or run the event lacks would fail the event's own check
    named_run = run.run_url and repo and run_id
    event = DeployEvent(
        repo=repo,
        unit=unit,
        env=env,
        version=version,
        sha=read("sha", lambda: ci.pull_request_head_sha() or _checked_out_sha(ctx), check_sha),
        ref=given("ref", check_ref),
        event_name=event_name,
        from_pull_request=ci.from_pull_request(event_name),
        kind=kind,
        time=datetime.now(UTC).replace(microsecond=0),
        run_id=run_id,
        run_attempt=given("run_attempt", check_number),
        run_url=given("run_url", check_run_url) if named_run else "",
        production=production,
    )
    return event, unreadable


# what the unit's and the root's record steps share
@dataclasses.dataclass(kw_only=True)
class EventRecorder(Generic[SpaceT]):
    space: SpaceT
    source: EventSource
    ci: CiContext
    dry_run: bool = False
    dirty: bool = False
    status_unread: bool = False
    lock: threading.Lock = dataclasses.field(default_factory=threading.Lock)
    failed: set[str] = dataclasses.field(default_factory=set)
    ran: set[str] = dataclasses.field(default_factory=set)

    def read_status(self) -> Self:
        if self.space.ctx.dry_run or self.dry_run:
            return self
        # before any step runs, so a deploy step that writes a tracked file does not count
        dirty = has_tracked_changes(self.space.ctx)
        # an unread tree counts as dirty, so it never claims a lead time its sha may not hold
        self.dirty = dirty is not False
        self.status_unread = dirty is None
        return self

    def dry_run_skip(self) -> Skip | None:
        if self.space.ctx.dry_run or self.dry_run:
            return Skip("a dry run records no event")
        return None

    def check_skip(self) -> Skip | None:
        if skip := self.dry_run_skip():
            return skip
        return None if self.ran else Skip("no check ran")

    def _note(self, names: set[str], name: str) -> None:
        with self.lock:
            names.add(name)

    def with_check_record(
        self, steps: Steps[Step], record: StepFunction, *, help: str
    ) -> Steps[Step]:
        checks = tuple(steps)
        for name in checks:
            failed = partial(self._note, self.failed, name)
            ran = partial(self._note, self.ran, name)
            steps.replace(name, run=noting_failure(steps[name].run, failed, ran))
        return steps.add(
            {
                RECORD_STEP: Step(
                    record,
                    at=steps.phases[-1] if steps.phases else None,
                    after=checks,
                    # kept when -n --include runs one check on its own
                    companion=True,
                    help=help,
                )
            }
        )


@dataclasses.dataclass(kw_only=True)
class _Recorder(EventRecorder["UnitDeployEventsSpace"]):
    env: str
    version: str | None
    post_deploy_recorded: bool = False
    deploy_failure_recorded: bool = False

    def record(self, kind: EventKind, **fields: object) -> StepOutcome | None:
        if skip := self.dry_run_skip():
            return skip
        ci = self.ci
        try:
            event, unreadable = self.space._new_deploy_event(kind, self.env, self.version, ci)
            event = DeployEvent.model_validate(
                event.model_dump() | {"source": self.source, "dirty": self.dirty} | fields
            )
        except Exception as exc:
            return Warn(f"Recorded no {kind} event: {exc}")
        warnings = [f"The {kind} event has an empty {f}: {why}" for f, why in unreadable.items()]
        if self.status_unread:
            warnings.append(f"The {kind} event records dirty: git status failed")
        # a dirty tree's changes are not in its base commit, so it has no lead time
        if not self.dirty and not LEAD_TIME_FIELDS & unreadable.keys():
            event = self._with_lead_time(event, warnings)
        try:
            warnings += push_event(
                self.space.ctx,
                self.space.bake_data_branch,
                event,
                pending=pending_folder(self.space.ctx) if self.source == "local" else None,
                identity=ci.committer,
            )
        except Exception as exc:
            return Warn(f"Recorded no {kind} event: {exc}")
        return Warn("; ".join(warnings)) if warnings else None

    def _with_lead_time(self, event: DeployEvent, warnings: list[str]) -> DeployEvent:
        try:
            timed, notes = self.space._with_lead_time(event, self.ci)
        except Exception as exc:
            warnings.append(f"The {event.kind} event has no lead time: {exc}")
            return event
        size = len(timed.to_json().encode())
        if size > MAX_EVENT_BYTES:
            warnings.append(
                f"The {event.kind} event has no lead time: its {len(timed.changes)} changes "
                f"make it {size} bytes, over the {MAX_EVENT_BYTES} a reader accepts"
            )
            return event
        warnings += [f"The {event.kind} event's lead time: {note}" for note in notes]
        return timed

    def _warn_on(self, kind: EventKind) -> None:
        outcome = self.record(kind)
        if isinstance(outcome, Warn):
            console.warning(outcome.message, markup=False)

    def post_deploy_failed(self) -> None:
        # parallel post-deploy steps may fail together: the release failed once
        with self.lock:
            if self.post_deploy_recorded:
                return
            self.post_deploy_recorded = True
        self._warn_on("check-failed")

    def deploy_failed(self) -> None:
        # a failed deploy that still reached users counts as a release that failed
        with self.lock:
            if self.deploy_failure_recorded:
                return
            self.deploy_failure_recorded = True
        self._warn_on("deployed")
        self._warn_on("check-failed")

    def check_result(self) -> StepOutcome | None:
        if skip := self.check_skip():
            return skip
        return self.record(
            "check-failed" if self.failed else "check-passed",
            checks=sorted(self.ran),
            failed_checks=sorted(self.failed),
        )


def _record_phase(steps: Steps[Step]) -> str | None:
    if POST_DEPLOY_PHASE in steps.phases:
        return POST_DEPLOY_PHASE
    return steps.phases[-1] if steps.phases else None


# one declaration, so an override on either Space reaches both in any base order
class StorageBranchSetting:
    bake_data_branch: ClassVar[str] = DATA_BRANCH


class UnitDeployEventsSpace(_DeployableSpace, StorageBranchSetting):
    # a failed deploy phase can still change what users see, as a partial apply does
    deploy_failure_reaches_users: ClassVar[bool] = False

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
        own = sorted(require_valid_deploy_units(self._get_own_deploy_units()))
        for unit in own:
            if unit in named:
                console.row(unit, "declared by the root bakebook")
                continue
            # plain, since GitHub shows a style's ANSI codes in an annotation
            console.error(
                f"{unit}  not declared by the root bakebook, "
                "which check-regressed-in reads "
                f"(it declares: {', '.join(named) or 'none'}): "
                "add it to deploy_units= of this bakebook's SubBakebook entry",
                **console.VERBATIM,
            )
        if not set(own) <= set(named):
            raise typer.Exit(1)

    def _with_deploy_event(
        self,
        steps: Steps[Step],
        command: DeployCommand,
        env: str,
        version: str | None,
        *,
        dry_run: bool = False,
    ) -> Steps[Step]:
        require_steps(steps, command)
        source, ci = recording_context(self.ctx, self._get_ci_context())
        recorder = _Recorder(
            space=self, source=source, ci=ci, dry_run=dry_run, env=env, version=version
        ).read_status()
        if command == "deploy":
            return self._with_deployed_event(steps, recorder)
        return self._with_check_event(steps, recorder)

    def _with_deployed_event(self, steps: Steps[Step], recorder: _Recorder) -> Steps[Step]:
        post_deploy = tuple(name for name, step in steps.items() if step.at == POST_DEPLOY_PHASE)
        before_event = tuple(name for name in steps if name not in post_deploy)
        for name, step in steps.items():
            if name in post_deploy:
                steps.replace(name, run=noting_failure(step.run, recorder.post_deploy_failed))
            elif self.deploy_failure_reaches_users and step.at != PRE_DEPLOY_PHASE:
                steps.replace(name, run=noting_failure(step.run, recorder.deploy_failed))
        steps.add(
            {
                RECORD_STEP: Step(
                    lambda: recorder.record("deployed"),
                    # deploy too: a job that uploads and stops there has still deployed
                    tier=tuple(t for t in (DEPLOY_PHASE, POST_DEPLOY_PHASE) if t in steps.tiers),
                    at=_record_phase(steps),
                    after=before_event,
                    help="Push the deployed event to the storage branch",
                )
            }
        )
        for name in post_deploy:
            steps.extend(name, after=RECORD_STEP)
        return steps

    def _with_check_event(self, steps: Steps[Step], recorder: _Recorder) -> Steps[Step]:
        if list(steps) == [NO_CHECKS_STEP]:
            return steps
        return recorder.with_check_record(
            steps, recorder.check_result, help="Push the check result to the storage branch"
        )

    def _new_deploy_event(
        self, kind: EventKind, env: str, version: str | None, ci: CiContext
    ) -> tuple[DeployEvent, dict[str, str]]:
        # stored as SemVer whatever the stack, so PyPI's 1.0b2 and npm's 1.0.0-beta.2 agree
        stored_version = None if version is None else semver_normalize(version)
        return new_deploy_event(
            self.ctx,
            ci,
            kind,
            unit=self._get_deploy_unit(),
            env=env,
            version=stored_version,
            production=env in self._get_production_envs() and not is_pre_release(stored_version),
        )

    def _with_lead_time(
        self, event: DeployEvent, ci: CiContext
    ) -> tuple[DeployEvent, tuple[str, ...]]:
        # a pull request's changes are counted when main deploys them
        if event.kind != "deployed" or event.from_pull_request:
            return event, ()
        lookup = None
        # one API call per shipped commit, so only a release pays for it
        if event.production:
            lookup = ci.pull_request_lookup(self.ctx, repo=event.repo, ref=event.ref)
        shipped = shipped_changes(
            self.ctx,
            head=event.sha,
            unit=event.unit,
            env=event.env,
            branch=self.bake_data_branch,
            pull_request_ref=ci.pull_request_ref,
            production=event.production,
            pull_requests=lookup,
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
