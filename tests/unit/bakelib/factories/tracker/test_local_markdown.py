import os
from pathlib import Path

import pytest

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import BaseFactory, LocalMarkdownTrackerFactory
from tests.utils.cli import exit_code

HEADER = '<!-- managed by bakefile; edit only the parts marked "editable" -->'
STEERING_FILES = [
    "AGENTS.md",
    "docs/agents/domain.md",
    "docs/agents/issue-tracker.md",
    "docs/agents/triage-labels.md",
]


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content: bool = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def ctx(project: Path) -> Context:
    return context(chdir=project, dry_run=False)


class TestSync:
    def test_writes_the_steering_files_with_the_managed_header(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            MyBakebook().managed_content_sync()

        for path in STEERING_FILES:
            assert (project / path).read_text().startswith(HEADER), path
        assert "## Agent skills" in (project / "AGENTS.md").read_text()

    def test_links_claude_md_to_agents_md(self, ctx: Context, project: Path) -> None:
        with ctx:
            MyBakebook().managed_content_sync()

        link = project / ".claude" / "CLAUDE.md"
        assert link.is_symlink()
        assert os.readlink(link) == os.path.join("..", "AGENTS.md")
        assert link.read_text() == (project / "AGENTS.md").read_text()

    def test_second_sync_keeps_the_link_and_reports_up_to_date(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            MyBakebook().managed_content_sync()
            capsys.readouterr()
            MyBakebook().managed_content_sync()

        err = strip_ansi(capsys.readouterr().err)
        assert "managed content up to date" in err
        assert "CLAUDE.md" not in err
        assert (project / ".claude" / "CLAUDE.md").is_symlink()

    def test_dry_run_reports_the_link_and_creates_nothing(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            MyBakebook().managed_content_sync(dry_run=True)

        assert "would link .claude/CLAUDE.md to AGENTS.md" in strip_ansi(capsys.readouterr().err)
        assert not (project / ".claude").exists()

    def test_a_hand_claude_md_fails_and_force_replaces_it_with_the_link(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / ".claude").mkdir()
        (project / ".claude" / "CLAUDE.md").write_text("# my own\n")

        with ctx:
            code = exit_code(lambda: MyBakebook().managed_content_sync())
            err = strip_ansi(capsys.readouterr().err)
            assert code == 2
            assert ".claude/CLAUDE.md" in err
            assert "--force" in err
            assert not (project / ".claude" / "CLAUDE.md").is_symlink()

            MyBakebook().managed_content_sync(force=True)

        assert (project / ".claude" / "CLAUDE.md").is_symlink()

    def test_repo_text_in_editable_blocks_survives_a_sync(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            MyBakebook().managed_content_sync()
        agents = project / "AGENTS.md"
        agents.write_text(
            agents.read_text().replace("# AGENTS.md\n", "# AGENTS.md\n\nMy repo rules.\n")
        )
        tracker = project / "docs/agents/issue-tracker.md"
        tracker.write_text(
            tracker.read_text().replace(
                "PRs as a request surface: no.", "PRs as a request surface: yes."
            )
        )

        with ctx:
            MyBakebook().managed_content_sync()
            MyBakebook().managed_content_sync()

        assert "My repo rules." in agents.read_text()
        assert "PRs as a request surface: yes." in tracker.read_text()
