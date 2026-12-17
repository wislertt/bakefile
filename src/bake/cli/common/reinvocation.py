import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NamedTuple

import typer

from _bake_launcher.reinvoke import reinvoke
from _bake_launcher.target_python import CliModule
from bake.ui import console
from bake.utils.exceptions import BakebookError, PythonNotFoundError
from bake.utils.settings import bake_settings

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
        if isinstance(e, typer.Exit):
            raise SystemExit(e.exit_code) from None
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


DetectStatus = Literal["no_bakefile", "no_project_python", "unified", "switch"]


class DetectResult(NamedTuple):
    status: DetectStatus
    python: Path | None


def detect_target_python(bakefile_path: Path | None) -> DetectResult:
    logger.debug("Starting detect_target_python")

    if bakefile_path is None or not bakefile_path.exists():
        logger.debug("No bakefile found, no target detected")
        return DetectResult("no_bakefile", None)

    from bake.manage.find_python import find_python_path, is_standalone_bakefile

    try:
        target_python = find_python_path(bakefile_path)
    except Exception as e:
        if isinstance(e, typer.Exit) and is_standalone_bakefile(bakefile_path):
            raise
        logger.debug("Failed to find Python for bakefile, no target detected")
        return DetectResult("no_project_python", None)

    if Path(sys.executable) == target_python:
        logger.debug(f"No reinvoke target, already on detected Python: {target_python}")
        return DetectResult("unified", target_python)

    return DetectResult("switch", target_python)
