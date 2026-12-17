import logging
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import typer

from _bake_launcher.target_python import can_find_package as _can_find_package
from _bake_launcher.target_python import can_import as _can_import
from _bake_launcher.target_python import find_bakefile_python, find_project_python
from _bake_launcher.target_python import find_project_root as _find_project_root
from bake.manage.find_python import (
    StaleScriptEnvError,
    find_python_path,
    is_standalone_bakefile,
    resync_script_env,
    uv_python_find,
)
from bake.ui import run, run_uv
from bake.ui.logger import (
    capsys_to_logs,
    count_message_in_logs,
    has_messages_in_logs,
    setup_logging,
    strip_ansi,
)
from bake.utils import BakebookError
from bake.utils.constants import CMD_BAKEFILE, CMD_INIT, DEFAULT_FILE_NAME
from bake.utils.exceptions import PythonNotFoundError
from bake.utils.settings import bake_settings
from tests.utils.cli import RunCli
from tests.utils.misc import xfail_on_local_failure

STALE_UV_CACHE_WARNING = (
    "Local failure likely due to a stale uv cache. Run `uv cache clean` and re-run."
)


def assert_bakefile_level_python_exe(python_path: Path):
    assert python_path.exists()
    result = run_uv(["cache", "dir"])
    assert result.stdout.strip() in str(python_path)
    assert "python" in python_path.name.lower()
    return True


def assert_project_level_python_exe(python_path: Path, project_folder: Path):
    assert python_path.exists()
    assert ".venv" in python_path.as_posix()
    assert "python" in python_path.name.lower()
    assert python_path.as_posix().startswith(project_folder.as_posix())
    return True


