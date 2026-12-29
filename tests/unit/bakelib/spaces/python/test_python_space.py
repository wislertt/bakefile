import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import typer

from bake import Context, context
from bake.manage.tool_pins import TOOL_PINS
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.python.space import PythonSpace
from tests.utils.misc import write_pyproject


def test_python_space_is_base_space() -> None:
    assert issubclass(PythonSpace, BaseSpace)


class TestPythonSpace:
    def test_lint_runs_all_commands(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.lint()
        captured = capsys.readouterr()
        assert "toml-sort" in captured.err
        assert "ruff format" in captured.err
        assert "ruff check" in captured.err
        assert "ty check" in captured.err
        assert "deptry" in captured.err

    def test_lint_uses_ruff_and_ty_from_the_project_env(
        self,
        tmp_path: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(PythonSpace, "release_age_days", None)
        write_pyproject(tmp_path)
        venv_bin = tmp_path / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")
        venv_bin.mkdir(parents=True)
        for tool in ("ruff", "ty"):
            exe = venv_bin / (f"{tool}.exe" if sys.platform == "win32" else tool)
            exe.write_text("")
            exe.chmod(0o755)

        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        assert "uv run ruff format --check ." in err
        assert "uv run ruff check --no-fix --no-fix-only --extend-select ERA001 ." in err
        assert "uv run ty check --error-on-warning --no-progress ." in err
        assert "uv tool run" not in err

    def test_lint_falls_back_to_bake_pinned_ruff_and_ty(
        self,
        tmp_path: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(PythonSpace, "release_age_days", None)
        write_pyproject(tmp_path)
        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        ruff = f"uv tool run ruff@{TOOL_PINS['ruff']}"
        ty = f"uv tool run ty@{TOOL_PINS['ty']}"
        assert f"{ruff} format --check ." in err
        assert f"{ruff} check --no-fix --no-fix-only --extend-select ERA001 ." in err
        # without --python, ty under uv tool run resolves imports against its own tool env
        assert f"{ty} check --python .venv --error-on-warning --no-progress ." in err

    def test_lint_under_pre_commit_leaves_untracked_files_to_ty_and_deptry(
        self,
        tmp_path: Path,
        mock_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text(
            '[tool.deptry]\nextend_exclude = ["docs"]\n', encoding="utf-8"
        )
        monkeypatch.setattr(bake_settings, "pre_commit", True)
        untracked = ["new dir/", "pkg/[new].py", "!x.py", "-scratch.py", "b\\sl.py"]

        with mock_ctx, patch.object(PythonSpace, "_untracked_paths", return_value=untracked):
            ty, deptry = PythonSpace()._ty_check_args(), PythonSpace()._deptry_args()

        # an argv list: ty and deptry get each argument as written, with no shell quoting
        assert ty == [
            "--error-on-warning",
            "--no-progress",
            r"--exclude=new\ dir/",
            r"--exclude=pkg/\[new\].py",
            r"--exclude=\!x.py",
            "--exclude=-scratch.py",
            "--exclude=b?sl.py",
            ".",
        ]
        assert deptry == [
            ".",
            *("--extend-exclude", "docs"),
            *("--extend-exclude", r"new\ dir[/\\]"),
            *("--extend-exclude", r"pkg[/\\]\[new\]\.py$"),
            *("--extend-exclude", r"!x\.py$"),
            *("--extend-exclude", r"\-scratch\.py$"),
            *("--extend-exclude", r"b\\sl\.py$"),
        ]

    def test_untracked_paths_splits_the_nul_separated_git_output(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(bake_settings, "pre_commit", True)
        done = subprocess.CompletedProcess([], 0, stdout="new dir/\0pkg/a b.py\0", stderr="")

        with patch.object(PythonSpace, "_python_run", return_value=done) as run:
            assert PythonSpace()._untracked_paths() == ["new dir/", "pkg/a b.py"]

        assert run.call_args.args[0].startswith("git ls-files -z --others --exclude-standard")

    def test_lint_under_pre_commit_keeps_ruff_off_untracked_files(self, mock_ctx: Context) -> None:
        untracked = ["new dir/", "pkg/[new].py", "a,b.py", "b\\sl.py", "é.py"]

        with mock_ctx, patch.object(PythonSpace, "_untracked_paths", return_value=untracked):
            space = PythonSpace()
            format_args, check_args = space._ruff_format_args(), space._ruff_check_args()

        exclude = [
            "--config",
            'extend-exclude=["./new dir/", "./pkg/[[]new[]].py", "./a,b.py", "./b?sl.py", '
            '"./é.py"]',
        ]
        assert format_args == [*exclude, "."]
        assert check_args == ["--extend-select", "ERA001", *exclude, "."]

    def test_lint_by_hand_checks_untracked_files_too(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        assert "--error-on-warning --no-progress ." in err
        assert "uv run deptry .\n" in err
        assert "format --check ." in err
        assert "--extend-select ERA001 ." in err

    def test_lint_turns_on_the_commented_out_code_rule(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        assert "ruff check --no-fix --no-fix-only --extend-select ERA001 ." in err

    @pytest.mark.parametrize(
        ("rules", "command"),
        [
            (
                ("ERA001", "T20"),
                "ruff check --no-fix --no-fix-only --extend-select ERA001,T20 .",
            ),
            ((), "ruff check --no-fix --no-fix-only ."),
        ],
    )
    def test_a_bakebook_changes_or_empties_the_extra_ruff_rules(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        rules: tuple[str, ...],
        command: str,
    ) -> None:
        class OwnRulesBakebook(PythonSpace):
            ruff_extend_select = rules

        with mock_ctx:
            OwnRulesBakebook().lint()

        assert command in strip_ansi(capsys.readouterr().err)

    def test_setup_dev_runs_uv_sync(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.setup_dev()
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "uv sync" in capture_err
        assert "--all-extras" in capture_err
        assert "--all-groups" in capture_err
        assert "--frozen" in capture_err

    def test_get_python_version_returns_none_when_file_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from bakelib.spaces.python.space import PythonSpace

        monkeypatch.chdir(tmp_path)
        result = PythonSpace._get_python_version()
        assert result is None

    def test_get_python_version_returns_version_when_file_exists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from bakelib.spaces.python.space import PythonSpace

        python_version_file = tmp_path / ".python-version"
        python_version_file.write_text("3.14\n")
        monkeypatch.chdir(tmp_path)
        result = PythonSpace._get_python_version()
        assert result == "3.14"

    def test_get_required_cli_tools_includes_python_tool(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        python_version_file = tmp_path / ".python-version"
        python_version_file.write_text("3.14\n")
        monkeypatch.chdir(tmp_path)
        write_pyproject(tmp_path)

        python_space = PythonSpace()
        tools = python_space._get_required_cli_tools()
        assert "python" in tools
        assert tools["python"] is not None  # local tool with path prefixes

    def test_required_python_comes_from_the_venv_of_the_current_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # `bake -C <dir>` changes directory after bakelib is imported
        monkeypatch.chdir(tmp_path)
        write_pyproject(tmp_path)

        tools = PythonSpace()._get_required_cli_tools()

        venv_bin = tmp_path.resolve() / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")
        assert tools["python"] == {venv_bin}
        assert tools[".venv/bin/python"] == {venv_bin}

    def test_assert_tools_only_warns_when_the_venv_is_not_activated(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        def which(name: str) -> str | None:
            return None if name == "python" else f"/usr/bin/{name}"

        ctx = context(chdir=tmp_path)
        with ctx, patch("bakelib.spaces.base._tools.shutil.which", which):
            PythonSpace()._assert_tools()
        captured = strip_ansi(capsys.readouterr().err)
        assert "python: not found in PATH" in captured
        assert "source .venv/bin/activate" in captured
        assert "Missing tools" not in captured

    def test_assert_tools_fails_without_the_venv(self, tmp_path: Path) -> None:
        def which(name: str) -> str | None:
            return None if "python" in name else f"/usr/bin/{name}"

        ctx = context(chdir=tmp_path)
        with (
            ctx,
            patch("bakelib.spaces.base._tools.shutil.which", which),
            pytest.raises(typer.Exit),
        ):
            PythonSpace()._assert_tools()

    def test_update_runs_lock_upgrade_and_sync(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.update()
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "uv lock --upgrade" in capture_err
        assert "uv sync" in capture_err
        assert "--all-extras" in capture_err
        assert "--all-groups" in capture_err

    def test_version_property_returns_version_from_pyproject(self, mock_ctx: Context) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            result = python_space._version
        assert result == "0.0.0"

    def test_test_with_markers(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space._test(tests_paths="tests/", markers="not slow")
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert '-m "not slow"' in capture_err

    def test_test_adds_n_auto_when_parallel_and_xdist_installed(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx, patch("importlib.util.find_spec", return_value=object()):
            python_space._test(tests_paths="tests/", parallel=True)
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "-n auto" in capture_err

    @pytest.mark.parametrize(
        ("ci", "platform", "prefix", "workers"),
        [
            (False, "darwin", "nice -n 19 uv run pytest", "-n auto --maxprocesses 3"),
            (False, "win32", "uv run pytest", "-n auto --maxprocesses 3"),
            (True, "linux", "uv run pytest", "-n auto"),
        ],
    )
    def test_test_runs_nice_with_limited_workers_only_off_ci(
        self,
        ci: bool,
        platform: str,
        prefix: str,
        workers: str,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(bake_settings, "ci", ci)
        python_space = PythonSpace()
        with (
            mock_ctx,
            patch("importlib.util.find_spec", return_value=object()),
            patch.object(sys, "platform", platform),
            patch("bakelib.spaces.python.space.considerate_concurrency", return_value=3),
        ):
            python_space._test(tests_paths="tests/", parallel=True, coverage_report=False)
        command = next(
            line for line in strip_ansi(capsys.readouterr().err).splitlines() if "pytest" in line
        )
        assert command.split(maxsplit=1)[1] == f"{prefix} tests/ {workers}"

    def test_test_skips_parallel_when_xdist_not_installed(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx, patch("importlib.util.find_spec", return_value=None):
            python_space._test(tests_paths="tests/", parallel=True)
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "-n auto" not in capture_err

    def test_test_skips_parallel_when_not_requested(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx, patch("importlib.util.find_spec", return_value=object()):
            python_space._test(tests_paths="tests/", parallel=False)
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "-n auto" not in capture_err

    def test_test_with_durations(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space._test(tests_paths="tests/", durations=10)
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "--durations=10" in capture_err

    def test_test_with_verbose(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space._test(tests_paths="tests/", verbose=True)
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "-s -v" in capture_err

    def test_test_with_extra_args(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space._test(
                tests_paths="tests/", extra_args="--cov-report=term --cov-report=xml"
            )
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "--cov-report=term --cov-report=xml" in capture_err

    def test_test_with_markers_and_extra_args(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space._test(
                tests_paths="tests/",
                coverage_path="abcs_dk",
                markers="not slow",
                extra_args="--cov-report=term --cov-report=xml",
            )
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "--cov=abcs_dk" in capture_err
        assert '-m "not slow"' in capture_err
        assert "--cov-report=term --cov-report=xml" in capture_err
