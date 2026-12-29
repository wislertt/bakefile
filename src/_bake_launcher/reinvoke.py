import os
import signal
import subprocess
import sys
import threading
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import TYPE_CHECKING, NoReturn, cast

from _bake_launcher import inline, lazy_imports, script_env_cleanup, target_python, trace
from _bake_launcher.options import DEFAULT_FILE_NAME
from _bake_launcher.target_python import CliModule
from _bake_launcher.trace import ENV__BAKE_REINVOKED

if TYPE_CHECKING:
    from importlib.abc import SourceLoader

# what Windows reports for a process that Ctrl-C ended, STATUS_CONTROL_C_EXIT
_ENDED_BY_CTRL_C = (-signal.SIGINT, 0xC000013A)

# a target without bakefile gets the hint of _print_broken_env, not runpy's traceback
_EXIT_WITHOUT_BAKE = (
    "import importlib.util, sys\n"
    "if importlib.util.find_spec('bake') is None:\n"
    f"    sys.exit({lazy_imports.EXIT_BAKEFILE_NOT_LOADED})\n"
)
# not Path.read_text: bakefile can be imported from a zipped wheel
_LOADER = cast("SourceLoader", lazy_imports.__loader__)
# read before a sync can remove it, and not imported: the target's bakefile may lack the module
BOOTSTRAP = _EXIT_WITHOUT_BAKE + _LOADER.get_data(lazy_imports.__file__).decode().replace(
    "\r\n", "\n"
)


class _ChildSignals:
    def __init__(self) -> None:
        self.interrupted = False
        self.terminated = False
        self._child: subprocess.Popen[bytes] | None = None
        self._stopped = False

    def on_sigint(self, _signum: int, _frame: FrameType | None) -> None:
        # not forwarded: at a terminal the child has it too, and a second one cuts its cleanup short
        self.interrupted = True

    def on_sigterm(self, _signum: int, _frame: FrameType | None) -> None:
        self.terminated = True
        self._stop_child()

    def wait(self, child: "subprocess.Popen[bytes]") -> int:
        self._child = child
        # it arrived before there was a child to get it
        interrupted_early = self.interrupted
        if self.terminated or interrupted_early:
            self._stop_child()
        returncode = child.wait()
        return -signal.SIGINT if interrupted_early else returncode

    def _stop_child(self) -> None:
        if self._child is not None and not self._stopped:
            self._stopped = True
            self._child.terminate()


@contextmanager
def _child_signals() -> Generator[_ChildSignals]:
    signals = _ChildSignals()
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for signum, handler in (
            (signal.SIGINT, signals.on_sigint),
            (signal.SIGTERM, signals.on_sigterm),
        ):
            # an ignored signal (nohup, a shell's background job) stays ignored in the child
            if signal.getsignal(signum) not in (signal.SIG_IGN, None):
                previous[signum] = signal.signal(signum, handler)
    try:
        yield signals
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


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
    argv = [str(python), "-P", "-c", BOOTSTRAP, cli_module, *args]
    trace.subprocess_started(argv, "reinvoke")
    with _child_signals() as signals:
        # the child keeps its environment's lock when only this process is killed
        locks = script_env_cleanup.claimed_lock_fds()
        # argv is the user's own bake arguments, re-run in the script env without a shell
        child = subprocess.Popen(argv, env=env, cwd=cwd, pass_fds=locks)  # NOSONAR
        returncode = signals.wait(child)
    if signals.terminated:
        raise SystemExit(143)
    if returncode in _ENDED_BY_CTRL_C:
        raise SystemExit(130)
    if signals.interrupted:
        raise SystemExit(_user_exit_code(returncode))
    return returncode


def reinvoke(
    python: Path,
    cli_module: CliModule,
    *,
    args: Sequence[str],
    bakefile_path: Path | None,
    cwd: Path | None,
    extra_env: Mapping[str, str] | None = None,
) -> NoReturn:
    env = {**os.environ, ENV__BAKE_REINVOKED: "1", **(extra_env or {})}
    trace.handover("reinvoke")

    returncode = run_cli(python, cli_module, args, env=env, cwd=cwd)
    if returncode == 0:
        raise SystemExit(0)

    # the pre-run check only finds the package, so a broken dependency shows up here
    if target_python.can_import(python, cli_module):
        raise SystemExit(_user_exit_code(returncode))
    if returncode != lazy_imports.EXIT_BAKEFILE_NOT_LOADED:
        # the bakefile loaded, so a task may have run partway: never run it twice
        if bakefile_path is None or bakefile_path.parent.is_dir():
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

    if bakefile_path and bakefile_path.exists() and inline.read_inline(bakefile_path) is None:
        console.error(
            f"Re-invoked CLI failed: the project environment at {python} "
            f"cannot import {cli_module}.\n"
            f"Add {style.code('bakefile')} to the project's dependencies, or run "
            f"{style.code('bakefile add-inline')} to give {bakefile_path.name} an inline header.\n"
            "If the project already depends on it, delete the environment directory and retry."
        )
        return
    script_path = bakefile_path or DEFAULT_FILE_NAME
    console.error(
        f"Re-invoked CLI failed: the script environment at {python} is broken "
        f"(cannot import {cli_module}).\n"
        f"Run {style.code(f'uv sync --script {script_path}')} or delete the environment "
        f"directory and retry."
    )
