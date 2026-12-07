import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from _bake_launcher import lazy_imports, target_python, trace
from _bake_launcher.options import DEFAULT_FILE_NAME
from _bake_launcher.target_python import CliModule
from _bake_launcher.trace import ENV__BAKE_REINVOKED


def run_cli(
    python: Path,
    cli_module: CliModule,
    args: Sequence[str],
    *,
    env: dict[str, str],
    cwd: Path | None,
) -> int:
    sys.stdout.flush()
    sys.stderr.flush()
    # -P: keep cwd off sys.path so its packages can't shadow the bakefile's imports
    argv = [str(python), "-P", "-c", _bootstrap(), cli_module, *args]
    trace.subprocess_started(argv, "reinvoke")
    try:
        # argv is the user's own bake arguments, re-run in the script env without a shell
        return subprocess.run(argv, env=env, cwd=cwd).returncode  # NOSONAR
    except KeyboardInterrupt as e:
        raise SystemExit(130) from e


def _bootstrap() -> str:
    # its own source, not an import: the target may have an older bakefile without this module
    return Path(lazy_imports.__file__).read_text(encoding="utf-8")


def reinvoke(
    python: Path,
    cli_module: CliModule,
    *,
    args: Sequence[str],
    bakefile_path: Path | None,
    cwd: Path | None,
) -> NoReturn:
    env = os.environ.copy()
    env[ENV__BAKE_REINVOKED] = "1"
    trace.handover("reinvoke")

    returncode = run_cli(python, cli_module, args, env=env, cwd=cwd)
    if returncode == 0:
        raise SystemExit(0)

    # the pre-run check only finds the package, so a broken dependency shows up here
    if target_python.can_import(python, cli_module):
        raise SystemExit(_user_exit_code(returncode))
    if returncode != lazy_imports.EXIT_BAKEFILE_NOT_LOADED:
        # the bakefile loaded, so a task may have run partway: never run it twice
        _print_broken_env(python, cli_module, bakefile_path)
        raise SystemExit(returncode)
    from bake.manage.find_python import resync_script_env

    healed_python = resync_script_env(bakefile_path, python, cli_module) if bakefile_path else None
    if healed_python is not None:
        returncode = run_cli(healed_python, cli_module, args, env=env, cwd=cwd)
        if returncode == 0 or target_python.can_import(healed_python, cli_module):
            raise SystemExit(_user_exit_code(returncode))
    _print_broken_env(python, cli_module, bakefile_path)
    raise SystemExit(_user_exit_code(returncode))


def _user_exit_code(returncode: int) -> int:
    # the interpreter's own code for an uncaught exception, as before the bootstrap signalled it
    return 1 if returncode == lazy_imports.EXIT_BAKEFILE_NOT_LOADED else returncode


def _print_broken_env(python: Path, cli_module: CliModule, bakefile_path: Path | None) -> None:
    from bake.ui import console, style

    script_path = bakefile_path or DEFAULT_FILE_NAME
    console.error(
        f"Re-invoked CLI failed: the script environment at {python} is broken "
        f"(cannot import {cli_module}).\n"
        f"Run {style.code(f'uv sync --script {script_path}')} or delete the environment "
        f"directory and retry."
    )
