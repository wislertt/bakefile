import tempfile
from pathlib import Path

from bake import Context
from bakelib.utils.data_branch import DEFAULT_IDENTITY, CommitIdentity, write_data_branch

from .event import MAX_EVENT_BYTES, DeployEvent

STORAGE_FOLDER = "deploys"
NO_VALUE = "none"


class RefusedEventsError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def storage_path(event: DeployEvent) -> str:
    stamp = event.time.strftime("%Y%m%dT%H%M%SZ")
    version = event.version or NO_VALUE
    run_id = event.run_id or NO_VALUE
    return f"{STORAGE_FOLDER}/{event.env}/{stamp}-{version}-{event.kind}-{run_id}.json"


def _read(path: Path) -> DeployEvent:
    if path.is_symlink():
        raise ValueError("it is a symlink")
    if not path.is_file():
        raise ValueError("it is not a regular file")
    size = path.stat().st_size
    if size > MAX_EVENT_BYTES:
        raise ValueError(f"a deploy event is at most {MAX_EVENT_BYTES} bytes, not {size}")
    return DeployEvent.from_json(path.read_bytes())


def read_events(folder: Path, run_id: str | None = None) -> dict[str, DeployEvent]:
    events: dict[str, DeployEvent] = {}
    sources: dict[str, Path] = {}
    problems: list[str] = []
    for path in sorted(folder.iterdir()):
        try:
            event = _read(path)
        except ValueError as exc:
            problems.append(f"Refused {path}: {exc}")
            continue
        if run_id is not None and event.run_id != run_id:
            problems.append(f"Refused {path}: its run_id {event.run_id!r} is not run {run_id}")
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
    identity: CommitIdentity = DEFAULT_IDENTITY,
) -> tuple[int, str | None]:
    if folder.is_symlink():
        raise RefusedEventsError([f"Refused {folder}: it is a symlink"])
    if not folder.is_dir():
        return 0, None
    events = read_events(folder, run_id)
    if not events:
        return 0, None
    with tempfile.TemporaryDirectory(prefix="bake-deploy-events-") as scratch:
        add: dict[str, Path] = {}
        for number, (path, event) in enumerate(sorted(events.items())):
            # the validated event, so the branch holds only what the schema reads
            local = Path(scratch) / f"{number}.json"
            local.write_text(event.to_json(), encoding="utf-8", newline="\n")
            add[path] = local
        commit = write_data_branch(
            ctx,
            branch,
            message=f"chore(deploy-events): record {len(add)} deploy events",
            add=add,
            identity=identity,
        )
    return len(add), commit
