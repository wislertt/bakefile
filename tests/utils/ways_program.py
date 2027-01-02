# plays calls of run() in one way; started by its path or as a bakefile, never imported by a test
import contextlib
import io
import logging
import os
import pickle
import signal
import subprocess
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

# before bake looks whether they are a terminal
for number, given in ((0, "WAYS_STDIN"), (1, "WAYS_STDOUT"), (2, "WAYS_STDERR")):
    if path := os.environ.get(given):
        flags = os.O_RDONLY if number == 0 else os.O_WRONLY | os.O_CREAT | os.O_APPEND
        os.dup2(os.open(path, flags), number)

# not for a command that has only `ctx.run`: it must work without another import of `run`
if os.environ["WAYS_PLACE"] not in ("bare", "step", "parallel"):
    from bake import run, run_script

HERE = Path(os.environ["WAYS_HERE"])
RUN_FOLDER, CONTEXT = "/bake/ui/run/", "/bake/cli/common/context.py"


def _in_a_thread(call: Callable[[], Any]) -> Any:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as pool:
        return pool.submit(call).result()


def _all_it_holds(value: object, seen: set[int] | None = None) -> str:
    seen = set() if seen is None else seen
    if value is None or id(value) in seen:
        return ""
    seen.add(id(value))
    said = f"{value!s}\n{value!r}\n{vars(value) if hasattr(value, '__dict__') else ''}\n"
    if isinstance(value, BaseException):
        said += "".join(traceback.format_exception(value))
        said += _all_it_holds(value.__cause__, seen) + _all_it_holds(value.__context__, seen)
    return said


def _handlers() -> list[object]:
    return [signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)]


def _terminal() -> list[Any]:
    import termios

    if not os.isatty(0):
        return []
    settings = termios.tcgetattr(0)
    # set by the kernel itself when a program turns ICANON on again
    settings[3] &= ~getattr(termios, "PENDIN", 0)
    return settings


def _open_files() -> int:
    return len(os.listdir("/dev/fd"))


def _told(value: Any, raised: BaseException | None) -> dict[str, Any]:
    names = ("args", "cmd", "returncode", "stdout", "stderr", "stdout_bytes", "stderr_bytes")
    source = raised if raised is not None else value
    told: dict[str, Any] = {name: getattr(source, name, None) for name in names}
    told["raised"] = [] if raised is None else [kind.__name__ for kind in type(raised).__mro__]
    told["errno"] = getattr(raised, "errno", None)
    told["message"] = "" if raised is None else str(raised)
    told["shown_result"] = "" if raised is not None else repr(value)
    told["held"] = _all_it_holds(raised)
    told["said_by_check"] = ""
    return told


def _said_by_check(result: Any) -> str:
    try:
        result.check_returncode()
    except BaseException as error:  # NOSONAR whatever it raises is what the test asks about
        return _all_it_holds(error)
    return ""


def _play_one(
    call: Callable[..., Any], cmd: Any, options: dict[str, Any], *, on_main: bool
) -> tuple[dict[str, Any], Any, BaseException | None]:
    before, files, variables = _handlers(), _open_files(), dict(os.environ)
    terminal = _terminal()
    value, raised = None, None
    try:
        value = call(cmd, **options)
    except BaseException as error:  # NOSONAR every ending is what the test asks about
        raised = error
    told = _told(value, raised)
    told["handlers_are_back"] = not on_main or all(
        a is b for a, b in zip(before, _handlers(), strict=True)
    )
    # still held after the call, it makes the first use of a window hang
    told["holds_log_lock"] = logging._lock._is_owned()  # ty: ignore[missing-attribute]
    told["more_open_files"] = _open_files() - files
    told["variables_are_unchanged"] = variables == dict(os.environ)
    told["terminal_is_as_it_was"] = terminal == _terminal()
    told["replaced_stdout"] = getattr(sys.stdout, "getvalue", str)()
    return told, value, raised


def _mark(text: str) -> None:
    with contextlib.suppress(OSError):
        os.write(2, f"{text}\n".encode())


def _set_up() -> None:
    SETUPS[os.environ["WAYS_SETUP"]]()


def _with_an_alarm(call: Callable[..., Any], seconds: float) -> Callable[..., Any]:
    def play(cmd: Any, **options: Any) -> Any:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        return call(cmd, **options)

    return play


def _play(call: Callable[..., Any], *, on_main: bool = True) -> None:
    if os.environ["WAYS_SETUP"] == "broken-screen":
        _break_the_screen()
    cases = pickle.loads((HERE / "cases").read_bytes())
    told: dict[str, Any] = {"environ": dict(os.environ), "session": os.getsid(0)}
    for name, (cmd, options) in cases.items():
        _mark(f"<{name}>")
        alarmed = name.startswith("alarm after ")
        used = _with_an_alarm(call, float(name.rpartition(" ")[2])) if alarmed else call
        told[name], value, raised = _play_one(used, cmd, options, on_main=on_main)
        _mark(f"</{name}>")
        if value is not None and value.returncode:
            _mark(f"<{name}, then checked>")
            # twice: a failure is said once
            told[name]["said_by_check"] = _said_by_check(value) + _said_by_check(value)
            _mark(f"</{name}, then checked>")
        (HERE / "told.new").write_bytes(pickle.dumps(told))
        (HERE / "told.new").replace(HERE / "told")
        if raised is not None and os.environ.get("WAYS_RAISE"):
            raise raised


