from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.misc import clean
from bakelib.bakebooks.misc.clean import (
    CleanUtils,
    _should_remove_path,
    list_git_clean_candidates,
    remove_git_clean_candidates,
)


class TestShouldRemovePath:
    def test_dry_run_does_not_remove(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        _should_remove_path(test_file, dry_run=True)

        captured = capsys.readouterr()
        assert "Would remove" in captured.out
        assert test_file.exists()

    def test_dry_run_with_directory(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        test_dir = tmp_path / "test_dir"
        test_dir.mkdir()

        _should_remove_path(test_dir, dry_run=True)

        captured = capsys.readouterr()
        assert "Would remove" in captured.out
        assert test_dir.exists()

    def test_non_dry_run_removes_symlink(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        target = tmp_path / "target.txt"
        target.write_text("content")
        link = tmp_path / "link.txt"
        link.symlink_to(target)

        _should_remove_path(link, dry_run=False)

        captured = capsys.readouterr()
        assert "Removing" in captured.out
        assert not link.exists()
        assert target.exists()

    def test_non_dry_run_removes_file(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        _should_remove_path(test_file, dry_run=False)

        captured = capsys.readouterr()
        assert "Removing" in captured.out
        assert not test_file.exists()

    def test_non_dry_run_removes_directory(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        test_dir = tmp_path / "test_dir"
        test_dir.mkdir()
        (test_dir / "file.txt").write_text("content")

        _should_remove_path(test_dir, dry_run=False)

        captured = capsys.readouterr()
        assert "Removing" in captured.out
        assert not test_dir.exists()


class TestRemoveGitCleanCandidates:
    def test_skips_lines_not_starting_with_would_remove(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        output = "random line\nanother random line"
        remove_git_clean_candidates(output, set(), dry_run=True)

        captured = capsys.readouterr()
        assert "Skipping" not in captured.out
        assert "Would skip" not in captured.out
        assert "Would remove" not in captured.out
        assert test_file.exists()

    def test_skips_git_repository(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        import os

        os.chdir(tmp_path)
        git_dir = tmp_path / "submodule"
        git_dir.mkdir()
        (git_dir / ".git").mkdir()

        rel_path = str(git_dir.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, set(), dry_run=True)

        captured = capsys.readouterr()
        assert "git repository" in captured.out
        assert git_dir.exists()

    def test_skips_running_venv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        (venv / "bin").mkdir(parents=True)
        monkeypatch.setattr("sys.prefix", str(venv))

        remove_git_clean_candidates(
            "Would remove .venv/", set(), dry_run=False, keep_running_venv=True
        )

        captured = capsys.readouterr()
        assert "running venv" in captured.out
        assert venv.exists()

    def test_removes_running_venv_last_then_exits(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        (venv / "bin").mkdir(parents=True)
        (tmp_path / "build").mkdir()
        monkeypatch.setattr("sys.prefix", str(venv))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", False)
        exits: list[int] = []
        monkeypatch.setattr(clean.os, "_exit", exits.append)

        remove_git_clean_candidates(
            "Would remove .venv/\nWould remove build/", set(), dry_run=False
        )

        out = capsys.readouterr().out
        assert out.index("build") < out.index(".venv")
        assert not venv.exists()
        assert not (tmp_path / "build").exists()
        assert exits == [0]

    def test_hands_running_venv_to_a_helper_where_running_files_are_locked(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        (venv / "bin").mkdir(parents=True)
        monkeypatch.setattr("sys.prefix", str(venv))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", True)
        exits: list[int] = []
        monkeypatch.setattr(clean.os, "_exit", exits.append)

        with patch.object(clean.subprocess, "Popen") as popen:
            remove_git_clean_candidates("Would remove .venv/", set(), dry_run=False)

        assert venv.exists()
        assert str(venv.resolve()) in popen.call_args.args[0]
        assert exits == []

    def test_unlinks_a_symlinked_running_venv_without_touching_its_target(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        target = tmp_path / "shared-venv"
        (target / "bin").mkdir(parents=True)
        (tmp_path / ".venv").symlink_to(target, target_is_directory=True)
        monkeypatch.setattr("sys.prefix", str(tmp_path / ".venv"))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", True)
        exits: list[int] = []
        monkeypatch.setattr(clean.os, "_exit", exits.append)

        with patch.object(clean.subprocess, "Popen") as popen:
            remove_git_clean_candidates("Would remove .venv", set(), dry_run=False)

        assert not (tmp_path / ".venv").is_symlink()
        assert (target / "bin").is_dir()
        popen.assert_not_called()
        assert exits == [0]

    def test_windows_helper_runs_detached_from_bake(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("sys.platform", "win32")
        monkeypatch.setattr(clean.subprocess, "DETACHED_PROCESS", 0x8, raising=False)
        monkeypatch.setattr(clean.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)

        with patch.object(clean.subprocess, "Popen") as popen:
            clean._remove_after_exit(tmp_path / ".venv")

        assert popen.call_args.kwargs["creationflags"] == 0x8 | 0x200
        assert popen.call_args.kwargs["start_new_session"] is False

    def test_dry_run_lists_running_venv_without_exiting(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        (venv / "bin").mkdir(parents=True)
        monkeypatch.setattr("sys.prefix", str(venv))
        exits: list[int] = []
        monkeypatch.setattr(clean.os, "_exit", exits.append)

        remove_git_clean_candidates("Would remove .venv/", set(), dry_run=True)

        assert "Would remove .venv" in capsys.readouterr().out
        assert venv.exists()
        assert exits == []

    def test_removes_venv_bake_is_not_running_from(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".venv").mkdir()
        monkeypatch.setattr("sys.prefix", str(tmp_path / "elsewhere"))

        remove_git_clean_candidates(
            "Would remove .venv/", set(), dry_run=False, keep_running_venv=True
        )

        assert not (tmp_path / ".venv").exists()

    def test_skips_excluded_patterns(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.log"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, {"*.log"}, dry_run=True)

        captured = capsys.readouterr()
        assert "Skipping" in captured.out or "Would skip" in captured.out
        assert test_file.exists()

    def test_removes_matching_files_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, set(), dry_run=True)

        captured = capsys.readouterr()
        assert "Would remove" in captured.out
        assert test_file.exists()

    def test_removes_matching_files_non_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, set(), dry_run=False)

        captured = capsys.readouterr()
        assert "Removing" in captured.out
        assert not test_file.exists()

    def test_removes_matching_directories_non_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_dir = tmp_path / "test_dir"
        test_dir.mkdir()
        (test_dir / "file.txt").write_text("content")

        rel_path = str(test_dir.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, set(), dry_run=False)

        captured = capsys.readouterr()
        assert "Removing" in captured.out
        assert not test_dir.exists()

    def test_default_excludes_keep_worktrees_folder_and_its_paths(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".worktrees" / "task").mkdir(parents=True)
        (tmp_path / ".worktrees" / "task" / "note.txt").write_text("unlanded")
        (tmp_path / ".claude" / "worktrees" / "task").mkdir(parents=True)
        output = (
            "Would remove .worktrees/\nWould remove .worktrees/task/note.txt\n"
            "Would remove .claude/worktrees/task/"
        )

        remove_git_clean_candidates(
            output, CleanUtils()._get_default_exclude_patterns(), dry_run=False
        )

        assert (tmp_path / ".worktrees" / "task" / "note.txt").exists()
        assert (tmp_path / ".claude" / "worktrees" / "task").exists()

    def test_skips_excluded_patterns_non_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.log"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, {"*.log"}, dry_run=False)

        captured = capsys.readouterr()
        assert "Skipping" in captured.out
        assert test_file.exists()

    def test_handles_multiple_lines(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        import os

        os.chdir(tmp_path)
        file1 = tmp_path / "test.txt"
        file1.write_text("content")
        file2 = tmp_path / "test.log"
        file2.write_text("content")

        rel1 = str(file1.relative_to(tmp_path))
        rel2 = str(file2.relative_to(tmp_path))
        output = f"Would remove {rel1}\nWould remove {rel2}\nrandom line"

        remove_git_clean_candidates(output, {"*.log"}, dry_run=True)

        captured = capsys.readouterr()
        assert "Would remove" in captured.out
        assert file1.exists()
        assert file2.exists()

    def test_removes_file_with_missing_ok(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"

        rel_path = str(test_file.relative_to(tmp_path))
        output = f"Would remove {rel_path}"

        remove_git_clean_candidates(output, set(), dry_run=False)

        captured = capsys.readouterr()
        assert "Removing" in captured.out
        assert not test_file.exists()


class TestListGitCleanCandidates:
    @pytest.fixture(autouse=True)
    def real_git_clean_lookup(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # each test fakes ctx.run, so the real lookup runs no git
        monkeypatch.setattr(clean, "list_git_clean_candidates", list_git_clean_candidates)

    def test_clean_lists_candidates_even_in_dry_run(self, mock_ctx: Context) -> None:
        result = MagicMock(stdout="Would remove build/\n")
        with (
            mock_ctx,
            patch.object(mock_ctx, "run", return_value=result) as run,
            patch.object(clean, "remove_git_clean_candidates") as remove,
        ):
            CleanUtils().clean(exclude_patterns=["*.log"])

        assert run.call_args.args == ("git -c core.quotePath=false clean -fdX -n",)
        assert run.call_args.kwargs["dry_run"] is False
        assert remove.call_args.kwargs["git_clean_dry_run_output"] == "Would remove build/\n"
        assert remove.call_args.kwargs["exclude_patterns"] == {
            "*.log",
            *CleanUtils()._get_default_exclude_patterns(),
        }


class TestCleanUtils:
    def test_default_excludes_hold_the_clean_only_patterns_and_the_local_files(self) -> None:
        excludes = CleanUtils()._get_default_exclude_patterns()

        assert excludes >= {
            ".env",
            ".scratch",
            ".local",
            "*.local",
            "*.local.*",
            ".worktrees",
            ".claude/worktrees",
        }
        assert excludes >= CleanUtils()._get_local_files()

    def test_clean_all_removes_every_candidate(self, mock_ctx: Context) -> None:
        with mock_ctx, patch.object(clean, "remove_git_clean_candidates") as remove:
            CleanUtils().clean(remove_all=True)
        assert remove.call_args.kwargs["exclude_patterns"] == set()
        assert remove.call_args.kwargs["keep_running_venv"] is False

    def test_clean_all_keeps_given_exclude_patterns(self, mock_ctx: Context) -> None:
        with mock_ctx, patch.object(clean, "remove_git_clean_candidates") as remove:
            CleanUtils().clean(exclude_patterns=["data/"], remove_all=True)
        assert remove.call_args.kwargs["exclude_patterns"] == {"data/"}

    def test_clean_with_default_excludes(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        clean_utils = CleanUtils()

        with mock_ctx:
            clean_utils.clean()

        captured = capsys.readouterr()
        err = strip_ansi(captured.err)
        assert "git -c core.quotePath=false clean -fdX -n" in err
        assert ".env" in err
        assert ".scratch" in err
        assert ".local" in err
        assert "*.local" in err
        assert "*.local.*" in err
        assert ".worktrees" in err
        assert ".claude/worktrees" in err

    def test_clean_with_custom_exclude_patterns(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        clean_utils = CleanUtils()
        with mock_ctx:
            clean_utils.clean(exclude_patterns=["*.log", "*.tmp"])

        captured = capsys.readouterr()
        err = strip_ansi(captured.err)
        assert "git -c core.quotePath=false clean -fdX -n" in err
        assert "*.log" in err
        assert "*.tmp" in err
        assert ".env" in err  # default excludes still applied

    def test_clean_removes_running_venv_by_default(self, mock_ctx: Context) -> None:
        with mock_ctx, patch.object(clean, "remove_git_clean_candidates") as remove:
            CleanUtils().clean()
        assert remove.call_args.kwargs["keep_running_venv"] is False
