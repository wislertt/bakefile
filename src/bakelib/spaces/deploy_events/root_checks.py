from collections.abc import Collection, Mapping
from dataclasses import KW_ONLY, dataclass
from typing import TYPE_CHECKING

from bake import Context, Step, StepOutcome, Steps, Warn
from bake.steps.steps import StepsError
from bakelib.spaces.base.deployable import DEFAULT_ENV, NO_CHECKS_STEP

from .capture import EventRecorder, new_deploy_event
from .changes import Git, fetch_storage_tip
from .event import DeployEvent, OlderFormatError
from .record import STORAGE_FOLDER, older_format_notes, push_events, storage_path
from .source import pending_folder, recording_context

if TYPE_CHECKING:
    from .space import RootDeployEventsSpace

_DEPLOYED = "-deployed-"
# a regular file, not a folder, a symlink or a submodule
_FILE_MODES = frozenset({"100644", "100755"})


@dataclass(frozen=True)
class RootCheckStep(Step):
    _: KW_ONLY
    # the Deploy units it checks; None is every unit of _get_deploy_units()
    units: set[str] | None = None


def _covered(step: Step, every: Collection[str]) -> frozenset[str]:
    units = step.units if isinstance(step, RootCheckStep) else None
    return frozenset(every if units is None else units)


def _event_files(git: Git, tip: str, folder: str) -> list[str]:
    # --full-tree: a path is from the git root, not from the bakebook's folder below it
    listed = git.out("ls-tree", "-z", "--full-tree", tip, "--", folder)
    files: list[str] = []
    for entry in filter(None, listed.split("\0")):
        info, _, path = entry.partition("\t")
        if info.split()[0] in _FILE_MODES and _DEPLOYED in path.rpartition("/")[2]:
            files.append(path)
    return files


def _read_event(git: Git, tip: str, path: str) -> DeployEvent:
    read = git.run("cat-file", "blob", f"{tip}:{path}", check=False)
    if read.returncode:
        raise ValueError((read.stderr or "").strip() or f"git exited {read.returncode}")
    return DeployEvent.from_json((read.stdout or "").strip())


def _latest_deploy(
    git: Git, tip: str, unit: str, env: str
) -> tuple[DeployEvent | None, list[str], int]:
    skipped: list[str] = []
    latest: DeployEvent | None = None
    older = 0
    # each name starts with its UTC time, so the latest sorts last
    for path in sorted(_event_files(git, tip, f"{STORAGE_FOLDER}/{unit}/{env}/"), reverse=True):
        try:
            event = _read_event(git, tip, path)
        except OlderFormatError:
            older += 1
            continue
        except ValueError as exc:
            skipped.append(f"Skipped the unreadable deploy event {path}: {exc}")
            continue
        if event.kind == "deployed" and storage_path(event) == path:
            latest = event
            break
    return latest, skipped, older


def latest_deploys(
    ctx: Context, branch: str, units: Collection[str], env: str
) -> tuple[dict[str, DeployEvent], list[str]]:
    git = Git(ctx)
    tip = fetch_storage_tip(git, branch)
    found: dict[str, DeployEvent] = {}
    warnings: list[str] = []
    if tip is None:
        return found, warnings
    older = 0
    for unit in sorted(units):
        event, skipped, older_here = _latest_deploy(git, tip, unit, env)
        warnings += skipped
        older += older_here
        if event is not None:
            found[unit] = event
    return found, [*warnings, *older_format_notes(older)]


@dataclass(kw_only=True)
class _RootRecorder(EventRecorder["RootDeployEventsSpace"]):
    env: str
    covers: Mapping[str, frozenset[str]]

    def record(self) -> StepOutcome | None:
        if skip := self.check_skip():
            return skip
        ctx = self.space.ctx
        checks_of: dict[str, list[str]] = {}
        for name in sorted(self.ran):
            for unit in self.covers[name]:
                checks_of.setdefault(unit, []).append(name)
        try:
            deploys, warnings = latest_deploys(
                ctx, self.space.bake_data_branch, checks_of, self.env
            )
            warnings += [
                f"Recorded no check event for Deploy unit {unit!r}: "
                f"it has no deployed event in Env {self.env}"
                for unit in sorted(checks_of.keys() - deploys.keys())
            ]
            events = [
                self._event(deploys[unit], checks, warnings)
                for unit, checks in sorted(checks_of.items())
                if unit in deploys
            ]
        except Exception as exc:
            return Warn(f"Recorded no check event: {exc}")
        if self.status_unread:
            warnings.append("The check events record dirty: git status failed")
        if events:
            try:
                warnings += push_events(
                    ctx,
                    self.space.bake_data_branch,
                    events,
                    pending=pending_folder(ctx) if self.source == "local" else None,
                    identity=self.ci.committer,
                )
            except Exception as exc:
                return Warn(f"Recorded no check event: {exc}")
        return Warn("; ".join(warnings)) if warnings else None

    def _event(self, deploy: DeployEvent, checks: list[str], warnings: list[str]) -> DeployEvent:
        failed = [name for name in checks if name in self.failed]
        kind = "check-failed" if failed else "check-passed"
        # the deploy it checks gives the version and whether it reached production
        event, unreadable = new_deploy_event(
            self.space.ctx,
            self.ci,
            kind,
            unit=deploy.unit,
            env=self.env,
            version=deploy.version,
            production=deploy.production,
        )
        warnings.extend(
            f"The {deploy.unit} {kind} event has an empty {field}: {why}"
            for field, why in unreadable.items()
        )
        return DeployEvent.model_validate(
            event.model_dump()
            | {
                "source": self.source,
                "dirty": self.dirty,
                "checks": checks,
                "failed_checks": failed,
            }
        )


def with_root_check_events(space: "RootDeployEventsSpace", steps: Steps[Step]) -> Steps[Step]:
    if list(steps) == [NO_CHECKS_STEP]:
        return steps
    every = space._get_deploy_units()
    for name, step in steps.items():
        if isinstance(step, RootCheckStep) and step.units is not None and not step.units:
            raise StepsError(
                f"Check {name!r} names no Deploy unit: name some in units=, "
                "or leave it None to check every unit."
            )
    covers = {name: _covered(step, every) for name, step in steps.items()}
    for name, units in covers.items():
        if unknown := sorted(units - every):
            named = ", ".join(map(repr, unknown))
            raise StepsError(
                f"Check {name!r} names Deploy units this repo lacks: {named}. "
                f"Its units: {', '.join(sorted(every)) or 'none'}."
            )
    source, ci = recording_context(space.ctx, space._get_ci_context())
    recorder = _RootRecorder(
        space=space,
        source=source,
        ci=ci,
        env=space._selected_env() or DEFAULT_ENV,
        covers=covers,
    ).read_status()
    return recorder.with_check_record(
        steps,
        recorder.record,
        help="Push a check result per covered Deploy unit to the storage branch",
    )
