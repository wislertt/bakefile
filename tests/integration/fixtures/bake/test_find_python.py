import logging
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from bake.manage.find_python import (
    find_python_path,
    resync_script_env,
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
from bake.utils.settings import bake_settings
from tests.utils.cli import RunCli
from tests.utils.misc import xfail_on_local_failure
from tests.utils.uv import INLINE_BAKEFILE, synced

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
        assert count_message_in_logs(logs, message=r"\[run\].*uv") == 2
        assert has_messages_in_logs(
            logs,
            [
                "Bakefile has inline metadata -> bakefile-level Python",
                "No bakefile lock found",
                "Synced the script environment of",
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
            "Synced the script environment of",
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
        assert count_message_in_logs(logs, message=r"\[run\].*uv") == 1
        assert has_messages_in_logs(
            logs,
            [
                "Bakefile has inline metadata -> bakefile-level Python",
                "Found bakefile lock",
                "Synced the script environment of",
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


def test_resync_script_env_reinstalls_the_env_and_warns(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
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
    python.touch()
    with patch("bake.manage.find_python.run_uv", return_value=synced(python)):
        find_python_path(empty_project_folder / DEFAULT_FILE_NAME)
    assert "uv has 2 bakefile-* script environments" in strip_ansi(capfd.readouterr().err)