def _raises_from_a_handler(_signum: int, _frame: object) -> None:
    raise LookupError("from a handler")


def _presses_ctrl_c(_signum: int, _frame: object) -> None:
    os.kill(os.getpid(), signal.SIGINT)


def _exits_from_a_handler(_signum: int, _frame: object) -> None:
    raise SystemExit(7)


def _log_to_a_file() -> None:
    root = logging.getLogger()
    root.addHandler(logging.FileHandler(HERE / "log", encoding="utf-8"))
    root.setLevel(logging.DEBUG)


def _replace_stdout() -> None:
    sys.stdout = io.StringIO()


# nobody reads what is written there, so every write fails
def _break_the_screen() -> None:
    reader, writer = os.pipe()
    os.close(reader)
    for number in (1, 2):
        os.dup2(writer, number)


# a finder that finds nothing, but notes each import that `run()` makes on the main thread
class _NotesImports:
    @staticmethod
    def find_spec(name: str, _path: object = None, _target: object = None) -> None:
        import threading

        if threading.current_thread() is not threading.main_thread():
            return
        callers = [frame.f_code.co_filename for frame, _ in traceback.walk_stack(None)]
        if any(file.endswith(CONTEXT) or RUN_FOLDER in file for file in callers):
            with (HERE / "imports").open("a", encoding="utf-8") as file:
                file.write(f"{name}\n")


SETUPS: dict[str, Callable[[], object]] = {
    "": lambda: None,
    "typer": lambda: __import__("typer"),
    "log": _log_to_a_file,
    "replaced-stdout": _replace_stdout,
    # broken in `_play`: no step can open on a broken screen
    "broken-screen": lambda: signal.signal(signal.SIGPIPE, signal.SIG_IGN),
    "imports": lambda: sys.meta_path.insert(0, _NotesImports()),
    "alarm": lambda: signal.signal(signal.SIGALRM, _raises_from_a_handler),
    "ctrl-c": lambda: signal.signal(signal.SIGALRM, _presses_ctrl_c),
    "own-sigterm": lambda: signal.signal(signal.SIGTERM, _exits_from_a_handler),
    "own-sigint": lambda: signal.signal(signal.SIGINT, _exits_from_a_handler),
    "ignored-sigint": lambda: signal.signal(signal.SIGINT, signal.SIG_IGN),
}


def _as_it_is(cmd: Any, **options: Any) -> Any:
    return run(cmd, **options)


def _in_worker(cmd: Any, **options: Any) -> Any:
    return _in_a_thread(lambda: run(cmd, **options))


# one worker, so every command after the first waits in the queue
def _by_a_pool(commands: Any, **options: Any) -> Any:
    from concurrent.futures import ThreadPoolExecutor
    from functools import partial

    with ThreadPoolExecutor(1) as pool:
        return list(pool.map(partial(run, **options), commands))


# the program ends while the thread still waits for its command
def _in_a_daemon_thread(cmd: Any, **options: Any) -> Any:
    import threading
    import time

    threading.Thread(target=run, args=(cmd,), kwargs=options, daemon=True).start()
    while not (HERE / "command").exists():
        time.sleep(0.01)


def _as_a_script(cmd: str, **options: Any) -> Any:
    return run_script("Title", cmd, **options)


def _by_subprocess(cmd: Any, **options: Any) -> Any:
    return subprocess.run(cmd, shell=isinstance(cmd, str), **options)


PLACES: dict[str, Callable[..., Any]] = {
    "program": _as_it_is,
    "thread": _in_worker,
    "pool": _by_a_pool,
    "daemon": _in_a_daemon_thread,
    "script": _as_a_script,
    "subprocess": _by_subprocess,
}


def _play_here() -> None:
    _set_up()
    place = os.environ["WAYS_PLACE"]
    _play(PLACES[place], on_main=place != "thread")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)
    _play_here()
else:
    from bake import Bakebook, Step, Steps, command, stepped_command

    class Book(Bakebook):
        @command()
        def here(self) -> None:
            _play_here()

        @command()
        def bare(self) -> None:
            _set_up()
            _play(self.ctx.run)

        @command()
        def step(self) -> None:
            _set_up()
            with self.ctx.step("Build", collapse=True):
                _play(self.ctx.run)

        @stepped_command()
        def parallel(self) -> Steps[Step]:
            _set_up()
            return Steps(
                {
                    "play": Step(lambda: _play(self.ctx.run, on_main=False), parallel=True),
                    "beside": Step(lambda: self.ctx.run("true"), parallel=True),
                }
            )

    bakebook = Book()
