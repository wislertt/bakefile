from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import typer

from bake.ui import console

from .engine import (
    LOCK_FILE,
    BlockCheck,
    ManagedContentError,
    ManagedFile,
    Plan,
    Template,
    WrittenFile,
    apply_plan,
    drop_detached,
    load_templates,
    plan_sync,
    read_file,
    read_lock,
    relock,
    write_lock,
    written_from_lock,
)
from .view import draw_blocks

EXIT_DRIFT = 1
EXIT_ERROR = 2


@contextmanager
def exit_on_error() -> Generator[None]:
    try:
        yield
    except ManagedContentError as e:
        console.error(str(e), markup=False)
        raise typer.Exit(EXIT_ERROR) from e


def _report_errors(plan: Plan) -> None:
    if not plan.errors:
        return
    for error in plan.errors:
        console.error(error, markup=False)
    console.error("nothing written", markup=False)
    raise typer.Exit(EXIT_ERROR)


@dataclass(frozen=True)
class ManagedContent:
    root: Path
    managed_files: Mapping[str, ManagedFile]
    values: Mapping[str, object]
    checks: Mapping[str, BlockCheck] = field(default_factory=dict)
    # lock entries kept as they are, their files neither written, deleted nor reported
    untouched: frozenset[str] = frozenset()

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
            for note in notes:
                console.warning(note, markup=False)
            entries = relock(self.root, templates, locked)
            if dry_run:
                return
            if write_lock(self.root, entries):
                console.success(f"{LOCK_FILE}: written", markup=False)

    def sync(self, *, dry_run: bool, force: bool) -> None:
        plan = self._plan(force=force)
        for note in plan.notes:
            console.warning(note, markup=False)
        if dry_run:
            for path in plan.writes:
                console.info(f"would write {path}", markup=False)
            for path in plan.deletes:
                console.info(f"would delete {path}", markup=False)
            return
        apply_plan(self.root, plan)
        for path in plan.writes:
            console.success(f"{path}: written", markup=False)
        for path in plan.deletes:
            console.success(f"{path}: deleted, no Space produces it", markup=False)
        if write_lock(self.root, plan.lock) and not plan.changes:
            console.success(f"{LOCK_FILE}: written", markup=False)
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

    def blocks(self, path: str | None) -> None:
        with exit_on_error():
            templates = load_templates(self.managed_files, self.values)
            if path is None:
                self._list_files(templates)
                return
            path = self._managed_path(path)
            template = templates[path]
            if not template.blocks:
                console.info(f"{path}: no editable block", markup=False)
                return
            text = read_file(self.root, path)
            reading = template.read(text) if text is not None else None
            if text is None or reading is None:
                written = self._as_bake_writes_it(path, template, text)
                text, spans = written.text, written.spans
            else:
                spans = reading.spans
            for line in draw_blocks(text, spans):
                console.echo(line, **console.VERBATIM, soft_wrap=True)

    def _as_bake_writes_it(self, path: str, template: Template, current: str | None) -> WrittenFile:
        written = written_from_lock(template, read_lock(self.root).get(path))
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
        for path in sorted(self.managed_files):
            if path not in templates:
                count = "detached"
            elif (blocks := len(templates[path].blocks)) == 0:
                count = "no editable block"
            else:
                count = f"{blocks} editable block{'s' if blocks > 1 else ''}"
            console.echo(f"{path}: {count}", **console.VERBATIM, soft_wrap=True)

    def _managed_path(self, path: str) -> str:
        root, given = self.root.resolve(), (self.root / path).resolve()
        if given.is_relative_to(root):
            # as the keys are written: relative to the root, with forward slashes
            path = given.relative_to(root).as_posix()
        managed_file = self.managed_files.get(path)
        if managed_file is None:
            raise ManagedContentError(
                f"{path}: not a managed file; `bake mc blocks` lists the managed files"
            )
        if managed_file.detached:
            raise ManagedContentError(f"{path}: detached, bake no longer manages it")
        return path

    def _plan(self, *, force: bool) -> Plan:
        with exit_on_error():
            templates = load_templates(self.managed_files, self.values)
            locked, notes = drop_detached(read_lock(self.root), self.managed_files)
            kept = {path: entry for path, entry in locked.items() if path in self.untouched}
            planned = {path: entry for path, entry in locked.items() if path not in kept}
            plan = plan_sync(self.root, templates, planned, force=force, checks=self.checks)
            plan.lock.update(kept)
            plan.notes[:0] = notes
        _report_errors(plan)
        return plan
