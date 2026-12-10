import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import typer

from bake import Context, context
from bake.manage.tool_pins import TOOL_PINS
from bake.ui.logger import strip_ansi
from bakelib import LintSteps
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.python.space import PythonSpace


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
        assert "one-line-comments" in captured.err

    def test_lint_uses_ruff_and_ty_from_the_project_env(
        self,
        tmp_path: Path,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        venv_bin = tmp_path / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")
        venv_bin.mkdir(parents=True)
        for tool in ("ruff", "ty"):
            exe = venv_bin / (f"{tool}.exe" if sys.platform == "win32" else tool)
            exe.write_text("")
            exe.chmod(0o755)

        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        assert "uv run ruff format --exit-non-zero-on-format ." in err
        assert "uv run ruff check --fix --exit-non-zero-on-fix --extend-select ERA001 ." in err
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
        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        ruff = f"uv tool run ruff@{TOOL_PINS['ruff']}"
        ty = f"uv tool run ty@{TOOL_PINS['ty']}"
        assert f"{ruff} format --exit-non-zero-on-format ." in err
        assert f"{ruff} check --fix --exit-non-zero-on-fix --extend-select ERA001 ." in err
        # without --python, ty under uv tool run resolves imports against its own tool env
        assert f"{ty} check --python .venv --error-on-warning --no-progress ." in err

    def test_lint_turns_on_the_commented_out_code_rule(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            PythonSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        assert "ruff check --fix --exit-non-zero-on-fix --extend-select ERA001 ." in err

    @pytest.mark.parametrize(
        ("rules", "command"),
        [
            (
                ("ERA001", "T20"),
                "ruff check --fix --exit-non-zero-on-fix --extend-select ERA001,T20 .",
            ),
            ((), "ruff check --fix --exit-non-zero-on-fix ."),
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

    def test_a_bakebook_removes_the_one_line_comment_step(
        self, tmp_path: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        # a comment of two lines, which the plain Space's lint fails on
        (tmp_path / "module.py").write_text("value = 1\n# a comment worth keeping\n# needs more\n")

        class NoOneLineComments(PythonSpace):
            def _get_lint_steps(self) -> LintSteps:
                return super()._get_lint_steps().remove("one-line-comments")

        with mock_ctx:
            PythonSpace().lint(plan=True)
        assert "one-line-comments" in capsys.readouterr().out

        capsys.readouterr()
        with mock_ctx:
            NoOneLineComments().lint(plan=True)
        assert "one-line-comments" not in capsys.readouterr().out

        capsys.readouterr()
        with mock_ctx:
            NoOneLineComments().lint()
        assert "failed" not in capsys.readouterr().err

    def test_a_comment_of_two_lines_is_reported_with_its_line(self, tmp_path: Path) -> None:
        path = tmp_path / "module.py"
        path.write_text("value = 1\n# a comment worth keeping\n# needs more\n")

        problems = list(PythonSpace()._comment_problems(path, "module.py"))

        assert problems == [
            "module.py:2: a comment of 2 lines; "
            "a comment is one line, and only for a non-obvious why"
        ]

    @pytest.mark.parametrize("content", [b"\xff\xfe not utf-8\n", None])
    def test_a_file_it_cannot_read_is_reported_unchecked(
        self, tmp_path: Path, content: bytes | None
    ) -> None:
        path = tmp_path / "module.py"
        if content is None:
            path.mkdir()
        else:
            path.write_bytes(content)

        problems = list(PythonSpace()._comment_problems(path, "module.py"))

        assert problems == ["module.py: unreadable; its comments went unchecked"]

    def test_runs_pytest_with_coverage(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.test()
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "pytest" in capture_err
        assert "--cov=src" in capture_err
        assert "--cov-report=html" in capture_err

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

        python_space = PythonSpace()
        tools = python_space._get_required_cli_tools()
        assert "python" in tools
        assert tools["python"] is not None  # local tool with path prefixes

    def test_required_python_comes_from_the_venv_of_the_current_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # `bake -C <dir>` changes directory after bakelib is imported
        monkeypatch.chdir(tmp_path)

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

    def test_test_integration_with_verbose_adds_s_v_flags(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.test_integration(verbose=True)
        captured = capsys.readouterr()
        assert "-s -v" in captured.err

    def test_test_integration_without_verbose_no_extra_flags(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.test_integration(verbose=False)
        captured = capsys.readouterr()
        assert "-s -v" not in captured.err

    def test_test_integration_when_dir_doesnt_exist_calls_command_not_available(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with patch("bakelib.spaces.python.space.Path") as mock_path:
            mock_path.return_value.exists.return_value = False
            with mock_ctx, pytest.raises(typer.Exit):
                python_space.test_integration(verbose=False)
        captured = capsys.readouterr()
        assert "not available" in captured.err

    def test_test_all_runs_all_tests_when_unit_tests_exist(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with patch("bakelib.spaces.python.space.Path") as mock_path:
            mock_path.return_value.exists.return_value = True
            with mock_ctx:
                python_space.test_all()
        captured = capsys.readouterr()
        assert "tests/" in captured.err

    def test_test_all_calls_command_not_available_when_unit_tests_dont_exist(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with patch("bakelib.spaces.python.space.Path") as mock_path:
            mock_path.return_value.exists.return_value = False
            with mock_ctx, pytest.raises(typer.Exit):
                python_space.test_all()
        captured = capsys.readouterr()
        assert "not available" in captured.err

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

    def test_test_command_forwards_durations(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.test(durations=5)
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "tests/unit/" in capture_err
        assert "--durations=5" in capture_err

    def test_test_command_omits_durations_by_default(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        python_space = PythonSpace()
        with mock_ctx:
            python_space.test()
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "--durations" not in capture_err
        assert "-n auto" not in capture_err
