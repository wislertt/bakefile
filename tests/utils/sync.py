import contextlib
from collections.abc import Generator
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace
from tests.utils.cli import exit_code
from tests.utils.misc import write_pyproject


@contextlib.contextmanager
def in_project(project: Path) -> Generator[None]:
    project.mkdir(parents=True, exist_ok=True)
    write_pyproject(project)
    with context(chdir=project, dry_run=False), pytest.MonkeyPatch.context() as mp:
        mp.chdir(project)
        yield


def files_of(project: Path) -> dict[str, str]:
    return {
        p.relative_to(project).as_posix(): p.read_text() for p in project.rglob("*") if p.is_file()
    }


def sync_error(
    space_cls: type[BaseSpace],
    project: Path,
    capsys: pytest.CaptureFixture,
    *,
    records_edits: bool = False,
) -> str:
    with in_project(project):
        before = files_of(project)
        code = exit_code(space_cls().managed_content_sync)
    assert code == 2
    after = files_of(project)
    changed = {path for path in before | after if before.get(path) != after.get(path)}
    assert changed == ({"bake.lock"} if records_edits else set())
    return " ".join(strip_ansi(capsys.readouterr().err).split())
