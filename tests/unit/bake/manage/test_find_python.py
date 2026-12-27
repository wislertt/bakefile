import logging
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from _bake_launcher.target_python import ScriptEnvError, find_project_python, sync_script_env
from _bake_launcher.target_python import can_import as _can_import
from _bake_launcher.target_python import find_project_root as _find_project_root
from bake.manage.find_python import (
    find_python_path,
    is_standalone_bakefile,
    resync_script_env,
    run_uv_captured,
)
from bake.ui.logger import (
    capsys_to_logs,
    has_messages_in_logs,
    setup_logging,
    strip_ansi,
)
from bake.utils import BakebookError
from bake.utils.constants import DEFAULT_FILE_NAME
from bake.utils.exceptions import PythonNotFoundError
from bake.utils.settings import bake_settings
from tests.utils.uv import INLINE_BAKEFILE, failed, synced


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
            result = find_project_python(tmp_path, run_uv_captured)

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
            result = find_project_python(tmp_path, run_uv_captured)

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
            result = find_project_python(tmp_path, run_uv_captured)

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
            result = find_project_python(tmp_path, run_uv_captured)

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
            assert find_project_python(tmp_path, run_uv_captured) == Path("/proj/.venv/bin/python")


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


class TestCanImport:
    def test_returns_true_when_module_importable(self) -> None:
        assert _can_import(Path(sys.executable), "bake") is True

    def test_returns_false_when_module_missing(self) -> None:
        assert _can_import(Path(sys.executable), "bake_module_that_does_not_exist") is False


class TestSyncScriptEnv:
    def test_returns_the_python_uv_names(self, tmp_path: Path) -> None:
        python = tmp_path / "env" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.touch()
        with patch("bake.manage.find_python.run_uv", return_value=synced(python)):
            assert sync_script_env(tmp_path / DEFAULT_FILE_NAME, run_uv_captured) == python

    def test_a_failed_lock_is_named_without_advice_about_a_lock_file(self, tmp_path: Path) -> None:
        with (
            patch("bake.manage.find_python.run_uv", return_value=failed("no network")),
            pytest.raises(ScriptEnvError, match="`uv lock --script") as exc_info,
        ):
            sync_script_env(tmp_path / DEFAULT_FILE_NAME, run_uv_captured)

        assert exc_info.value.exit_code == 2
        assert "no network" in str(exc_info.value)
        assert "delete" not in str(exc_info.value)

    def test_a_failed_sync_says_how_to_repair_the_lock(self, tmp_path: Path) -> None:
        (tmp_path / f"{DEFAULT_FILE_NAME}.lock").write_text("not a lock")
        with (
            patch("bake.manage.find_python.run_uv", return_value=failed("cannot parse")),
            pytest.raises(ScriptEnvError, match="`uv sync --script") as exc_info,
        ):
            sync_script_env(tmp_path / DEFAULT_FILE_NAME, run_uv_captured)

        assert "bakefile.py.lock is out of date, run `bakefile lock`" in str(exc_info.value)

    def test_an_environment_deleted_after_the_sync_names_both_causes(self, tmp_path: Path) -> None:
        with (
            patch("bake.manage.find_python.run_uv", return_value=synced(tmp_path / "gone")),
            pytest.raises(ScriptEnvError, match="Unset UV_NO_CACHE") as exc_info,
        ):
            sync_script_env(tmp_path / DEFAULT_FILE_NAME, run_uv_captured)

        assert "give it its own UV_CACHE_DIR" in str(exc_info.value)

    @pytest.mark.parametrize("stdout", ["", "not json", "[]", '{"sync": {}}', '{"sync": null}'])
    def test_unreadable_output_stops_with_a_plain_error(
        self, tmp_path: Path, stdout: str, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(INLINE_BAKEFILE)
        done = subprocess.CompletedProcess(["uv", "sync"], 0, stdout=stdout, stderr="")
        with (
            patch("bake.manage.find_python.run_uv", return_value=done),
            pytest.raises(SystemExit) as exc_info,
        ):
            find_python_path(bakefile_path)

        assert exc_info.value.code == 1
        assert "cannot read the JSON output of `uv sync`" in capfd.readouterr().err


class TestResyncScriptEnv:
    def test_reinstalls_the_env_and_warns(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(INLINE_BAKEFILE)
        (tmp_path / f"{DEFAULT_FILE_NAME}.lock").write_text("")
        healed = tmp_path / "healed" / "bin" / "python"
        healed.parent.mkdir(parents=True)
        healed.touch()

        with patch("bake.manage.find_python.run_uv", return_value=synced(healed)) as uv:
            result = resync_script_env(bakefile_path, Path("/broken/bin/python"), "bake.cli.bake")

        assert result == healed
        assert uv.call_args.args[0][:4] == ["sync", "--script", DEFAULT_FILE_NAME, "--frozen"]
        assert uv.call_args.args[0][-1] == "--reinstall"
        err = strip_ansi(capfd.readouterr().err)
        assert (
            f"Script environment at {Path('/broken/bin/python')} is broken "
            "(cannot import bake.cli.bake). Re-syncing." in err
        )

    def test_a_failed_sync_returns_none_and_prints_the_error(
        self, tmp_path: Path, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        bakefile_path.write_text(INLINE_BAKEFILE)

        with patch("bake.manage.find_python.run_uv", return_value=failed("no network")):
            result = resync_script_env(bakefile_path, Path("/broken/bin/python"), "bake.cli.bake")

        assert result is None
        assert capfd.readouterr().err.count("no network") == 1

    @pytest.mark.parametrize("content", [None, "print('no inline metadata')\n"])
    def test_skips_a_missing_or_project_level_bakefile(
        self, tmp_path: Path, content: str | None, capfd: pytest.CaptureFixture[str]
    ) -> None:
        bakefile_path = tmp_path / DEFAULT_FILE_NAME
        if content is not None:
            bakefile_path.write_text(content)

        with patch("bake.manage.find_python.run_uv") as uv:
            result = resync_script_env(bakefile_path, Path("/broken/bin/python"), "bake.cli.bake")

        assert result is None
        uv.assert_not_called()
        assert "Re-syncing" not in capfd.readouterr().err


def test_find_python_path_counts_script_envs_in_the_envs_own_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(bake_settings, "bake_script_env_warn_limit", 2)
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    # Default lookup points elsewhere, as with cache-dir set in uv.toml
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "elsewhere"))
    bakefile_path = tmp_path / DEFAULT_FILE_NAME
    bakefile_path.write_text(INLINE_BAKEFILE)
    environments_dir = tmp_path / "real-cache" / "environments-v2"
    (environments_dir / "bakefile-0000000000000001").mkdir(parents=True)
    python = environments_dir / "bakefile-0000000000000000" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch()
    with patch("bake.manage.find_python.run_uv", return_value=synced(python)):
        find_python_path(bakefile_path)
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
