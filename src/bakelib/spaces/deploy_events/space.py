import dataclasses
import os
import subprocess
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, ClassVar

from bake import Skip, Step, StepOutcome, Steps, Warn, console
from bake.steps.steps import StepFunction
from bake.ui.run.step import exit_code_of
from bake.utils.settings import bake_settings
from bakelib.spaces.base.deployable import (
    NO_CHECKS_STEP,
    SETTLE_PHASE,
    DeployCommand,
    _DeployableSpace,
)

from .event import DeployEvent, EventKind, is_pre_release

DEPLOY_EVENTS_DIR = Path("deploy-events")
RECORD_STEP = "record-event"


def _checked_out_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def _github(name: str) -> str:
    value = os.environ.get(f"GITHUB_{name}")
    if not value:
        raise ValueError(f"GITHUB_{name} is not set")
    return value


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
        if not bake_settings.github_actions:
            return Skip("events are recorded only on GitHub Actions")
        if self.space.ctx.dry_run or self.dry_run:
            return Skip("a dry run records no event")
        try:
            event = self.space._new_deploy_event(kind, self.env, self.version)
        except Exception as exc:
            return Warn(f"Recorded no {kind} event: {exc}")
        warning = None
        try:
            event = self.space._with_lead_time(event)
        except Exception as exc:
            warning = f"The {kind} event has no lead time: {exc}"
        try:
            _write(event)
        except OSError as exc:
            return Warn(f"Recorded no {kind} event: {exc}")
        return Warn(warning) if warning else None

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


def _write(event: DeployEvent) -> Path:
    DEPLOY_EVENTS_DIR.mkdir(exist_ok=True)
    stamp = event.time.strftime("%Y%m%dT%H%M%SZ")
    path = DEPLOY_EVENTS_DIR / f"{stamp}-{event.env}-{event.version or 'none'}-{event.kind}.json"
    with path.open("x", encoding="utf-8") as file:
        file.write(event.to_json())
    return path


def _record_phase(steps: Steps[Step]) -> str | None:
    phases = steps.phases
    if SETTLE_PHASE in phases[1:]:
        return phases[phases.index(SETTLE_PHASE) - 1]
    return phases[-1] if phases else None


class DeployEventsSpace(_DeployableSpace):
    bake_data_branch: ClassVar[str] = "bake-data"
    deploy_events_keep_days: ClassVar[int] = 183
    deploy_events_fix_window_days: ClassVar[int] = 14

    def _records_deploy_events(self) -> bool:
        return True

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
        if not part_one:
            return steps
        for name, step in list(steps.items()):
            if step.at == SETTLE_PHASE:
                steps.replace(name, run=_noting_failure(step.run, recorder.settle_failed))
        return steps.add(
            {
                RECORD_STEP: Step(
                    lambda: recorder.record("deployed"),
                    at=_record_phase(steps),
                    after=part_one,
                    help="Record the deployed event in deploy-events/ (GitHub Actions only)",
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
                    help="Record the check result in deploy-events/ (GitHub Actions only)",
                )
            }
        )

    def _new_deploy_event(self, kind: EventKind, env: str, version: str | None) -> DeployEvent:
        repo, run_id = _github("REPOSITORY"), _github("RUN_ID")
        return DeployEvent(
            repo=repo,
            env=env,
            version=version,
            sha=_checked_out_sha(),
            ref=_github("REF"),
            event_name=_github("EVENT_NAME"),
            kind=kind,
            time=datetime.now(UTC).replace(microsecond=0),
            run_id=run_id,
            run_attempt=_github("RUN_ATTEMPT"),
            run_url=f"{_github('SERVER_URL')}/{repo}/actions/runs/{run_id}",
            production=env in self._get_production_envs() and not is_pre_release(version),
        )

    def _with_lead_time(self, event: DeployEvent) -> DeployEvent:
        return event
