from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bake.ui.run import waiting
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
        assert "would remove" in captured.out
        assert test_file.exists()

    def test_dry_run_with_directory(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        test_dir = tmp_path / "test_dir"
        test_dir.mkdir()

        _should_remove_path(test_dir, dry_run=True)

        captured = capsys.readouterr()
        assert "would remove" in captured.out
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
        assert "removed" in captured.out
        assert not link.exists()
        assert target.exists()

    def test_non_dry_run_removes_file(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        _should_remove_path(test_file, dry_run=False)

        captured = capsys.readouterr()
        assert "removed" in captured.out
        assert not test_file.exists()

    def test_non_dry_run_removes_directory(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        test_dir = tmp_path / "test_dir"
        test_dir.mkdir()
        (test_dir / "file.txt").write_text("content")

        _should_remove_path(test_dir, dry_run=False)

        captured = capsys.readouterr()
        assert strip_ansi(captured.out) == f"✓ {test_dir}  removed\n"
        assert captured.err == ""
        assert not test_dir.exists()

    def test_a_path_that_cannot_go_gets_a_failed_row_before_its_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        test_dir = tmp_path / "test_dir"
        test_dir.mkdir()

        with (
            patch.object(clean.shutil, "rmtree", side_effect=PermissionError("in use")),
            pytest.raises(PermissionError, match="in use"),
        ):
            _should_remove_path(test_dir, dry_run=False)

        captured = capsys.readouterr()
        assert captured.out == ""
        assert strip_ansi(captured.err).startswith(f"✗ {test_dir}  failed")
        assert len(captured.err.splitlines()) == 1

    def test_a_removal_shows_a_spinner_on_a_terminal(self, tmp_path: Path) -> None:
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        with (
            patch.object(waiting, "can_animate", return_value=True),
            patch.object(waiting, "_make_live") as make_live,
        ):
            _should_remove_path(test_file, dry_run=False)

        make_live.return_value.start.assert_called_once_with()
        make_live.return_value.stop.assert_called_once_with()


class TestRemoveGitCleanCandidates:
    def test_skips_git_repository(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        import os

        os.chdir(tmp_path)
        git_dir = tmp_path / "submodule"
        git_dir.mkdir()
        (git_dir / ".git").mkdir()

        rel_path = str(git_dir.relative_to(tmp_path))
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, set(), dry_run=True)

        captured = capsys.readouterr()
        assert strip_ansi(captured.out) == "- submodule  kept, git repository\n"
        assert git_dir.exists()

    def test_skips_running_venv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        (venv / "bin").mkdir(parents=True)
        monkeypatch.setattr("sys.prefix", str(venv))

        remove_git_clean_candidates([".venv/"], set(), dry_run=False, keep_running_venv=True)

        captured = capsys.readouterr()
        assert strip_ansi(captured.out) == "- .venv  kept, running venv\n"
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

        remove_git_clean_candidates([".venv/", "build/"], set(), dry_run=False)

        out = strip_ansi(capsys.readouterr().out)
        assert out == "✓ build  removed\n✓ .venv  removed\n"
        assert not venv.exists()
        assert not (tmp_path / "build").exists()
        assert exits == [0]

    def test_prints_nothing_through_rich_once_the_running_venv_is_gone(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        venv.mkdir()
        monkeypatch.setattr("sys.prefix", str(venv))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", False)
        monkeypatch.setattr(clean.os, "_exit", lambda _code: None)
        venv_was_there: list[bool] = []
        render = clean.console.out.print

        def print_and_look(*args: Any, **kwargs: Any) -> None:
            venv_was_there.append(venv.exists())
            render(*args, **kwargs)

        monkeypatch.setattr(clean.console.out, "print", print_and_look)

        remove_git_clean_candidates([".venv/"], set(), dry_run=False)

        assert venv_was_there == [True]
        assert not venv.exists()
        assert strip_ansi(capsys.readouterr().out) == "✓ .venv  removed\n"

    def test_a_running_venv_that_cannot_go_is_not_called_removed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        venv.mkdir()
        monkeypatch.setattr("sys.prefix", str(venv))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", False)

        with (
            patch.object(clean.shutil, "rmtree", side_effect=PermissionError),
            pytest.raises(PermissionError),
        ):
            remove_git_clean_candidates([".venv/"], set(), dry_run=False)

        assert capsys.readouterr().out == ""

    def test_hands_running_venv_to_a_helper_where_running_files_are_locked(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv = tmp_path / ".venv"
        (venv / "bin").mkdir(parents=True)
        monkeypatch.setattr("sys.prefix", str(venv))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", True)
        exits: list[int] = []
        monkeypatch.setattr(clean.os, "_exit", exits.append)

        with patch.object(clean.subprocess, "Popen") as popen:
            remove_git_clean_candidates([".venv/"], set(), dry_run=False)

        assert venv.exists()
        assert str(venv.resolve()) in popen.call_args.args[0]
        assert exits == []
        assert strip_ansi(capsys.readouterr().out) == "● .venv  removed once bake exits\n"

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
            remove_git_clean_candidates([".venv"], set(), dry_run=False)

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

        remove_git_clean_candidates([".venv/"], set(), dry_run=True)

        assert strip_ansi(capsys.readouterr().out) == "● .venv  would remove\n"
        assert venv.exists()
        assert exits == []

    def test_removes_venv_bake_is_not_running_from(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".venv").mkdir()
        monkeypatch.setattr("sys.prefix", str(tmp_path / "elsewhere"))

        remove_git_clean_candidates([".venv/"], set(), dry_run=False, keep_running_venv=True)

        assert not (tmp_path / ".venv").exists()

    def test_skips_excluded_patterns(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.log"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, {"*.log"}, dry_run=True)

        captured = capsys.readouterr()
        assert strip_ansi(captured.out) == "- test.log  kept\n"
        assert test_file.exists()

    def test_removes_matching_files_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, set(), dry_run=True)

        captured = capsys.readouterr()
        assert "would remove" in captured.out
        assert test_file.exists()

    def test_removes_matching_files_non_dry_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        rel_path = str(test_file.relative_to(tmp_path))
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, set(), dry_run=False)

        captured = capsys.readouterr()
        assert "removed" in captured.out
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
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, set(), dry_run=False)

        captured = capsys.readouterr()
        assert "removed" in captured.out
        assert not test_dir.exists()

    def test_default_excludes_keep_worktrees_folder_and_its_paths(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".worktrees" / "task").mkdir(parents=True)
        (tmp_path / ".worktrees" / "task" / "note.txt").write_text("unlanded")
        (tmp_path / ".claude" / "worktrees" / "task").mkdir(parents=True)
        candidates = [".worktrees/", ".worktrees/task/note.txt", ".claude/worktrees/task/"]

        remove_git_clean_candidates(
            candidates, CleanUtils()._get_default_exclude_patterns(), dry_run=False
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
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, {"*.log"}, dry_run=False)

        captured = capsys.readouterr()
        assert strip_ansi(captured.out) == "- test.log  kept\n"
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
        candidates = [rel1, rel2]

        remove_git_clean_candidates(candidates, {"*.log"}, dry_run=True)

        captured = capsys.readouterr()
        assert "would remove" in captured.out
        assert file1.exists()
        assert file2.exists()

    def test_removes_file_with_missing_ok(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        import os

        os.chdir(tmp_path)
        test_file = tmp_path / "test.txt"

        rel_path = str(test_file.relative_to(tmp_path))
        candidates = [rel_path]

        remove_git_clean_candidates(candidates, set(), dry_run=False)

        captured = capsys.readouterr()
        assert "removed" in captured.out
        assert not test_file.exists()


class TestSkippedPathsInsideAnIgnoredFolder:
    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        project = tmp_path / "project"
        project.mkdir()
        monkeypatch.chdir(project)
        return project

    def _write(self, project: Path, *names: str) -> None:
        for name in names:
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            (project / name).write_text("content")

    def _files(self, project: Path) -> set[str]:
        return {p.relative_to(project).as_posix() for p in project.rglob("*") if p.is_file()}

    @pytest.mark.parametrize(
        ("folder", "pattern", "kept"),
        [
            ("certs", "certs/dev.pem", "certs/dev.pem"),
            ("secrets", ".env", "secrets/.env"),
            ("secrets", ".env", "secrets/deep/er/.env"),
            ("data", "seed/", "data/seed/rows.csv"),
            ("services", "/services/svc-a", "services/svc-a/app.py"),
        ],
    )
    def test_skipped_path_survives_and_the_rest_goes(
        self, project: Path, folder: str, pattern: str, kept: str
    ) -> None:
        self._write(project, kept, f"{folder}/junk", f"{folder}/other/deep/junk")

        remove_git_clean_candidates([f"{folder}/"], {pattern}, dry_run=False)

        assert self._files(project) == {kept}
        assert not (project / folder / "other").exists()

    @pytest.mark.parametrize("name", [".venv", "node_modules", "target"])
    def test_rebuildable_folder_goes_whole_at_any_depth(
        self,
        project: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
        name: str,
    ) -> None:
        self._write(project, f"{name}/lib/.env", f"apps/{name}/lib/.env", "apps/.env")
        read: list[str] = []
        iterdir = Path.iterdir
        monkeypatch.setattr(Path, "iterdir", lambda p: read.append(p.name) or iterdir(p))

        remove_git_clean_candidates([f"{name}/", "apps/"], {".env"}, dry_run=False)

        assert self._files(project) == {"apps/.env"}
        assert "lib" not in capsys.readouterr().out
        assert name not in read

    def test_skipped_rebuildable_folder_stays(self, project: Path) -> None:
        self._write(project, "apps/target/a", "apps/junk")

        remove_git_clean_candidates(["apps/"], {"/apps/target"}, dry_run=False)

        assert self._files(project) == {"apps/target/a"}

    def test_folder_holding_nothing_skipped_goes_as_one_line(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        self._write(project, "build/a", "build/deep/b")

        remove_git_clean_candidates(["build/"], {".env"}, dry_run=False)

        assert not (project / "build").exists()
        assert strip_ansi(capsys.readouterr().out) == "✓ build  removed\n"

    def test_dry_run_prints_what_the_run_does(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        self._write(project, "secrets/.env", "secrets/junk", "secrets/deep/junk")

        remove_git_clean_candidates(["secrets/"], {".env"}, dry_run=True)
        planned = strip_ansi(capsys.readouterr().out).replace("\\", "/")
        assert self._files(project) == {"secrets/.env", "secrets/junk", "secrets/deep/junk"}

        remove_git_clean_candidates(["secrets/"], {".env"}, dry_run=False)
        done = strip_ansi(capsys.readouterr().out).replace("\\", "/")

        assert planned == (
            "- secrets/.env  kept\n● secrets/deep  would remove\n● secrets/junk  would remove\n"
        )
        assert done == planned.replace("●", "✓").replace("would remove", "removed")

    @pytest.mark.parametrize("target", ["../outside", "real"])
    def test_symlinked_folder_is_unlinked_never_entered(
        self, project: Path, capsys: pytest.CaptureFixture, target: str
    ) -> None:
        self._write(project, "../outside/.env", "../outside/keep", "data/.env")
        (project / "data" / "real").mkdir()
        self._write(project, "data/real/junk")
        (project / "data" / "link").symlink_to(
            project / target if target.startswith("..") else target, target_is_directory=True
        )

        remove_git_clean_candidates(["data/"], {".env"}, dry_run=False)

        assert not (project / "data" / "link").is_symlink()
        assert self._files(project) == {"data/.env"}
        assert (project / "../outside/.env").exists()
        assert (project / "../outside/keep").exists()
        assert "link/" not in capsys.readouterr().out.replace("\\", "/")

    def test_junction_that_is_no_symlink_is_never_entered(
        self, project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        self._write(project, "../outside/.env", "../outside/keep", "data/.env")
        (project / "data" / "link").symlink_to(project / "../outside", target_is_directory=True)
        # a Windows junction reports is_symlink() False
        monkeypatch.setattr(Path, "is_symlink", lambda _: False)

        remove_git_clean_candidates(["data/"], {".env"}, dry_run=True)

        assert "link/" not in capsys.readouterr().out.replace("\\", "/")

    @pytest.mark.parametrize("keep", [True, False])
    def test_running_venv_of_any_name_is_never_split(
        self, project: Path, monkeypatch: pytest.MonkeyPatch, keep: bool
    ) -> None:
        self._write(project, "tools/env/lib/.env", "tools/env/bin/python", "tools/.env", "tools/a")
        monkeypatch.setattr("sys.prefix", str(project / "tools" / "env"))
        monkeypatch.setattr(clean, "RUNNING_FILES_ARE_LOCKED", False)
        exits: list[int] = []
        monkeypatch.setattr(clean.os, "_exit", exits.append)

        remove_git_clean_candidates(["tools/"], {".env"}, dry_run=False, keep_running_venv=keep)

        venv_files = {"tools/env/lib/.env", "tools/env/bin/python"} if keep else set()
        assert self._files(project) == {"tools/.env", *venv_files}
        assert exits == ([] if keep else [0])

    def test_kept_running_venv_holding_a_git_repository_stays_whole(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {"env/lib/a.py", "env/src/dep/.git/HEAD", "env/src/dep/m.py", "env/src/x"}
        self._write(project, *files)
        monkeypatch.setattr("sys.prefix", str(project / "env"))

        remove_git_clean_candidates(["env/"], set(), dry_run=False, keep_running_venv=True)

        assert self._files(project) == files

    def test_git_repository_beside_a_skipped_file_stays_whole(self, project: Path) -> None:
        self._write(project, "data/clone/.git/HEAD", "data/clone/.env", "data/clone/a", "data/.env")
        self._write(project, "data/junk")

        remove_git_clean_candidates(["data/"], {".env"}, dry_run=False)

        assert self._files(project) == {
            "data/clone/.git/HEAD",
            "data/clone/.env",
            "data/clone/a",
            "data/.env",
        }


class TestListGitCleanCandidates:
    @pytest.fixture(autouse=True)
    def real_git_clean_lookup(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # each test fakes ctx.run, so the real lookup runs no git
        monkeypatch.setattr(clean, "list_git_clean_candidates", list_git_clean_candidates)

    def test_clean_lists_candidates_even_in_dry_run(self, mock_ctx: Context) -> None:
        results = [
            MagicMock(stdout=""),
            MagicMock(returncode=1),
            MagicMock(stdout="build/\0logs/\0logs/a.log\0"),
        ]
        with (
            mock_ctx,
            patch.object(mock_ctx, "run", side_effect=results) as run,
            patch.object(clean, "remove_git_clean_candidates") as remove,
        ):
            CleanUtils().clean(exclude_patterns=["*.log"])

        assert run.call_args.args == (clean.LIST_IGNORED_COMMAND,)
        assert run.call_args.kwargs["dry_run"] is False
        assert remove.call_args.kwargs["candidates"] == ["build/", "logs/"]
        assert remove.call_args.kwargs["exclude_patterns"] == {
            "*.log",
            *CleanUtils()._get_default_exclude_patterns(),
        }

    def test_clean_never_lists_the_folder_it_runs_in(self, mock_ctx: Context) -> None:
        results = [
            MagicMock(stdout=""),
            MagicMock(returncode=1),
            MagicMock(stdout="./\0a.log\0"),
        ]
        with mock_ctx, patch.object(mock_ctx, "run", side_effect=results):
            assert list_git_clean_candidates(mock_ctx) == ["a.log"]

    def test_clean_in_an_ignored_folder_lists_nothing(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        result = MagicMock(stdout="", returncode=0)
        with mock_ctx, patch.object(mock_ctx, "run", return_value=result):
            assert list_git_clean_candidates(mock_ctx) == []

        out = strip_ansi(capsys.readouterr().out)
        assert out.startswith("- Skipping clean: git ignores this whole folder")

    def test_clean_with_an_ignored_bakefile_lists_nothing(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        bakefile = mock_ctx.obj.resolve_bakefile_path()
        assert bakefile is not None
        bakefile.touch()
        (bakefile.parent / "main.py").touch()
        result = MagicMock(stdout="bakefile.py\n")
        with mock_ctx, patch.object(mock_ctx, "run", return_value=result) as run:
            assert list_git_clean_candidates(mock_ctx) == []

        run.assert_called_once()
        asked = run.call_args.args[0]
        assert asked[asked.index("--") + 1 :] == [str(bakefile.resolve())]
        out = strip_ansi(capsys.readouterr().out)
        assert out.startswith("- Skipping clean: git ignores bakefile.py")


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
        assert clean.LIST_IGNORED_COMMAND in err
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
        assert clean.LIST_IGNORED_COMMAND in err
        assert "*.log" in err
        assert "*.tmp" in err
        patterns = err.split("● Exclude patterns  ")[1].splitlines()[0].split(", ")
        assert patterns == sorted(patterns)
        assert ".env" in err  # default excludes still applied

    def test_clean_all_says_it_has_no_exclude_patterns(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            CleanUtils().clean(remove_all=True)

        assert "● Exclude patterns  none\n" in strip_ansi(capsys.readouterr().err)

    def test_clean_removes_running_venv_by_default(self, mock_ctx: Context) -> None:
        with mock_ctx, patch.object(clean, "remove_git_clean_candidates") as remove:
            CleanUtils().clean()
        assert remove.call_args.kwargs["keep_running_venv"] is False
