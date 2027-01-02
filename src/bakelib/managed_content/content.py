from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

import typer

from bake.ui import console

from .engine import (
    LOCK_FILE,
    BlockCheck,
    LockEntry,
    ManagedContentError,
    ManagedFile,
    Plan,
    Template,
    WrittenFile,
    apply_plan,
    drop_detached,
    load_templates,
    plan_sync,
    proven_blocks,
    read_file,
    read_lock,
    relock,
    write_lock,
    written_from_lock,
)
from .view import draw_blocks, draw_index

EXIT_DRIFT = 1
EXIT_ERROR = 2


@contextmanager
def exit_on_error() -> Generator[None]:
    try:
        yield
    except ManagedContentError as e:
        console.error(str(e), markup=False)
        raise typer.Exit(EXIT_ERROR) from e


def _report_errors(plan: Plan, *, lock_written: bool) -> None:
    for note in plan.relock_notes if lock_written else ():
        console.warning(note, markup=False)
    for error in plan.errors:
        console.error(error, markup=False)
    written = f"only {LOCK_FILE} written, to record your block edits"
    console.error(written if lock_written else "nothing written", markup=False)
    raise typer.Exit(EXIT_ERROR)


@dataclass(frozen=True)
class ManagedContent:
    root: Path
    managed_files: Mapping[str, ManagedFile]
    values: Mapping[str, object]
    checks: Mapping[str, BlockCheck] = field(default_factory=dict)
    # lock entries kept as they are, their files neither written, deleted nor reported
    untouched: frozenset[str] = frozenset()

    # as the next sync leaves the file, its block edits included
    def text_of(self, path: str) -> str:
        templates = load_templates({path: self.managed_files[path]}, self.values)
        locked = self._readable_lock()
        entries = {path: locked[path]} if path in locked else {}
        plan = plan_sync(self.root, templates, entries, force=True)
        return plan.writes.get(path) or read_file(self.root, path) or ""

    def locked_blocks(self, path: str) -> Mapping[str, str]:
        entry = self._readable_lock().get(path)
        return entry.editable if entry else {}

    def changed_since_lock(self, path: str, text: str) -> bool:
        entry = self._readable_lock().get(path)
        return entry is not None and not entry.matches(text)

    def _readable_lock(self) -> dict[str, LockEntry]:
        try:
            return read_lock(self.root)
        except ManagedContentError:
            # only `lock` may rebuild it, and the command that runs next says so
            return {}

    def lock(self, *, dry_run: bool, rebuild: bool = False) -> None:
        with exit_on_error():
            templates = load_templates(self.managed_files, self.values)
            try:
                locked = read_lock(self.root)
            except ManagedContentError:
                if not rebuild:
                    raise
                console.warning(f"{LOCK_FILE} does not parse, rebuilding it from the files")
                locked = {}
            locked, notes = drop_detached(locked, self.managed_files)
            entries, unknown_notes = relock(self.root, templates, locked)
            for note in [*notes, *unknown_notes]:
                console.warning(note, markup=False)
            if dry_run:
                return
            if write_lock(self.root, entries):
                console.row(LOCK_FILE, "written")

    def sync(self, *, dry_run: bool, force: bool) -> None:
        plan = self._plan(force=force, record_edits=not dry_run)
        for note in plan.notes:
            console.warning(note, markup=False)
        width = max(map(len, (*plan.writes, *plan.deletes)), default=0)
        if dry_run:
            for path in plan.writes:
                console.row(path, "would write", status="planned", name_width=width)
            for path in plan.deletes:
                console.row(path, "would delete", status="planned", name_width=width)
            return
        apply_plan(self.root, plan)
        for path in plan.writes:
            console.row(path, "written", name_width=width)
        for path in plan.deletes:
            console.row(path, "deleted, no Space produces it", name_width=width)
        if write_lock(self.root, plan.lock) and not plan.changes:
            console.row(LOCK_FILE, "written")
        if not plan.changes:
            console.success("managed content up to date")

    def check(self) -> None:
        plan = self._plan(force=False)
        if not plan.changes:
            console.success("managed content up to date")
            return
        for path in plan.writes:
            console.error(f"{path}: drift, differs from what its Spaces write now", markup=False)
        for path in plan.deletes:
            console.error(f"{path}: drift, no Space produces it any more", markup=False)
        console.error("run `bake mc sync` to update managed content", markup=False)
        raise typer.Exit(EXIT_DRIFT)

    def view(self, path: str | None) -> None:
        with exit_on_error():
            templates = load_templates(self.managed_files, self.values)
            if path is None:
                self._list_files(templates)
                return
            path = self._managed_path(path)
            template = templates[path]
            if not template.blocks:
                console.info(f"{path}: no editable block; bake owns every line", markup=False)
                return
            text = read_file(self.root, path)
            reading = template.read(text) if text is not None else None
            if text is None or reading is None:
                written = self._as_bake_writes_it(path, template, text)
                text, spans = written.text, written.spans
            else:
                spans = reading.spans
            for line in draw_blocks(text, spans):
                console.text(line, stderr=False)

    def _as_bake_writes_it(self, path: str, template: Template, current: str | None) -> WrittenFile:
        entry = read_lock(self.root).get(path)
        if current is not None and entry is not None:
            proven = proven_blocks(template, current, entry)
            if proven is not None:
                console.info(
                    f"{path}: its template changed since {LOCK_FILE} was written. "
                    f"This is the file as bake would write it, your block edits included.",
                    markup=False,
                )
                return written_from_lock(template, replace(entry, editable=proven))
        written = written_from_lock(template, entry)
        if current is None:
            console.info(
                f"{path}: does not exist yet. This is the file as bake would write it.",
                markup=False,
            )
        else:
            console.warning(
                f"{path}: has changes outside its editable blocks: "
                f"{template.first_mismatch(current).text}. "
                f"This is the file as bake {written.wrote} it.",
                markup=False,
            )
        return written

    def _list_files(self, templates: Mapping[str, Template]) -> None:
        counts = {
            path: len(templates[path].blocks) if path in templates else None
            for path in self.managed_files
        }
        for line in draw_index(counts):
            console.text(line, stderr=False)

    def _managed_path(self, path: str) -> str:
        root, given = self.root.resolve(), (self.root / path).resolve()
        if given.is_relative_to(root):
            # as the keys are written: relative to the root, with forward slashes
            path = given.relative_to(root).as_posix()
        managed_file = self.managed_files.get(path)
        if managed_file is None:
            raise ManagedContentError(
                f"{path}: not a managed file; `bake mc view` lists the managed files"
            )
        if managed_file.detached:
            raise ManagedContentError(f"{path}: detached, bake no longer manages it")
        return path

    def _plan(self, *, force: bool, record_edits: bool = False) -> Plan:
        with exit_on_error():
            templates = load_templates(self.managed_files, self.values)
            as_locked = read_lock(self.root)
            locked, notes = drop_detached(as_locked, self.managed_files)
            kept = {path: entry for path, entry in locked.items() if path in self.untouched}
            planned = {path: entry for path, entry in locked.items() if path not in kept}
            plan = plan_sync(self.root, templates, planned, force=force, checks=self.checks)
            plan.lock.update(kept)
            plan.notes[:0] = notes
        if plan.errors:
            record = record_edits and bool(plan.relocked)
            lock_written = record and write_lock(self.root, {**as_locked, **plan.relocked})
            _report_errors(plan, lock_written=lock_written)
        return plan
