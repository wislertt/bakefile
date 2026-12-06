import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Literal, NamedTuple

from _bake_launcher import trace
from bake.ui import console, style
from bake.utils.constants import DEFAULT_FILE_NAME
from bake.utils.settings import ENV__BAKE_REINVOKED, bake_settings

logger = logging.getLogger(__name__)

CliModule = Literal["bake.cli.bake", "bake.cli.bakefile"]


def _reinvoke_with_detected_python(
    bakefile_path: Path | None, *, cli_module: CliModule, cwd: Path | None = None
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

    # 2. Try to find correct Python
    try:
        from bake.manage.find_python import find_python_path

        python_path = find_python_path(bakefile_path, cli_module=cli_module)
    except Exception:
        logger.debug("Failed to find Python for bakefile, continuing with current Python")
        return  # Continue with current Python

    # 3. Compare with current Python (don't resolve symlinks - we want the venv Python)
    current_python = Path(sys.executable)
    target_python = python_path

    if current_python == target_python:
        logger.debug(f"Already using correct Python: {current_python}")
        return  # Already correct

    # 4. Re-invoke with detected Python
    logger.debug(
        f"Re-invoking with detected Python: {target_python} (current: {current_python}). "
        "Run `bakefile which` for details.",
        extra={"target_python": str(target_python), "cli_module": cli_module},
    )
    env = os.environ.copy()
    env[ENV__BAKE_REINVOKED] = "1"
    trace.handover("reinvoke")

    returncode = _run_cli(target_python, cli_module, env=env, cwd=cwd)
    if returncode == 0:
        raise SystemExit(0)

    # the pre-run check only finds the package, so a broken dependency shows up here
    from _bake_launcher.target_python import can_import
    from bake.manage.find_python import resync_script_env

    if can_import(target_python, cli_module):
        raise SystemExit(returncode)
    # the CLI could not import, so the bakefile never loaded and no task ran: safe to run again
    healed_python = (
        resync_script_env(bakefile_path, target_python, cli_module) if bakefile_path else None
    )
    if healed_python is not None:
        returncode = _run_cli(healed_python, cli_module, env=env, cwd=cwd)
        if returncode == 0 or can_import(healed_python, cli_module):
            raise SystemExit(returncode)
    script_path = bakefile_path or DEFAULT_FILE_NAME
    console.error(
        f"Re-invoked CLI failed: the script environment at {target_python} is broken "
        f"(cannot import {cli_module}).\n"
        f"Run {style.code(f'uv sync --script {script_path}')} or delete the environment "
        f"directory and retry."
    )
    raise SystemExit(returncode)


def _run_cli(python: Path, cli_module: str, *, env: dict[str, str], cwd: Path | None) -> int:
    sys.stdout.flush()
    sys.stderr.flush()
    # -P: keep cwd off sys.path so its packages can't shadow the bakefile's imports
    argv = [str(python), "-P", "-m", cli_module, *sys.argv[1:]]
    trace.subprocess_started(argv, "reinvoke")
    try:
        # argv is the user's own bake arguments, re-run in the script env without a shell
        return subprocess.run(  # NOSONAR
            argv,
            env=env,
            cwd=cwd,
        ).returncode
    except KeyboardInterrupt as e:
        # User pressed Ctrl+C - exit cleanly with standard SIGINT exit code (128 + 2)
        raise SystemExit(130) from e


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
