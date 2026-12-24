import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from bake.ui.logger import strip_ansi
from bakelib.spaces.base import ManagedSyncStep
from tests.unit.bakelib.factories.utils import (
    MyBakebook,
    _bake,
    _lint,
    _plain,
)

needs_links = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows makes links only in developer mode"
)


@needs_links
class TestClaudeMdLink:
    def test_sync_links_claude_md_to_agents_md(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        link = project / ".claude" / "CLAUDE.md"
        assert result.exit_code == 0, result.output
        assert ".claude/CLAUDE.md: linked to AGENTS.md" in strip_ansi(result.output)
        assert os.readlink(link) == os.path.join("..", "AGENTS.md")

    def test_dry_run_reports_the_link_and_creates_nothing(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", "--dry-run")

        assert "● would link .claude/CLAUDE.md to AGENTS.md" in strip_ansi(result.output)
        assert not (project / ".claude").exists()

    def test_a_bakebook_that_drops_the_link_step_gets_no_link(self, project: Path) -> None:
        class NoLinkBakebook(MyBakebook):
            def _get_managed_sync_steps(self) -> dict[str, ManagedSyncStep]:
                steps = super()._get_managed_sync_steps()
                del steps["claude-md-link"]
                return steps

        result = _bake(project, "mc", "sync", bakebook=NoLinkBakebook)

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").exists()
        assert not (project / ".claude").exists()

    def test_a_hand_claude_md_fails_and_force_replaces_it(self, project: Path) -> None:
        (project / ".claude").mkdir()
        (project / ".claude" / "CLAUDE.md").write_text("# my own\n", encoding="utf-8")

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code == 2
        assert "bake mc sync --force" in strip_ansi(refused.output)
        assert forced.exit_code == 0, forced.output
        assert (project / ".claude" / "CLAUDE.md").is_symlink()

    def test_a_link_the_system_refuses_warns_and_sync_goes_on(self, project: Path) -> None:
        refused = OSError("symbolic link privilege not held")
        with patch.object(Path, "symlink_to", side_effect=refused):
            result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (
            ".claude/CLAUDE.md: could not link it to AGENTS.md: symbolic link privilege not held"
        ) in _plain(result.output)
        assert not (project / ".claude" / "CLAUDE.md").exists()
        assert (project / "AGENTS.md").exists()


@needs_links
class TestLintClaudeMdLink:
    def test_a_missing_link_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        (project / ".claude" / "CLAUDE.md").unlink()
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".claude/CLAUDE.md: missing; run `bake mc sync --force`" in err
        assert re.search(r"claude-md-link +exit 2", err)

    def test_a_regular_file_fails(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        link = project / ".claude" / "CLAUDE.md"
        link.unlink()
        link.write_text("# my own\n", encoding="utf-8")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".claude/CLAUDE.md: a regular file, not a link to AGENTS.md" in err
        assert "bake mc sync --force" in err

    def test_a_link_to_another_file_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        link = project / ".claude" / "CLAUDE.md"
        link.unlink()
        link.symlink_to("../README.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".claude/CLAUDE.md: a link to ../README.md, not to AGENTS.md" in err
        assert "bake mc sync --force" in err

    def test_the_link_made_by_sync_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ claude-md-link" in strip_ansi(capsys.readouterr().err)