def test_find_python_with_inline_metadata_without_lock_and_venv(
    empty_project_folder: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Case: bakefile.py with inline metadata, no lock, no venv.

    If this test fails locally, try `uv cache clean` first.
    """
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    dummy_test_package = "leetcode-py-sdk"
    # Add inline metadata and dependency (no lock, no venv yet)
    run_uv(
        ["add", dummy_test_package, "--script", str(bakefile_path.name)], cwd=bakefile_path.parent
    )

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert assert_bakefile_level_python_exe(python_path)

    result = run_uv(["pip", "list", "--python", str(python_path)])
    assert isinstance(result.stdout, str)
    assert dummy_test_package in result.stdout

    with xfail_on_local_failure(warning=STALE_UV_CACHE_WARNING):
        assert count_message_in_logs(logs, message=r"\[run\].*uv") == 4
        assert has_messages_in_logs(
            logs,
            [
                "Bakefile has inline metadata -> bakefile-level Python",
                "No bakefile Python found",
                "No bakefile lock found",
                "Creating bakefile lock and syncing",
                "Found bakefile Python at",
            ],
        )


def test_find_python_with_inline_metadata_with_lock_and_venv(
    empty_project_folder: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Case: bakefile.py with inline metadata, with lock and venv already set up."""
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    dummy_test_package = "leetcode-py-sdk"
    # Add inline metadata and dependency
    run_uv(
        ["add", dummy_test_package, "--script", str(bakefile_path.name)], cwd=bakefile_path.parent
    )
    # Explicitly set up lock and venv (simulating pre-existing environment)
    run_uv(["lock", "--script", str(bakefile_path.name)], check=True, cwd=bakefile_path.parent)
    run_uv(["sync", "--script", str(bakefile_path.name)], check=True, cwd=bakefile_path.parent)
    # an environment bake did not sync is synced once, which records its lock
    find_python_path(bakefile_path)

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert count_message_in_logs(logs, message=r"\[run\].*uv") == 1
    assert has_messages_in_logs(
        logs,
        [
            "Bakefile has inline metadata -> bakefile-level Python",
            "Found bakefile Python at",
        ],
    )
    assert assert_bakefile_level_python_exe(python_path)


def test_find_python_with_inline_metadata_with_lock_without_venv(
    empty_project_folder: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Case: bakefile.py with inline metadata, with lock but no venv.

    If this test fails locally, try `uv cache clean` first.
    """
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    run_uv(["lock", "--script", str(bakefile_path.name)], cwd=bakefile_path.parent)

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert assert_bakefile_level_python_exe(python_path)

    with xfail_on_local_failure(warning=STALE_UV_CACHE_WARNING):
        assert count_message_in_logs(logs, message=r"\[run\].*uv") == 4
        assert has_messages_in_logs(
            logs,
            [
                "Bakefile has inline metadata -> bakefile-level Python",
                "No bakefile Python found",
                "Found bakefile lock",
                "Syncing bakefile with frozen lock",
                "Found bakefile Python at",
            ],
        )


def test_find_python_with_uv_project_with_lock_and_venv(
    uv_project_folder_without_dep: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: uv project with lock and venv already set up."""
    _ = isolate_virtual_env
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = uv_project_folder_without_dep / DEFAULT_FILE_NAME
    dummy_test_package = "leetcode-py-sdk"
    run_uv(["add", dummy_test_package], cwd=uv_project_folder_without_dep)

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert count_message_in_logs(logs, message=r"\[run\].*uv") == 1
    assert has_messages_in_logs(
        logs,
        [
            "No inline metadata -> project-level Python",
            re.escape(f"Found project Python at {python_path} (source: virtual environment)"),
        ],
    )
    assert assert_project_level_python_exe(python_path, uv_project_folder_without_dep)
    result = run_uv(["pip", "list"], cwd=uv_project_folder_without_dep)
    assert isinstance(result.stdout, str)
    assert dummy_test_package in result.stdout


def test_find_python_with_uv_project_without_lock_and_venv(
    uv_project_folder_without_dep: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: uv project without lock and venv."""
    # Arrange ================
    _ = isolate_virtual_env
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = uv_project_folder_without_dep / DEFAULT_FILE_NAME

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert count_message_in_logs(logs, message=r"\[run\].*uv") == 4
    assert has_messages_in_logs(
        logs,
        [
            "No inline metadata -> project-level Python",
            "No project Python found",
            "No project lock found",
            "Creating project lock and syncing",
            re.escape(f"Found project Python at {python_path} (source: virtual environment)"),
        ],
    )
    assert assert_project_level_python_exe(python_path, uv_project_folder_without_dep)


def test_find_python_with_uv_project_with_lock_without_venv(
    uv_project_folder_without_dep: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: uv project with lock but no venv."""
    _ = isolate_virtual_env
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = uv_project_folder_without_dep / DEFAULT_FILE_NAME
    run_uv(["lock"], cwd=uv_project_folder_without_dep)

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert count_message_in_logs(logs, message=r"\[run\].*uv") == 3
    assert has_messages_in_logs(
        logs,
        [
            "No inline metadata -> project-level Python",
            "No project Python found",
            "Found project lock at",
            "Syncing project with frozen lock",
            re.escape(f"Found project Python at {python_path} (source: virtual environment)"),
        ],
    )
    assert assert_project_level_python_exe(python_path, uv_project_folder_without_dep)


def test_find_python_with_empty_project_no_inline_metadata(
    empty_project_folder_no_inline: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: empty project without inline metadata and no pyproject.toml - should raise error."""
    _ = isolate_virtual_env
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = empty_project_folder_no_inline / DEFAULT_FILE_NAME

    # Act ====================
    _ = capfd.readouterr()
    with pytest.raises(PythonNotFoundError) as exc_info:
        find_python_path(bakefile_path)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert has_messages_in_logs(
        logs,
        [
            "No inline metadata -> project-level Python",
        ],
    )
    error_message = str(exc_info.value)
    assert "No pyproject.toml found in" in error_message
    assert str(bakefile_path.parent) in error_message


def test_find_python_with_invalid_inline(
    empty_project_folder_no_inline: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: inline metadata exists but missing 'bakefile' dependency."""
    # Arrange ================
    _ = isolate_virtual_env
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = empty_project_folder_no_inline / DEFAULT_FILE_NAME
    run_uv(["init", "--script", str(bakefile_path.name)], cwd=empty_project_folder_no_inline)

    # Act ====================
    _ = capfd.readouterr()
    with pytest.raises(BakebookError) as exc_info:
        find_python_path(bakefile_path)

    # Assert =================
    error_message = str(exc_info.value)
    assert "Invalid inline metadata" in error_message
    assert str(bakefile_path) in error_message
    assert "PEP 723 metadata exists but 'bakefile' dependency is missing. " in error_message


def test_inline_metadata_without_bakefile_points_to_add_inline(tmp_path: Path) -> None:
    bakefile_path = tmp_path / DEFAULT_FILE_NAME
    bakefile_path.write_text("# /// script\n# dependencies = []\n# ///\n")

    with pytest.raises(BakebookError) as exc_info:
        is_standalone_bakefile(bakefile_path)

    assert "'bakefile' dependency is missing" in str(exc_info.value)
    assert str(exc_info.value).endswith("Run 'bakefile add-inline' to fix.")


def test_find_python_with_no_bakefile(
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Case: bakefile.py does not exist - should raise FileNotFoundError."""
    # Arrange ================
    setup_logging(
        level_per_module={"": logging.DEBUG},
        is_pretty_log=False,
    )
    bakefile_path = tmp_path / DEFAULT_FILE_NAME
    # Don't create the bakefile.py file

    # Act ====================
    _ = capfd.readouterr()
    with pytest.raises(PythonNotFoundError) as exc_info:
        find_python_path(bakefile_path)

    # Assert =================
    error_message = str(exc_info.value)
    assert str(bakefile_path) in error_message


class TestFindBakefilePython:
    """find_bakefile_python identifies the script env via pyvenv.cfg prompt,
    not uv's debug log prose."""

    @staticmethod
    def _make_venv(tmp_path: Path, prompt: str | None = "bakefile.py") -> Path:
        env_bin = tmp_path / "env" / "bin"
        env_bin.mkdir(parents=True)
        if prompt is not None:
            (tmp_path / "env" / "pyvenv.cfg").write_text(f"home = /x\nprompt = {prompt}\n")
        python = env_bin / "python"
        python.touch()
        return python

    @staticmethod
    def _mock_uv_result(python_path: Path) -> MagicMock:
        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 0
        mock_result.stdout = f"{python_path}\n"
        mock_result.stderr = ""
        return mock_result

    def test_returns_python_from_script_env(self, tmp_path: Path) -> None:
        python_path = self._make_venv(tmp_path, prompt="bakefile.py")
        bakefile_path = tmp_path / "bakefile.py"
        bakefile_path.touch()

        with patch(
            "bake.manage.find_python.run_uv", return_value=self._mock_uv_result(python_path)
        ):
            assert find_bakefile_python(bakefile_path, uv_python_find) == python_path

    def test_returns_none_for_non_venv_python(self, tmp_path: Path) -> None:
        python_path = tmp_path / "usr" / "bin" / "python3"
        python_path.parent.mkdir(parents=True)
        python_path.touch()
        bakefile_path = tmp_path / "bakefile.py"
        bakefile_path.touch()

        with patch(
            "bake.manage.find_python.run_uv", return_value=self._mock_uv_result(python_path)
        ):
            assert find_bakefile_python(bakefile_path, uv_python_find) is None

    def test_returns_none_for_venv_with_other_prompt(self, tmp_path: Path) -> None:
        python_path = self._make_venv(tmp_path, prompt="some-project")
        bakefile_path = tmp_path / "bakefile.py"
        bakefile_path.touch()

        with patch(
            "bake.manage.find_python.run_uv", return_value=self._mock_uv_result(python_path)
        ):
            assert find_bakefile_python(bakefile_path, uv_python_find) is None

    def test_returns_none_for_venv_without_prompt_key(self, tmp_path: Path) -> None:
        python_path = self._make_venv(tmp_path, prompt=None)
        bakefile_path = tmp_path / "bakefile.py"
        bakefile_path.touch()

        with patch(
            "bake.manage.find_python.run_uv", return_value=self._mock_uv_result(python_path)
        ):
            assert find_bakefile_python(bakefile_path, uv_python_find) is None

    def test_returns_none_when_pyvenv_cfg_exists_without_prompt_key(self, tmp_path: Path) -> None:
        # unlike prompt=None above, pyvenv.cfg exists but carries no
        # prompt line, so the scan runs to the end without a match
        python_path = self._make_venv(tmp_path, prompt=None)
        (python_path.parent.parent / "pyvenv.cfg").write_text("home = /x\n")
        bakefile_path = tmp_path / "bakefile.py"
        bakefile_path.touch()

        with patch(
            "bake.manage.find_python.run_uv", return_value=self._mock_uv_result(python_path)
        ):
            assert find_bakefile_python(bakefile_path, uv_python_find) is None

    def test_returns_none_on_non_zero_returncode(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / "bakefile.py"
        bakefile_path.touch()
        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 1
        mock_result.stdout = ""
        mock_result.stderr = "error"

        with patch("bake.manage.find_python.run_uv", return_value=mock_result):
            assert find_bakefile_python(bakefile_path, uv_python_find) is None


class TestFindProjectPythonEdgeCases:
    """Tests for find_project_python edge cases."""

    def test_find_project_python_returns_none_on_non_zero_returncode(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Case: uv python find returns non-zero returncode."""
        # Arrange ================
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)

        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 1
        mock_result.stdout = ""
        mock_result.stderr = "error: some error"

        with patch("bake.manage.find_python.run_uv", return_value=mock_result):
            # Act ====================
            _ = capfd.readouterr()
            result = find_project_python(tmp_path, uv_python_find)

            # Assert =================
            assert result is None
            logs = capsys_to_logs(capfd)
            assert has_messages_in_logs(logs, ["No project Python found"])

    def test_find_project_python_returns_none_on_pattern_mismatch(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Case: uv python find succeeds but stderr doesn't match expected pattern."""
        # Arrange ================
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)

        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 0
        mock_result.stdout = "/usr/bin/python3"
        mock_result.stderr = "Some other output that doesn't match pattern"

        with patch("bake.manage.find_python.run_uv", return_value=mock_result):
            # Act ====================
            _ = capfd.readouterr()
            result = find_project_python(tmp_path, uv_python_find)

            # Assert =================
            assert result is None
            logs = capsys_to_logs(capfd)
            assert has_messages_in_logs(logs, ["No project Python found"])

    def test_find_project_python_returns_none_on_source_mismatch(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Case: stderr matches pattern but source is not virtual environment."""
        # Arrange ================
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)

        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 0
        mock_result.stdout = "/usr/bin/python3.12"
        mock_result.stderr = "Found `python3.12` at `/usr/bin/python3.12` (custom)"

        with patch("bake.manage.find_python.run_uv", return_value=mock_result):
            # Act ====================
            _ = capfd.readouterr()
            result = find_project_python(tmp_path, uv_python_find)

            # Assert =================
            assert result is None
            logs = capsys_to_logs(capfd)
            assert has_messages_in_logs(logs, ["No project Python found"])

    def test_find_project_python_returns_none_on_path_mismatch(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Case: Python path from stderr log doesn't match stdout (inconsistent output)."""
        # Arrange ================
        setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)

        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 0
        # stdout has one path
        mock_result.stdout = "/usr/bin/python3.12"
        # stderr has different path
        mock_result.stderr = "Found `python3.12` at `/usr/bin/python3.11` (virtual environment)"

        with patch("bake.manage.find_python.run_uv", return_value=mock_result):
            # Act ====================
            _ = capfd.readouterr()
            result = find_project_python(tmp_path, uv_python_find)

            # Assert =================
            assert result is None
            logs = capsys_to_logs(capfd)
            assert has_messages_in_logs(
                logs,
                ["Python path mismatch between log and stdout", "No project Python found"],
            )

    def test_find_project_python_skips_active_venv_uv_rejected(self, tmp_path: Path) -> None:
        mock_result = MagicMock(spec=subprocess.CompletedProcess)
        mock_result.returncode = 0
        mock_result.stdout = "/proj/.venv/bin/python\n"
        mock_result.stderr = (
            "DEBUG Found `cpython-3.15.2` at `/repo/.venv/bin/python`"
            " (active virtual environment)\n"
            "DEBUG Skipping interpreter at `/repo/.venv/bin/python` from active virtual"
            " environment: does not satisfy request `3.14`\n"
            "DEBUG Found `cpython-3.14.10` at `/proj/.venv/bin/python` (virtual environment)\n"
        )

        with patch("bake.manage.find_python.run_uv", return_value=mock_result):
            assert find_project_python(tmp_path, uv_python_find) == Path("/proj/.venv/bin/python")


class TestFindProjectRoot:
    """Tests for _find_project_root."""

    def test_returns_parent_when_pyproject_adjacent(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("")
        (tmp_path / "bakefile.py").write_text("")
        bakefile_path = tmp_path / "bakefile.py"

        result = _find_project_root(bakefile_path)

        assert result == tmp_path

    def test_returns_ancestor_when_pyproject_in_parent(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("")
        sub = tmp_path / "sub"
        sub.mkdir()
        bakefile_path = sub / "bakefile.py"
        bakefile_path.write_text("")

        result = _find_project_root(bakefile_path)

        assert result == tmp_path

    def test_returns_nearest_pyproject_in_nested_structure(self, tmp_path: Path) -> None:
        # Two pyproject.toml — should find the nearest one going up
        (tmp_path / "pyproject.toml").write_text("")
        mid = tmp_path / "mid"
        mid.mkdir()
        (mid / "pyproject.toml").write_text("")
        sub = mid / "sub"
        sub.mkdir()
        bakefile_path = sub / "bakefile.py"
        bakefile_path.write_text("")

        result = _find_project_root(bakefile_path)

        assert result == mid

    def test_returns_none_when_no_pyproject(self, tmp_path: Path) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        bakefile_path = sub / "bakefile.py"
        bakefile_path.write_text("")

        result = _find_project_root(bakefile_path)

        assert result is None


def test_find_python_project_root_subfolder_with_lock_and_venv(
    uv_project_folder_without_dep: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: bakefile in subfolder, pyproject.toml + uv.lock + .venv at root."""
    _ = isolate_virtual_env
    # Arrange ================
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    # Move bakefile into subfolder
    subfolder = uv_project_folder_without_dep / "sub"
    subfolder.mkdir()
    bakefile_src = uv_project_folder_without_dep / DEFAULT_FILE_NAME
    bakefile_dst = subfolder / DEFAULT_FILE_NAME
    bakefile_src.rename(bakefile_dst)
    # Set up lock and venv at project root
    run_uv(["add", "leetcode-py-sdk"], cwd=uv_project_folder_without_dep)

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_dst)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert has_messages_in_logs(
        logs,
        [
            "No inline metadata -> project-level Python",
            re.escape(f"Found project Python at {python_path} (source: virtual environment)"),
        ],
    )
    assert assert_project_level_python_exe(python_path, uv_project_folder_without_dep)


def test_find_python_project_root_subfolder_no_lock_no_venv(
    uv_project_folder_without_dep: Path,
    capfd: pytest.CaptureFixture[str],
    isolate_virtual_env: None,
) -> None:
    """Case: bakefile in subfolder, pyproject.toml at root, no lock/venv."""
    _ = isolate_virtual_env
    # Arrange ================
    setup_logging(level_per_module={"": logging.DEBUG}, is_pretty_log=False)
    subfolder = uv_project_folder_without_dep / "sub"
    subfolder.mkdir()
    bakefile_src = uv_project_folder_without_dep / DEFAULT_FILE_NAME
    bakefile_dst = subfolder / DEFAULT_FILE_NAME
    bakefile_src.rename(bakefile_dst)

    # Act ====================
    _ = capfd.readouterr()
    python_path = find_python_path(bakefile_dst)

    # Assert =================
    logs = capsys_to_logs(capfd)
    assert has_messages_in_logs(
        logs,
        [
            "No inline metadata -> project-level Python",
            "No project Python found",
            "No project lock found",
            "Creating project lock and syncing",
            re.escape(f"Found project Python at {python_path} (source: virtual environment)"),
        ],
    )
    assert assert_project_level_python_exe(python_path, uv_project_folder_without_dep)


def test_find_python_standalone_in_project_subfolder(
    uv_project_folder_without_dep: Path,
    run_cli: RunCli,
) -> None:
    """Case: standalone bakefile in subfolder with pyproject.toml in ancestor.

    Should use bakefile-level Python (PEP 723), ignoring project root.
    """
    # Arrange ================
    subfolder = uv_project_folder_without_dep / "sub"
    subfolder.mkdir()
    run_cli(
        command=CMD_BAKEFILE,
        dir_path=subfolder,
        args=[CMD_INIT, "--inline"],
    )
    run(
        ["bakefile", "add", f"bakefile @ {Path.cwd().as_posix()}"],
        cwd=subfolder,
    )
    bakefile_path = subfolder / DEFAULT_FILE_NAME
    run_uv(
        ["add", "leetcode-py-sdk", "--script", str(bakefile_path.name)],
        cwd=subfolder,
    )

    # Act ====================
    python_path = find_python_path(bakefile_path)

    # Assert =================
    # Bakefile-level Python lives in uv cache, not in project .venv
    assert assert_bakefile_level_python_exe(python_path)


class TestCanImport:
    def test_returns_true_when_module_importable(self) -> None:
        assert _can_import(Path(sys.executable), "bake") is True

    def test_returns_false_when_module_missing(self) -> None:
        assert _can_import(Path(sys.executable), "bake_module_that_does_not_exist") is False


class TestCanFindPackage:
    def test_finds_an_installed_package(self) -> None:
        assert _can_find_package(Path(sys.executable), "bake") is True

    def test_misses_a_package_not_installed(self) -> None:
        assert _can_find_package(Path(sys.executable), "bake_module_that_does_not_exist") is False

    def test_misses_a_folder_left_without_the_package(self, tmp_path: Path) -> None:
        venv = tmp_path / "venv"
        run_uv(["venv", "--quiet", str(venv)])
        site_packages = next(
            candidate
            for pattern in ("lib/python*/site-packages", "Lib/site-packages")
            for candidate in venv.glob(pattern)
        )
        # an uninstall can leave the folder behind, which Python reads as a namespace package
        (site_packages / "leftover" / "__pycache__").mkdir(parents=True)
        python = (
            next(venv.glob("bin/python"))
            if sys.platform != "win32"
            else venv / "Scripts" / "python.exe"
        )
        assert _can_find_package(python, "leftover") is False


class TestFindPythonPathStandaloneEnvValidation:
    def test_returns_found_python_when_probe_passes(self, empty_project_folder: Path) -> None:
        """Healthy script env: probe passes, no re-sync."""
        found = Path("/found/env/bin/python")
        bakefile_path = empty_project_folder / DEFAULT_FILE_NAME

        with (
            patch("_bake_launcher.target_python.find_bakefile_python", return_value=found),
            patch("_bake_launcher.target_python.can_find_package", return_value=True) as probe,
            patch("bake.manage.find_python._create_bakefile_venv") as create,
        ):
            result = find_python_path(bakefile_path)

        assert result == found
        probe.assert_called_once_with(found, "bake")
        create.assert_not_called()

    def test_resyncs_when_found_python_cannot_import(
        self, empty_project_folder: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Broken script env (probe fails): falls through to re-sync with visible warning."""
        found = Path("/broken/env/bin/python")
        created = Path("/fresh/env/bin/python")
        bakefile_path = empty_project_folder / DEFAULT_FILE_NAME

        with (
            patch("_bake_launcher.target_python.find_bakefile_python", return_value=found),
            patch("_bake_launcher.target_python.can_find_package", return_value=False),
            patch("bake.manage.find_python._create_bakefile_venv", return_value=created) as create,
        ):
            result = find_python_path(bakefile_path)

        assert result == created
        create.assert_called_once_with(bakefile_path)
        err = strip_ansi(capfd.readouterr().err)
        # str(Path(...)): output renders via Path str(), separator differs on Windows
        assert (
            f"Script environment at {Path('/broken/env/bin/python')} is broken "
            "(cannot find bake). Re-syncing." in err
        )


_INLINE_BAKEFILE = '# /// script\n# dependencies = ["bakefile"]\n# ///\n'


class TestResyncScriptEnv:
    def test_reinstalls_the_env_and_warns(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(_INLINE_BAKEFILE)
        (tmp_path / f"{DEFAULT_FILE_NAME}.lock").write_text("")
        healed = Path("/healed/bin/python")

        with (
            patch("bake.manage.find_python.run_uv") as uv,
            patch("bake.manage.find_python.find_bakefile_python", return_value=healed),
        ):
            result = resync_script_env(bakefile_path, Path("/broken/bin/python"), "bake.cli.bake")

        assert result == healed
        assert uv.call_args.args[0] == [
            "sync",
            "--script",
            DEFAULT_FILE_NAME,
            "--frozen",
            "--reinstall",
        ]
        err = strip_ansi(capfd.readouterr().err)
        assert (
            f"Script environment at {Path('/broken/bin/python')} is broken "
            "(cannot import bake.cli.bake). Re-syncing." in err
        )

    def test_a_missing_lock_is_created_before_the_sync(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(_INLINE_BAKEFILE)

        with (
            patch("bake.manage.find_python.run_uv") as uv,
            patch("_bake_launcher.target_python.find_bakefile_python", return_value=None),
            patch(
                "bake.manage.find_python.find_bakefile_python",
                return_value=tmp_path / "env" / "bin" / "python",
            ),
        ):
            find_python_path(bakefile_path)

        assert [call.args[0] for call in uv.call_args_list] == [
            ["lock", "--script", DEFAULT_FILE_NAME],
            ["sync", "--script", DEFAULT_FILE_NAME, "--frozen"],
        ]

    def test_a_sync_records_the_lock_in_the_env(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(_INLINE_BAKEFILE)
        (tmp_path / f"{DEFAULT_FILE_NAME}.lock").write_text("lock b")
        python = tmp_path / "env" / "bin" / "python"
        python.parent.mkdir(parents=True)
        (tmp_path / "env" / "bake-synced.lock").write_text("lock a")

        with (
            patch("bake.manage.find_python.run_uv"),
            patch("bake.manage.find_python.find_bakefile_python", return_value=python),
        ):
            resync_script_env(bakefile_path, python, "bake.cli.bake")

        assert (tmp_path / "env" / "bake-synced.lock").read_text() == "lock b"

    def test_a_sync_succeeds_when_the_synced_lock_cannot_be_written(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(_INLINE_BAKEFILE)
        (tmp_path / f"{DEFAULT_FILE_NAME}.lock").write_text("lock a")
        python = tmp_path / "env" / "bin" / "python"
        # a folder in the synced lock's place can be neither unlinked nor written on any platform
        (tmp_path / "env" / "bake-synced.lock").mkdir(parents=True)

        with (
            patch("bake.manage.find_python.run_uv"),
            patch("bake.manage.find_python.find_bakefile_python", return_value=python),
        ):
            assert resync_script_env(bakefile_path, python, "bake.cli.bake") == python

    @pytest.mark.parametrize(
        ("synced", "reinvoked"),
        [
            pytest.param("lock b", False, id="stale environment"),
            pytest.param("lock a", False, id="environment without bake"),
            pytest.param("lock a", True, id="environment that failed in the re-invocation"),
        ],
    )
    def test_a_failed_sync_leaves_no_synced_lock(
        self, tmp_path: Path, synced: str, reinvoked: bool
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(_INLINE_BAKEFILE)
        (tmp_path / f"{DEFAULT_FILE_NAME}.lock").write_text("lock a")
        python = tmp_path / "env" / "bin" / "python"
        python.parent.mkdir(parents=True)
        synced_lock = tmp_path / "env" / "bake-synced.lock"
        synced_lock.write_text(synced)
        failure = typer.Exit(2)

        with (
            patch("bake.manage.find_python.run_uv", side_effect=failure),
            patch("_bake_launcher.target_python.find_bakefile_python", return_value=python),
            patch("_bake_launcher.target_python.can_find_package", return_value=False),
        ):
            if reinvoked:
                assert resync_script_env(bakefile_path, python, "bake.cli.bake") is None
            else:
                with pytest.raises(typer.Exit):
                    find_python_path(bakefile_path)

        assert not synced_lock.exists()

    def test_a_failed_sync_returns_none(self, tmp_path: Path) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(_INLINE_BAKEFILE)
        failure = typer.Exit(2)

        with patch("bake.manage.find_python._create_bakefile_venv", side_effect=failure):
            result = resync_script_env(bakefile_path, Path("/broken/bin/python"), "bake.cli.bake")

        assert result is None

    @pytest.mark.parametrize("content", [None, "print('no inline metadata')\n"])
    def test_skips_a_missing_or_project_level_bakefile(
        self, tmp_path: Path, content: str | None, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        if content is not None:
            bakefile_path.write_text(content)

        with patch("bake.manage.find_python._create_bakefile_venv") as create:
            result = resync_script_env(bakefile_path, Path("/broken/bin/python"), "bake.cli.bake")

        assert result is None
        create.assert_not_called()
        assert "Re-syncing" not in capfd.readouterr().err


@pytest.mark.parametrize("lock_changed", [True, False])
def test_a_failed_sync_of_an_env_uv_rejects_is_stale_only_when_the_lock_changed(
    empty_project_folder: Path, lock_changed: bool
) -> None:
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    find_python_path(bakefile_path)
    header = re.sub(
        r"requires-python = .*", 'requires-python = ">=3.99"', bakefile_path.read_text()
    )
    assert "3.99" in header
    bakefile_path.write_text(header)
    if lock_changed:
        with bakefile_path.with_name(f"{DEFAULT_FILE_NAME}.lock").open("a") as lock:
            lock.write("# changed\n")

    with pytest.raises(typer.Exit) as exc_info:
        find_python_path(bakefile_path)

    assert isinstance(exc_info.value, StaleScriptEnvError) is lock_changed


def test_find_python_path_counts_script_envs_in_the_envs_own_cache(
    empty_project_folder: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(bake_settings, "bake_script_env_warn_limit", 2)
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    # Default lookup points elsewhere, as with cache-dir set in uv.toml
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "elsewhere"))
    environments_dir = tmp_path / "real-cache" / "environments-v2"
    (environments_dir / "bakefile-0000000000000001").mkdir(parents=True)
    python = environments_dir / "bakefile-0000000000000000" / "bin" / "python"
    python.parent.mkdir(parents=True)
    with (
        patch("_bake_launcher.target_python.find_bakefile_python", return_value=python),
        patch("_bake_launcher.target_python.can_find_package", return_value=True),
    ):
        find_python_path(empty_project_folder / DEFAULT_FILE_NAME)
    assert "uv has 2 bakefile-* script environments" in strip_ansi(capfd.readouterr().err)


def test_find_python_project_venv_creation_fails(
    uv_project_folder_without_dep: Path,
    isolate_virtual_env: None,
) -> None:
    """Case: project root found, venv creation returns None -> final fallback error."""
    _ = isolate_virtual_env
    bakefile_path = uv_project_folder_without_dep / DEFAULT_FILE_NAME

    with (
        patch("_bake_launcher.target_python.find_project_python", return_value=None),
        patch("bake.manage.find_python._create_project_venv", return_value=None),
        pytest.raises(PythonNotFoundError) as exc_info,
    ):
        find_python_path(bakefile_path)

    error_message = str(exc_info.value)
    assert "Could not find Python for" in error_message
    assert str(bakefile_path) in error_message
