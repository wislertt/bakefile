import contextlib
import os
import tempfile
import time
import uuid
from collections.abc import Sequence
from pathlib import Path

from bake import Context
from bakelib.utils.data_branch import (
    DEFAULT_IDENTITY,
    CommitIdentity,
    ExistingPathsError,
    PushOutcomeUnknownError,
    write_data_branch,
)

from .event import MAX_EVENT_BYTES, OLDER_FORMAT, DeployEvent, OlderFormatError

STORAGE_FOLDER = "deploys"
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
NO_VALUE = "none"
# under the clone's common git dir, so every worktree of a clone shares it and git never tracks it
PENDING_FOLDER = Path("bake", "deploy-events")
PENDING_SUFFIX = ".json"
PARTIAL_SUFFIX = ".tmp"
# a writer renames its partial file within a second, so an hour old one was left by a crash
STALE_PARTIAL_SECONDS = 3600


def count_phrase(count: int) -> str:
    return f"{count} deploy event{'' if count == 1 else 's'}"


def older_format_notes(count: int) -> list[str]:
    if not count:
        return []
    return [f"skipped {count_phrase(count)} {OLDER_FORMAT}"]


def _commit_message(added: Sequence[str], _removed: Sequence[str]) -> str:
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


def _save(folder: Path, event: DeployEvent) -> Path:
    if folder.is_symlink() or folder.parent.is_symlink():
        raise OSError(f"{folder} or a folder above it is a symlink")
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{event.time.strftime(STAMP_FORMAT)}-{uuid.uuid4().hex}"
    partial = folder / f".{name}{PARTIAL_SUFFIX}"
    with partial.open("x", encoding="utf-8", newline="\n") as file:
        file.write(event.to_json())
    # renamed in place, so a writer in another worktree never reads half a file
    path = folder / f"{name}{PENDING_SUFFIX}"
    os.replace(partial, path)
    return path


class _Batch:
    def __init__(self) -> None:
        self.events: dict[str, DeployEvent] = {}
        self.files: dict[str, list[Path]] = {}
        self.warnings: list[str] = []

    def add(self, event: DeployEvent, path: Path | None) -> None:
        stored = storage_path(event)
        held = self.events.setdefault(stored, event)
        if held != event:
            self.warnings.append(f"Kept {path}: another event goes to {stored}")
            return
        self.files.setdefault(stored, []).extend([path] if path is not None else [])

    def read_pending(self, folder: Path) -> None:
        stale = time.time() - STALE_PARTIAL_SECONDS
        for partial in folder.glob(f".*{PARTIAL_SUFFIX}"):
            with contextlib.suppress(OSError):
                if partial.lstat().st_mtime < stale:
                    partial.unlink()
        older = 0
        for path in sorted(folder.glob(f"*{PENDING_SUFFIX}")):
            try:
                event = _read(path)
            except OlderFormatError:
                older += 1
                continue
            except (OSError, ValueError) as exc:
                self.warnings.append(f"Kept {path}, which is not a deploy event: {exc}")
                continue
            self.add(event, path)
        if older:
            self.warnings.append(f"Kept {count_phrase(older)} {OLDER_FORMAT} in {folder}")

    def drop(self, paths: Sequence[str]) -> None:
        for path in paths:
            del self.events[path]
            files = self.files.pop(path, [])
            what = f"Kept {', '.join(map(str, files))}" if files else "Lost an event"
            self.warnings.append(f"{what}: the branch holds another event at {path}")


def _write(ctx: Context, branch: str, batch: _Batch, identity: CommitIdentity) -> None:
    with tempfile.TemporaryDirectory(prefix="bake-deploy-events-") as scratch:
        add: dict[str, Path] = {}
        for number, (path, event) in enumerate(sorted(batch.events.items())):
            # the validated event, so the branch holds only what the schema reads
            local = Path(scratch) / f"{number}.json"
            local.write_text(event.to_json(), encoding="utf-8", newline="\n")
            add[path] = local
        write_data_branch(
            ctx,
            branch,
            folder=STORAGE_FOLDER,
            message=_commit_message,
            add=add,
            identity=identity,
            overwrite=False,
        )


def _named(events: Sequence[DeployEvent]) -> str:
    return f"the {events[0].kind} event" if len(events) == 1 else count_phrase(len(events))


def _save_pending(batch: _Batch, pending: Path, events: Sequence[DeployEvent]) -> list[DeployEvent]:
    unsaved = list(events)
    try:
        for event in events:
            _save(pending, event)
            unsaved.remove(event)
    except OSError as exc:
        batch.warnings.append(f"Kept no copy of {_named(unsaved)}: {exc}")
    if len(unsaved) < len(events):
        batch.read_pending(pending)
    return unsaved


def _write_once_dropping_held(
    ctx: Context, branch: str, batch: _Batch, identity: CommitIdentity
) -> None:
    try:
        _write(ctx, branch, batch, identity)
    except ExistingPathsError as held:
        batch.drop(held.paths)
        if batch.events:
            _write(ctx, branch, batch, identity)


def _not_pushed(
    batch: _Batch,
    pending: Path | None,
    unsaved: Sequence[DeployEvent],
    branch: str,
    exc: Exception,
) -> list[str]:
    warnings: list[str] = []
    kept = [file for files in batch.files.values() for file in files]
    if kept:
        warnings.append(
            f"Kept {count_phrase(len(kept))} in {pending} for the next deploy or "
            f"check-deploy in this clone to push: {exc}"
        )
    if unsaved and isinstance(exc, PushOutcomeUnknownError):
        warnings.append(f"Unknown whether {_named(unsaved)} reached {branch}: {exc}")
    elif unsaved:
        they = "it" if len(unsaved) == 1 else "they"
        warnings.append(f"Lost {_named(unsaved)}, as {they} did not reach {branch}: {exc}")
    return warnings


def push_event(
    ctx: Context,
    branch: str,
    event: DeployEvent,
    *,
    pending: Path | None = None,
    identity: CommitIdentity = DEFAULT_IDENTITY,
) -> list[str]:
    return push_events(ctx, branch, [event], pending=pending, identity=identity)


def push_events(
    ctx: Context,
    branch: str,
    events: Sequence[DeployEvent],
    *,
    pending: Path | None = None,
    identity: CommitIdentity = DEFAULT_IDENTITY,
) -> list[str]:
    batch = _Batch()
    unsaved = list(events) if pending is None else _save_pending(batch, pending, events)
    for event in unsaved:
        batch.add(event, None)
    try:
        _write_once_dropping_held(ctx, branch, batch, identity)
    except Exception as exc:
        batch.warnings += _not_pushed(batch, pending, unsaved, branch, exc)
        return batch.warnings
    for files in batch.files.values():
        for file in files:
            file.unlink(missing_ok=True)
    return batch.warnings
