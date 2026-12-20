import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bake import Context
from bakelib.spaces.base.ci_context import NO_CI_CONTEXT, CiContext, CiRun
from bakelib.utils.data_branch import (
    NO_WRITE,
    DataBranchWrite,
    ExistingPathsError,
    write_data_branch,
)

from .event import MAX_EVENT_BYTES, DeployEvent, check_number

STORAGE_FOLDER = "deploys"
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
NO_VALUE = "none"
# a runner's clock may run ahead of the recording job's
MAX_CLOCK_SKEW = timedelta(minutes=5)


class RefusedEventsError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def count_phrase(count: int) -> str:
    return f"{count} deploy event{'' if count == 1 else 's'}"


def _commit_message(added: Sequence[str]) -> str:
    return f"chore(deploy-events): record {count_phrase(len(added))}"


def storage_path(event: DeployEvent) -> str:
    stamp = event.time.strftime(STAMP_FORMAT)
    version = event.version or NO_VALUE
    run_id = event.run_id or NO_VALUE
    folder = f"{STORAGE_FOLDER}/{event.unit}/{event.env}"
    return f"{folder}/{stamp}-{version}-{event.kind}-{run_id}.json"


def _read(path: Path) -> DeployEvent:
    if path.is_symlink():
        raise ValueError("it is a symlink")
    if not path.is_file():
        raise ValueError("it is not a regular file")
    size = path.stat().st_size
    if size > MAX_EVENT_BYTES:
        raise ValueError(f"a deploy event is at most {MAX_EVENT_BYTES} bytes, not {size}")
    return DeployEvent.from_json(path.read_bytes())


def _foreign(event: DeployEvent, ci: CiContext, job: CiRun) -> str | None:
    if event.repo != job.repo:
        return f"its repo {event.repo!r} is not {job.repo!r}"
    if event.run_url and event.run_url.partition(f"/{event.repo}/")[0] != job.server_url:
        return f"its run_url is not on {job.server_url}"
    pull_request = ci.is_pull_request(event.event_name)
    if event.from_pull_request is not None and event.from_pull_request != pull_request:
        return (
            f"its from_pull_request {event.from_pull_request} disagrees with "
            f"event_name {event.event_name!r}"
        )
    return ci.trigger_problem(event.event_name, event.ref)


def _problem(
    event: DeployEvent, run_id: str | None, ci: CiContext, job: CiRun, now: datetime
) -> str | None:
    if event.time > now + MAX_CLOCK_SKEW:
        return f"its time {event.time:%Y-%m-%dT%H:%M:%SZ} is later than now"
    if run_id is not None and event.run_id != run_id:
        return f"its run_id {event.run_id!r} is not run {run_id}"
    return _foreign(event, ci, job) if ci.is_ci else None


def read_staged_events(
    folder: Path,
    run_id: str | None = None,
    *,
    ci: CiContext = NO_CI_CONTEXT,
    now: datetime | None = None,
) -> dict[str, DeployEvent]:
    events: dict[str, DeployEvent] = {}
    sources: dict[str, Path] = {}
    problems: list[str] = []
    job = ci.run()
    now = now or datetime.now(UTC)
    for path in sorted(folder.iterdir()):
        try:
            event = _read(path)
        except ValueError as exc:
            problems.append(f"Refused {path}: {exc}")
            continue
        if problem := _problem(event, run_id, ci, job, now):
            problems.append(f"Refused {path}: {problem}")
            continue
        stored = storage_path(event)
        if stored in events and events[stored] != event:
            problems.append(f"Refused {path}: {sources[stored]} is another event at {stored}")
            continue
        events[stored] = event
        sources[stored] = path
    if problems:
        raise RefusedEventsError(problems)
    return events


def record_events(
    ctx: Context,
    folder: Path,
    branch: str,
    *,
    run_id: str | None = None,
    ci: CiContext = NO_CI_CONTEXT,
) -> tuple[int, DataBranchWrite]:
    if run_id is not None:
        try:
            check_number(run_id)
        except ValueError:
            raise RefusedEventsError([f"Refused --run-id {run_id!r}: not a valid number"]) from None
    if folder.is_symlink():
        raise RefusedEventsError([f"Refused {folder}: it is a symlink"])
    if not folder.is_dir():
        return 0, NO_WRITE
    events = read_staged_events(folder, run_id, ci=ci)
    if not events:
        return 0, NO_WRITE
    with tempfile.TemporaryDirectory(prefix="bake-deploy-events-") as scratch:
        add: dict[str, Path] = {}
        for number, (path, event) in enumerate(sorted(events.items())):
            # the validated event, so the branch holds only what the schema reads
            local = Path(scratch) / f"{number}.json"
            local.write_text(event.to_json(), encoding="utf-8", newline="\n")
            add[path] = local
        try:
            written = write_data_branch(
                ctx,
                branch,
                message=_commit_message,
                add=add,
                identity=ci.committer,
                overwrite=False,
            )
        except ExistingPathsError as held:
            raise RefusedEventsError(
                [
                    f"Refused {path}: {branch} already holds another event at it"
                    for path in held.paths
                ]
            ) from None
    return len(add), written
