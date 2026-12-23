from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.managed_content import BAKEBOOK_DIR, ManagedFile
from bakelib.spaces.base import BaseSpace
from tests.unit.bakelib.spaces.base import managed_fixtures
from tests.utils.cli import exit_code
from tests.utils.post_update import PostUpdateProcess

SKIP_LINE = "repo-level managed content is left to the root bakebook at"
OXFMT_CMD = 'oxfmt --no-error-on-unmatched-pattern "**/'
FIXTURES = managed_fixtures.__name__


class ManagedSpace(BaseSpace):
    bake_manage_content = True


class ServiceSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            "config.ts": ManagedFile(FIXTURES, "v1.ts", location=BAKEBOOK_DIR),
        }


@pytest.fixture
def ctx(sub: Path) -> Context:
    return context(chdir=sub, dry_run=False)


def _files(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def _setup_dev(space: BaseSpace, ctx: Context) -> None:
    with ctx, patch.object(ctx, "run"):
        space.setup_dev(fast=2)


def _update(space: BaseSpace, ctx: Context) -> None:
    with ctx, patch.object(ctx, "run", side_effect=PostUpdateProcess().run):
        space.update(fast=2)
        space.post_update(fast=2)


class TestNonRootBakebookOnBaseSpace:
    def test_setup_dev_writes_no_repo_level_file_and_runs_no_managed_content_step(
        self, ctx: Context, sub: Path, repo: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _setup_dev(ManagedSpace(), ctx)

        assert _files(sub) == []
        assert not (repo / ".gitignore").exists()
        assert not (repo / ".worktreeinclude").exists()
        assert "managed-content" not in strip_ansi(capsys.readouterr().err)

    def test_update_writes_no_repo_level_file_and_runs_no_managed_content_step(
        self, ctx: Context, sub: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _update(ManagedSpace(), ctx)

        assert _files(sub) == []
        assert "managed-content" not in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize("run", [_setup_dev, _update])
    def test_setup_dev_and_update_print_the_skip_line_once(
        self,
        run: Callable[[BaseSpace, Context], None],
        ctx: Context,
        repo: Path,
        capsys: pytest.CaptureFixture,
    ) -> None:
        run(ManagedSpace(), ctx)

        err = " ".join(strip_ansi(capsys.readouterr().err).split())
        assert err.count(SKIP_LINE) == 1
        assert f"{SKIP_LINE} {repo}" in err

    def test_lint_checks_no_drift_and_still_runs_oxfmt(
        self, ctx: Context, sub: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx, ctx.override_dry_run(True):
            assert exit_code(ManagedSpace().lint) == 0

        err = strip_ansi(capsys.readouterr().err)
        assert "managed-content" not in err
        assert SKIP_LINE not in err
        assert OXFMT_CMD in err
        assert _files(sub) == []

    def test_mc_sync_writes_nothing(self, ctx: Context, sub: Path) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        assert _files(sub) == []

    @pytest.mark.usefixtures("sub")
    def test_the_switch_stays_on(self) -> None:
        assert ManagedSpace().bake_manage_content is True


class TestNonRootBakebookWithAFileInItsDirectory:
    def test_setup_dev_syncs_only_that_file_and_locks_it(self, ctx: Context, sub: Path) -> None:
        _setup_dev(ServiceSpace(), ctx)

        assert _files(sub) == ["bake.lock", "config.ts"]
        lock = (sub / "bake.lock").read_text()
        assert "config.ts" in lock
        assert ".gitignore" not in lock

    def test_setup_dev_still_prints_the_skip_line(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        _setup_dev(ServiceSpace(), ctx)

        assert SKIP_LINE in strip_ansi(capsys.readouterr().err)

    def test_update_locks_and_refreshes_only_that_file(
        self, ctx: Context, sub: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _update(ServiceSpace(), ctx)

        assert _files(sub) == ["bake.lock", "config.ts"]
        err = strip_ansi(capsys.readouterr().err)
        assert "managed-content-lock" in err
        assert "managed-content-refresh" in err

    def test_lint_reports_drift_only_for_that_file(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx, ctx.override_dry_run(True):
            assert exit_code(ServiceSpace().lint) == 1

        err = strip_ansi(capsys.readouterr().err)
        assert "config.ts: drift" in err
        assert ".gitignore" not in err
        assert "oxfmt.config.ts" not in err


class AssembledServiceSpace(ManagedSpace):
    def _assembled_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._assembled_managed_files(),
            "config.ts": ManagedFile(FIXTURES, "v1.ts", location=BAKEBOOK_DIR),
        }


class TestNonRootBakebookWithAFileAddedAfterTheHook:
    def test_setup_dev_syncs_that_file(self, ctx: Context, sub: Path) -> None:
        _setup_dev(AssembledServiceSpace(), ctx)

        assert _files(sub) == ["bake.lock", "config.ts"]


class OnlyHereSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {"config.ts": ManagedFile(FIXTURES, "v1.ts", location=BAKEBOOK_DIR)}


class TestNonRootBakebookWithOnlyFilesInItsDirectory:
    @pytest.mark.parametrize("run", [_setup_dev, _update])
    def test_setup_dev_and_update_print_no_skip_line(
        self,
        run: Callable[[BaseSpace, Context], None],
        ctx: Context,
        sub: Path,
        capsys: pytest.CaptureFixture,
    ) -> None:
        run(OnlyHereSpace(), ctx)

        assert _files(sub) == ["bake.lock", "config.ts"]
        assert SKIP_LINE not in strip_ansi(capsys.readouterr().err)


REPO_LEVEL = [".gitignore", ".worktreeinclude", "oxfmt.config.ts"]


@pytest.fixture
def old_lock(repo: Path, sub: Path) -> None:
    # bake before non-root bakebooks wrote repo-level files next to every bakefile.py
    (repo / ".git").rename(repo / "git-off")
    with context(chdir=sub, dry_run=False):
        ServiceSpace().managed_content_sync()
    (repo / "git-off").rename(repo / ".git")


@pytest.mark.usefixtures("old_lock")
class TestNonRootBakebookWithRepoLevelFilesInAnOldLock:
    @pytest.mark.parametrize("space", [ManagedSpace, ServiceSpace])
    def test_mc_sync_keeps_them_and_says_nothing_about_them(
        self, space: type[BaseSpace], ctx: Context, sub: Path, capsys: pytest.CaptureFixture
    ) -> None:
        capsys.readouterr()
        with ctx:
            space().managed_content_sync()

        assert set(_files(sub)) >= set(REPO_LEVEL)
        err = strip_ansi(capsys.readouterr().err)
        assert ".gitignore" not in err
        assert "oxfmt.config.ts" not in err

    def test_mc_sync_keeps_their_lock_entries(self, ctx: Context, sub: Path) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        lock = (sub / "bake.lock").read_text()
        assert all(path in lock for path in REPO_LEVEL)

    def test_lint_reports_no_drift(self, ctx: Context, capsys: pytest.CaptureFixture) -> None:
        capsys.readouterr()
        with ctx, ctx.override_dry_run(True):
            assert exit_code(ServiceSpace().lint) == 0

        err = strip_ansi(capsys.readouterr().err)
        assert ".gitignore" not in err
        assert "oxfmt.config.ts:" not in err

    def test_a_file_no_space_produces_is_still_deleted(self, ctx: Context, sub: Path) -> None:
        with ctx:
            OnlyHereSpace().managed_content_sync()
            ManagedSpace().managed_content_sync()

        assert "config.ts" not in _files(sub)


class TestRootBakebook:
    @pytest.mark.parametrize("git_entry", ["dir", "file", None])
    def test_setup_dev_writes_every_file_and_prints_no_skip_line(
        self,
        git_entry: str | None,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ) -> None:
        root = tmp_path / "project"
        root.mkdir()
        if git_entry == "dir":
            (root / ".git").mkdir()
        elif git_entry == "file":
            (tmp_path / ".git").mkdir()
            (root / ".git").write_text("gitdir: ../.git/modules/project\n")
        monkeypatch.chdir(root)

        _setup_dev(ServiceSpace(), context(chdir=root, dry_run=False))

        assert set(_files(root)) >= {"bake.lock", "config.ts", *REPO_LEVEL}
        assert SKIP_LINE not in strip_ansi(capsys.readouterr().err)
