import logging
import subprocess
from pathlib import Path

from rich.text import Text

from _bake_launcher import inline
from _bake_launcher.script_envs import script_env_cache_dir
from _bake_launcher.target_python import (
    CliModule,
    ScriptEnvError,
    TargetPythonLookup,
    UvEnv,
    find_project_lock,
    find_project_python,
    resolve_target_python,
    sync_script_env,
    traced_uv,
)
from bake.manage.script_envs import (
    claim_script_env,
    remove_orphaned_script_envs,
    warn_if_many_script_envs,
)
from bake.ui import console, run_uv
from bake.utils import BakebookError
from bake.utils.exceptions import PythonNotFoundError

logger = logging.getLogger(__name__)


def run_uv_captured(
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


def _print_script_env_error(error: ScriptEnvError) -> None:
    text = Text.from_ansi(str(error)).plain
    console.error(text, markup=False, highlight=False, soft_wrap=True)


def resync_script_env(
    bakefile_path: Path, broken_python: Path, cli_module: CliModule
) -> Path | None:
    if not bakefile_path.exists() or not is_standalone_bakefile(bakefile_path):
        return None
    console.warning(
        f"Script environment at {broken_python} is broken (cannot import {cli_module}). Re-syncing."
    )
    try:
        # a package deleted from disk can leave its dist-info behind, which a plain sync trusts
        return sync_script_env(bakefile_path, run_uv_captured, "--reinstall")
    except ScriptEnvError as e:
        _print_script_env_error(e)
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

    return find_project_python(project_root, run_uv_captured)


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
    lookup: TargetPythonLookup | None = None,
) -> Path:
    if bakefile_path is None or not bakefile_path.exists():
        raise PythonNotFoundError(f"Bakefile not found at {bakefile_path}")

    if lookup is None:
        try:
            lookup = resolve_target_python(bakefile_path, run_uv_captured)
        except inline.InvalidInlineMetadataError as e:
            raise _invalid_inline_metadata(e) from None

    if lookup.error is not None:
        _print_script_env_error(lookup.error)
        raise SystemExit(lookup.error.exit_code)

    python_path = lookup.python
    if python_path and lookup.standalone:
        claim_script_env(python_path, bakefile_path)
        cache_dir = script_env_cache_dir(python_path)
        remove_orphaned_script_envs(cache_dir)
        warn_if_many_script_envs(bakefile_path.name, cache_dir=cache_dir)
    elif python_path is None:
        python_path = _create_project_python(bakefile_path, lookup)

    if python_path is None:
        raise PythonNotFoundError(
            f"Could not find Python for {bakefile_path}. "
            f"Run 'bakefile add-inline' to add PEP 723 metadata for bakefile-level Python."
        )
    return python_path
