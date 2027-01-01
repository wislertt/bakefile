import logging
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NamedTuple, NoReturn

from _bake_launcher.reinvoke import reinvoke
from _bake_launcher.target_python import CliModule, find_project_python, find_project_root
from bake.ui import console
from bake.utils.exceptions import BakebookError, PythonNotFoundError
from bake.utils.settings import ENV__BAKE_PROJECT_SYNCED, bake_settings

if TYPE_CHECKING:
    from _bake_launcher.target_python import TargetPythonLookup

logger = logging.getLogger(__name__)


def _reinvoke_with_detected_python(
    bakefile_path: Path | None,
    *,
    cli_module: CliModule,
    cwd: Path | None = None,
    lookup: "TargetPythonLookup | None" = None,
) -> None:
    """Re-invoke CLI with detected Python if needed.

    Checks if the current Python is the correct one for the bakefile.
    If not, re-invokes the CLI with the detected Python.

    Args:
        bakefile_path: Path to the bakefile, or None if not found
        cli_module: The CLI module to reinvoke ("bake.cli.bake" or "bake.cli.bakefile")

    Returns:
        None. Either calls subprocess and exits, or returns normally.
    """
    logger.debug("Starting _reinvoke_with_detected_python")

    # 1. Check marker to prevent infinite loops
    if bake_settings.bake_reinvoked:
        logger.debug(
            "Re-invocation marker set, skipping Python check",
            extra={"sys.executable": sys.executable},
        )
        return

    from bake.manage.find_python import find_python_path, is_standalone_bakefile

    try:
        target_python = find_python_path(bakefile_path, lookup=lookup)
    except BakebookError as e:
        console.error(str(e), markup=False)
        raise SystemExit(1) from None
    except Exception as e:
        if (
            bakefile_path is None
            or isinstance(e, PythonNotFoundError)
            or not is_standalone_bakefile(bakefile_path)
        ):
            logger.debug("Failed to find Python for bakefile, continuing with current Python")
            return
        raise

    # 3. Compare with current Python (don't resolve symlinks - we want the venv Python)
    current_python = Path(sys.executable)
    if current_python == target_python:
        logger.debug(f"Already using correct Python: {current_python}")
        return

    logger.debug(
        f"Re-invoking with detected Python: {target_python} (current: {current_python}). "
        "Run `bakefile which` for details.",
        extra={"target_python": str(target_python), "cli_module": cli_module},
    )
    reinvoke(target_python, cli_module, args=sys.argv[1:], bakefile_path=bakefile_path, cwd=cwd)


def _python_after_sync(bakefile_path: Path) -> Path:
    from bake.manage.find_python import run_uv_captured

    # the sync may have made the project's own .venv, where this process runs on a parent's
    project_root = find_project_root(bakefile_path)
    python = find_project_python(project_root, run_uv_captured) if project_root else None
    return python or Path(sys.executable)


def _restart(bakefile_path: Path, reinvoke_with: Callable[[Path], NoReturn]) -> NoReturn:
    reinvoke_with(_python_after_sync(bakefile_path))


def restart_after_sync(
    bakefile_path: Path, *, cli_module: CliModule, cwd: Path
) -> Callable[[], NoReturn]:
    reinvoke_with = partial(
        reinvoke,
        cli_module=cli_module,
        args=sys.argv[1:],
        bakefile_path=bakefile_path,
        cwd=cwd,
        extra_env={ENV__BAKE_PROJECT_SYNCED: str(bakefile_path.parent.resolve())},
    )
    return partial(_restart, bakefile_path, reinvoke_with)


DetectStatus = Literal["no_bakefile", "no_project_python", "unified", "switch"]


class DetectResult(NamedTuple):
    status: DetectStatus
    python: Path | None


def detect_target_python(bakefile_path: Path | None) -> DetectResult:
    logger.debug("Starting detect_target_python")

    if bakefile_path is None or not bakefile_path.exists():
        logger.debug("No bakefile found, no target detected")
        return DetectResult("no_bakefile", None)

    try:
        from bake.manage.find_python import find_python_path

        target_python = find_python_path(bakefile_path)
    except Exception:
        logger.debug("Failed to find Python for bakefile, no target detected")
        return DetectResult("no_project_python", None)

    if Path(sys.executable) == target_python:
        logger.debug(f"No reinvoke target, already on detected Python: {target_python}")
        return DetectResult("unified", target_python)

    return DetectResult("switch", target_python)
