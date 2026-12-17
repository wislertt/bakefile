import logging
import subprocess
from pathlib import Path

from _bake_launcher import inline
from _bake_launcher.script_envs import script_env_cache_dir
from _bake_launcher.target_python import (
    CliModule,
    TargetPythonLookup,
    UvEnv,
    find_bakefile_lock,
    find_bakefile_python,
    find_project_lock,
    find_project_python,
    find_target_python,
    forget_synced_lock,
    record_synced_lock,
    traced_uv,
)
from bake.manage.script_envs import warn_if_many_script_envs
from bake.ui import console, run_uv
from bake.utils import BakebookError
from bake.utils.exceptions import PythonNotFoundError

logger = logging.getLogger(__name__)


def uv_python_find(
    cmd: list[str], cwd: Path, *, env: UvEnv | None = None
) -> subprocess.CompletedProcess[str]:
    return run_uv(cmd, check=False, cwd=cwd, echo=False, env=env)


def _uv_sync(
    cmd: list[str], cwd: Path, *, env: UvEnv | None = None
) -> subprocess.CompletedProcess[str]:
    return run_uv(cmd, check=True, cwd=cwd, echo=False, env=env)


def _invalid_inline_metadata(error: inline.InvalidInlineMetadataError) -> BakebookError:
    logger.error(str(error))
    return BakebookError(f"{error}. Run 'bakefile add-inline' to fix.")


def is_standalone_bakefile(bakefile_path: Path) -> bool:
    try:
        return inline.is_standalone_bakefile(bakefile_path)
    except inline.InvalidInlineMetadataError as e:
        raise _invalid_inline_metadata(e) from None


def _create_bakefile_venv(bakefile_path: Path, *, reinstall: bool = False) -> Path | None:
    lock_path = find_bakefile_lock(bakefile_path)
    reinstall_flag = ["--reinstall"] if reinstall else []

    script = str(bakefile_path.name)
    if lock_path:
        logger.debug("Syncing bakefile with frozen lock")
        traced_uv(
            _uv_sync,
            ["sync", "--script", script, "--frozen", *reinstall_flag],
            bakefile_path.parent,
        )
    else:
        logger.debug("Creating bakefile lock and syncing")
        traced_uv(_uv_sync, ["sync", "--script", script, *reinstall_flag], bakefile_path.parent)
        traced_uv(_uv_sync, ["lock", "--script", script], bakefile_path.parent)

    python_path = find_bakefile_python(bakefile_path, uv_python_find)
    if python_path:
        record_synced_lock(python_path, bakefile_path)
    return python_path


def resync_script_env(
    bakefile_path: Path, broken_python: Path, cli_module: CliModule
) -> Path | None:
    if not bakefile_path.exists() or not is_standalone_bakefile(bakefile_path):
        return None
    console.warning(
        f"Script environment at {broken_python} is broken (cannot import {cli_module}). Re-syncing."
    )
    forget_synced_lock(broken_python)
    try:
        # a package deleted from disk can leave its dist-info behind, which a plain sync trusts
        return _create_bakefile_venv(bakefile_path, reinstall=True)
    except subprocess.CalledProcessError:
        return None


def _create_project_venv(project_root: Path) -> Path | None:
    lock_path = find_project_lock(project_root)

    if lock_path:
        logger.debug("Syncing project with frozen lock")
        traced_uv(_uv_sync, ["sync", "--frozen"], project_root)
    else:
        logger.debug("Creating project lock and syncing")
        traced_uv(_uv_sync, ["lock"], project_root)
        traced_uv(_uv_sync, ["sync"], project_root)

    return find_project_python(project_root, uv_python_find)


def _create_standalone_python(
    bakefile_path: Path, lookup: TargetPythonLookup, package: str
) -> Path | None:
    if lookup.broken_python:
        # console (not logger): heal must be visible at default verbosity 0
        console.warning(
            f"Script environment at {lookup.broken_python} is broken "
            f"(cannot find {package}). Re-syncing."
        )
    if old_python := lookup.broken_python or lookup.stale_python:
        # a sync that fails half way must not leave the environment marked as synced
        forget_synced_lock(old_python)
    return _create_bakefile_venv(bakefile_path)


def _create_project_python(bakefile_path: Path, lookup: TargetPythonLookup) -> Path | None:
    if lookup.project_root is None:
        raise PythonNotFoundError(
            f"No pyproject.toml found in {bakefile_path.parent} or any parent directory. "
            f"Create a pyproject.toml or run 'bakefile add-inline' for bakefile-level Python."
        )
    return _create_project_venv(lookup.project_root)


def find_python_path(
    bakefile_path: Path | None,
    *,
    cli_module: CliModule = "bake.cli.bake",
    lookup: TargetPythonLookup | None = None,
) -> Path:
    if bakefile_path is None or not bakefile_path.exists():
        raise PythonNotFoundError(f"Bakefile not found at {bakefile_path}")

    if lookup is None:
        try:
            lookup = find_target_python(bakefile_path, cli_module, uv_python_find)
        except inline.InvalidInlineMetadataError as e:
            raise _invalid_inline_metadata(e) from None

    python_path = lookup.python
    if lookup.standalone:
        python_path = python_path or _create_standalone_python(
            bakefile_path, lookup, cli_module.partition(".")[0]
        )
        if python_path:
            warn_if_many_script_envs(
                bakefile_path.name, cache_dir=script_env_cache_dir(python_path)
            )
    elif python_path is None:
        python_path = _create_project_python(bakefile_path, lookup)

    if python_path is None:
        raise PythonNotFoundError(
            f"Could not find Python for {bakefile_path}. "
            f"Run 'bakefile add-inline' to add PEP 723 metadata for bakefile-level Python."
        )
    return python_path
