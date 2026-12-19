from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from tests.unit.bakelib.factories.utils import (
    _bake,
    _write,
)

KEPT_FOLDERS = [
    "docs/adr",
    ".tracker/backlog",
    ".tracker/active",
    ".tracker/archive",
    ".tracker/state/retro",
]
GITKEEP_TEXT = "# managed by bakefile; run `bake mc view <path>` to see what you may edit\n"


class TestRequiredFolders:
    @pytest.mark.parametrize("folder", KEPT_FOLDERS)
    def test_sync_on_an_empty_project_writes_a_gitkeep_in_each_required_folder(
        self, project: Path, folder: str
    ) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / folder / ".gitkeep").read_text(encoding="utf-8") == GITKEEP_TEXT

    def test_a_second_sync_leaves_the_gitkeep_files_alone(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        lock = (project / "bake.lock").read_bytes()

        result = _bake(project, "mc", "sync")

        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / "bake.lock").read_bytes() == lock
        assert [(project / f / ".gitkeep").read_text(encoding="utf-8") for f in KEPT_FOLDERS] == [
            GITKEEP_TEXT
        ] * len(KEPT_FOLDERS)

    @pytest.mark.parametrize("folder", KEPT_FOLDERS)
    def test_a_folder_with_files_gains_the_gitkeep_and_keeps_them(
        self, project: Path, folder: str
    ) -> None:
        _write(project, f"{folder}/0001-mine.md", "# Mine\n")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / folder / ".gitkeep").read_text(encoding="utf-8") == GITKEEP_TEXT
        assert (project / folder / "0001-mine.md").read_text(encoding="utf-8") == "# Mine\n"

    def test_an_empty_hand_gitkeep_gains_the_header_without_force(self, project: Path) -> None:
        _write(project, "docs/adr/.gitkeep", "")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "docs/adr/.gitkeep").read_text(encoding="utf-8") == GITKEEP_TEXT

    def test_domain_md_says_the_adr_folder_exists_instead_of_creating_it_lazily(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        domain = (project / "docs/agents/domain.md").read_text(encoding="utf-8")
        assert "lazily" not in domain
        assert "`docs/adr/` always exists: bake keeps it with a `.gitkeep`" in domain
