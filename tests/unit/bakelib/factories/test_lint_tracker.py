import re
import shutil
import subprocess
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from tests.unit.bakelib.factories.utils import (
    NOTE,
    _bake,
    _lint,
    _write,
)


class TestLintTracker:
    def test_an_unknown_top_level_entry_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        (project / ".tracker" / "factory").mkdir(parents=True)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".tracker/factory: not part of the tracker layout; move it into" in err
        assert re.search(r"tracker-layout +exit 2", err)

    def test_a_gitignored_top_level_entry_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        (project / ".git" / "info" / "exclude").write_text(".tracker/tmp/\n", encoding="utf-8")
        (project / ".tracker" / "tmp").mkdir(parents=True)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_ticket_not_named_nn_slug_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/first-ticket.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/active/feat/issues/first-ticket.md: a ticket must be named NN-<slug>.md; "
            "rename it"
        ) in err

    def test_an_archived_ticket_without_a_status_line_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/archive/feat/issues/01-first.md", "# 01: First\n\nDone.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/archive/feat/issues/01-first.md: no `Status:` line; add one below the "
            "title, such as `Status: ready-for-agent`"
        ) in err

    def test_a_bold_status_line_passes(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/01-x.md", "# X\n\n**Status:** ready\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_single_archive_file_not_named_as_notes_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/archive/old-feature.md", "# Old\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/archive/old-feature.md: a single file in .tracker/archive/ must be a "
            "debrief named <YYYY-MM-DD>-<slug>.md; rename it, or move it into a spec folder"
        ) in err

    @pytest.mark.parametrize("name", ["2026-12-08-review-fix.md", "2026-12-08-02-review-fix.md"])
    def test_a_review_fix_debrief_without_a_review_debrief_fails(
        self, project: Path, capsys: pytest.CaptureFixture, name: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", NOTE)
        _write(project, f".tracker/active/feat/debriefs/{name}", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/active/feat/debriefs: a review-fix debrief needs the Automated review "
            "debrief it fixes; add <YYYY-MM-DD>-review.md to this folder"
        ) in err

    @pytest.mark.parametrize("review", ["2026-12-07-review.md", "2026-12-07-review-02.md"])
    def test_a_review_fix_debrief_beside_a_review_debrief_passes(
        self, project: Path, capsys: pytest.CaptureFixture, review: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, f".tracker/active/feat/debriefs/{review}", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-08-review-fix.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-08-02-review-fix.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_numbered_review_fix_needs_the_review_of_its_round(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review-fix-02.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert (
            ".tracker/active/feat/debriefs: a review-fix debrief needs the Automated review "
            "debrief it fixes; add <YYYY-MM-DD>-review-02.md to this folder"
        ) in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(
        "name",
        [
            "2026-12-07-review-01.md",
            "2026-12-07-review-fix-01.md",
            "2026-12-07-follow-up-01.md",
            "2026-12-07-01-follow-up-01.md",
        ],
    )
    def test_a_round_numbered_below_02_fails(
        self, project: Path, capsys: pytest.CaptureFixture, name: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, f".tracker/active/feat/debriefs/{name}", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"debriefs/{name}: a debrief must be named" in strip_ansi(capsys.readouterr().err)

    def test_every_problem_is_reported(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/stray.md")
        _write(project, ".tracker/active/feat/issues/1-x.md")
        capsys.readouterr()

        _lint(project)

        err = strip_ansi(capsys.readouterr().err)
        assert ".tracker/stray.md:" in err
        assert ".tracker/active/feat/issues/1-x.md:" in err

    def test_a_problem_prints_under_its_step_row(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/01-x.md", "# X\n\nState: ready\n")
        capsys.readouterr()

        _lint(project)

        err = strip_ansi(capsys.readouterr().err)
        assert re.search(
            r"● tracker-layout\n✗ \.tracker/active/feat/issues/01-x\.md: no `Status:` line.*\n"
            r"✗ tracker-layout +exit 2",
            err,
        ), err

    @pytest.mark.parametrize("folder", [".tracker", ".tracker/active"])
    def test_a_missing_folder_passes_the_layout_check(
        self, project: Path, capsys: pytest.CaptureFixture, folder: str
    ) -> None:
        _bake(project, "mc", "sync")
        shutil.rmtree(project / folder)
        capsys.readouterr()

        _lint(project)

        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)

    def test_hidden_files_and_folders_in_issues_are_not_tickets(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/.draft.md", "# Draft\n")
        _write(project, ".tracker/active/feat/issues/assets/diagram.md", "# Diagram\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_the_managed_layout_passes(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/backlog/idea.md", "# Idea\n")
        _write(project, ".tracker/backlog/big/notes.md", "# Big\n")
        _write(project, ".tracker/.scratch/research/x.md", "# x\n")
        _write(project, ".tracker/active/feat/spec.md", "# Feat\n")
        _write(project, ".tracker/active/feat/issues/01-first.md", "# 01\n\nStatus: resolved\n")
        _write(project, ".tracker/active/feat/research/notes.md", "# r\n")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", NOTE)
        _write(project, ".tracker/archive/old/issues/12-done-thing.md", "Status: resolved\n")
        _write(project, ".tracker/archive/2026-12-07-small-fix.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)

    def test_a_tracker_holding_only_the_gitkeep_files_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        tracker = sorted(
            p.relative_to(project).as_posix() for p in (project / ".tracker").rglob("*")
        )
        assert [p for p in tracker if not p.endswith(".gitkeep")] == [
            ".tracker/active",
            ".tracker/archive",
            ".tracker/backlog",
            ".tracker/state",
            ".tracker/state/retro",
        ]
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)
