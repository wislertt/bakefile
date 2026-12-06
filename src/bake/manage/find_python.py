import logging
import subprocess
from pathlib import Path

from _bake_launcher import inline, trace
from _bake_launcher.target_python import (
    TargetPythonLookup,
    find_bakefile_lock,
    find_bakefile_python,
    find_project_lock,
    find_project_python,
    find_target_python,
)
from bake.manage.script_envs import warn_if_many_script_envs
from bake.ui import console, run_uv
from bake.utils import BakebookError
from bake.utils.exceptions import PythonNotFoundError

logger = logging.getLogger(__name__)


def _run_uv(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    trace.subprocess_started(["uv", *cmd], "uv")
    return run_uv(cmd, **kwargs)


def _uv_python_find(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return run_uv(cmd, check=False, cwd=cwd, echo=False)


def _invalid_inline_metadata(error: inline.InvalidInlineMetadataError) -> BakebookError:
    logger.error(str(error))
    return BakebookError(f"{error}. Run 'bakefile add-inline' to fix.")


def is_standalone_bakefile(bakefile_path: Path) -> bool:
    try:
        return inline.is_standalone_bakefile(bakefile_path)
    except inline.InvalidInlineMetadataError as e:
        raise _invalid_inline_metadata(e) from None


def _find_bakefile_python(bakefile_path: Path) -> Path | None:
    return find_bakefile_python(bakefile_path, _uv_python_find)


def _find_project_python(project_root: Path) -> Path | None:
    return find_project_python(project_root, _uv_python_find)


def _create_bakefile_venv(bakefile_path: Path, *, reinstall: bool = False) -> Path | None:
    lock_path = find_bakefile_lock(bakefile_path)
    reinstall_flag = ["--reinstall"] if reinstall else []

    if lock_path:
        logger.debug("Syncing bakefile with frozen lock")
        _run_uv(
            ["sync", "--script", str(bakefile_path.name), "--frozen", *reinstall_flag],
            check=True,
            cwd=bakefile_path.parent,
            echo=False,
        )
    else:
        logger.debug("Creating bakefile lock and syncing")
        _run_uv(
            ["sync", "--script", str(bakefile_path.name), *reinstall_flag],
            check=True,
            cwd=bakefile_path.parent,
            echo=False,
        )
        _run_uv(
            ["lock", "--script", str(bakefile_path.name)],
            check=True,
            cwd=bakefile_path.parent,
            echo=False,
        )

    return _find_bakefile_python(bakefile_path)


def resync_script_env(bakefile_path: Path, broken_python: Path, cli_module: str) -> Path | None:
    if not bakefile_path.exists() or not is_standalone_bakefile(bakefile_path):
        return None
    console.warning(
        f"Script environment at {broken_python} is broken (cannot import {cli_module}). Re-syncing."
    )
    try:
        # a package deleted from disk can leave its dist-info behind, which a plain sync trusts
        return _create_bakefile_venv(bakefile_path, reinstall=True)
    except subprocess.CalledProcessError:
        return None


def _create_project_venv(project_root: Path) -> Path | None:
    lock_path = find_project_lock(project_root)

    if lock_path:
        logger.debug("Syncing project with frozen lock")
        _run_uv(["sync", "--frozen"], check=True, cwd=project_root, echo=False)
    else:
        logger.debug("Creating project lock and syncing")
        _run_uv(["lock"], check=True, cwd=project_root, echo=False)
        _run_uv(["sync"], check=True, cwd=project_root, echo=False)

    return _find_project_python(project_root)


def _create_standalone_python(
    bakefile_path: Path, lookup: TargetPythonLookup, package: str
) -> Path | None:
    if lookup.broken_python:
        # console (not logger): heal must be visible at default verbosity 0
        console.warning(
            f"Script environment at {lookup.broken_python} is broken "
            f"(cannot find {package}). Re-syncing."
        )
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
    cli_module: str = "bake.cli.bake",
    lookup: TargetPythonLookup | None = None,
) -> Path:
    if bakefile_path is None or not bakefile_path.exists():
        raise PythonNotFoundError(f"Bakefile not found at {bakefile_path}")

    if lookup is None:
        try:
            lookup = find_target_python(bakefile_path, cli_module, _uv_python_find)
        except inline.InvalidInlineMetadataError as e:
            raise _invalid_inline_metadata(e) from None

    python_path = lookup.python
    if lookup.standalone:
        python_path = python_path or _create_standalone_python(
            bakefile_path, lookup, cli_module.partition(".")[0]
        )
        if python_path:
            # environments-v*/<env>/bin/python: the real cache, even with cache-dir set in uv.toml
            warn_if_many_script_envs(bakefile_path.name, cache_dir=python_path.parents[3])
    elif python_path is None:
        python_path = _create_project_python(bakefile_path, lookup)

    if python_path is None:
        raise PythonNotFoundError(
            f"Could not find Python for {bakefile_path}. "
            f"Run 'bakefile add-inline' to add PEP 723 metadata for bakefile-level Python."
        )
    return python_path
