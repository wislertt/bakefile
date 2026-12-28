# the user's program, started by its path: makes the call of DIR/plan.json, writes DIR/report.json
import contextlib
import faulthandler
import json
import shlex
import signal
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import FrameType, SimpleNamespace
from typing import Any

from bake.ui.run import CliTask, ParallelCliTaskRunner, run, run_script
from bake.ui.run.step import step
from bake.utils._sigterm import sigterm_interrupts

HERE, FOLDER = Path(__file__).parent, Path(sys.argv[1])
PLAN = SimpleNamespace(**json.loads((FOLDER / "plan.json").read_bytes()))
PAYLOAD = (FOLDER / "payload").read_bytes()
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)

rung: list[bool] = []
seen: list[str] = []
box = SimpleNamespace(out=None, at=None, handlers=None, batch=None, working=False, thread=None)


class HandlerError(Exception): ...


def _raise(_number: int, _frame: FrameType | None) -> None:
    rung.append(True)
    raise HandlerError


def _argv(name: str) -> list[str]:
    ours = [str(FOLDER), name, PLAN.kind, str(PLAN.seconds)]
    argv = [sys.executable, "-S", "-E", str(HERE / "command.py"), *ours]
    for how in {"": [], "two": ["plain", "plain"]}.get(PLAN.nest, [PLAN.nest]):
        argv = [PLAN.bake, "-C", str(FOLDER / "nested"), "job", how, json.dumps(argv)]
    return argv


def _cmd(name: str) -> str | list[str]:
    if not PLAN.in_a_shell:
        return _argv(name)
    # a stop of an interactive command reaches the started process alone: not to be the shell
    return ("exec " if PLAN.way == "interactive" else "") + shlex.join(_argv(name))


def _in_a_thread(**options: Any) -> None:
    def work() -> None:
        box.working = True
        try:
            out = "ok", run(_cmd("a"), **options)
        except BaseException as error:
            out = "error", error
        box.thread = (*out, time.monotonic())

    thread = threading.Thread(target=work, daemon=PLAN.daemon)
    thread.start()
    thread.join()


def _in_a_step(**options: Any) -> Any:
    with step("Step", collapse=PLAN.fold):
        return run(_cmd("a"), **options)


def _in_a_batch(**_options: Any) -> Any:
    box.batch = ParallelCliTaskRunner([CliTask(name, _cmd(name)) for name in PLAN.names])
    return box.batch.run()


def _as_a_script(**options: Any) -> Any:
    first = "#!/bin/sh\n" if PLAN.in_a_shell else ""
    return run_script("Script", f"{first}set -e\n{shlex.join(_argv('a'))}\n", **options)


def _call() -> Any:
    options: dict[str, Any] = {}
    if PLAN.timeout is not None:
        options["timeout"] = PLAN.timeout
    if PLAN.capture:
        options["capture_output"] = True
    places: dict[str, Callable[..., Any]] = {
        "thread": _in_a_thread,
        "step": _in_a_step,
        "batch": _in_a_batch,
        "script": _as_a_script,
    }
    if PLAN.way in places:
        return places[PLAN.way](**options)
    if PLAN.way == "shown" or (PLAN.way == "collapsed" and PLAN.capture):
        options["stream"] = True
    if PLAN.way in ("collapsed", "interactive"):
        options[{"collapsed": "collapse"}.get(PLAN.way, PLAN.way)] = True
    return run(_cmd("a"), **options)


def _handlers() -> list[object]:
    return [signal.getsignal(number) for number in SIGNALS]


def _until(is_true: Callable[[], object], seconds: float) -> None:
    end = time.monotonic() + seconds
    while not is_true() and time.monotonic() < end:
        time.sleep(0.01)


def _outcome() -> tuple[str, Any, float]:
    if PLAN.way == "thread":
        # an early Ctrl-C comes before the thread
        _until(lambda: box.working, 0.5)
    if not box.working:
        return (*box.out, box.at)
    # Python 3.11 takes a thread whose join() was interrupted for ended, so join() is no wait
    _until(lambda: box.thread, 20)
    return box.thread or ("hung", None, time.monotonic())


def _of_error(error: BaseException) -> dict[str, Any]:
    kept = getattr(error, "stdout_bytes", None) or getattr(error, "stdout", None) or b""
    kept = kept.encode(errors="replace") if isinstance(kept, str) else kept
    code = getattr(error, "exit_code", getattr(error, "code", None))
    bases = [kind.__name__ for kind in type(error).__mro__]
    return {"bases": bases, "code": code, "text": str(error)[:300], "kept": PAYLOAD in kept}


def _of_result(result: Any) -> dict[str, Any]:
    if not PLAN.capture or result is None:
        return {}
    return {"kept": result.stdout_bytes == PAYLOAD, "kept_error": b"E:a" in result.stderr_bytes}


def _of_batch() -> list[bool]:
    done = getattr(box.batch, "completed", None) or []
    lines = PAYLOAD.decode().split("\n")[:-1]
    # a nested bake shows the lines among its own
    texts = [one.result.stdout.replace(f"E:{one.task.name}\n", "") for one in done]
    return [set(lines) <= set(text.split("\n")) for text in texts]


def _finish() -> None:
    out, value, at = _outcome()
    report: dict[str, Any] = {"out": out, "at": at, "bases": [], "code": None, "text": ""}
    if out == "error":
        report |= _of_error(value)
    elif out == "ok" and PLAN.way != "batch":
        report |= _of_result(value)
    if PLAN.cause in ("ctrl-c", "two-ctrl-c", "exception"):
        # it may land only after the call was back
        _until(lambda: seen, 8)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if not PLAN.unread:
        again = run("echo again", capture_output=True, echo=False)
        report["next_run_works"] = again.stdout == "again\n"
    report |= {"began": began, "batch": _of_batch(), "seen": seen, "rung": len(rung)}
    report["changed_handlers"] = [
        SIGNALS[at].name for at, after in enumerate(box.handlers) if after != before[at]
    ]
    (FOLDER / "report.new").write_text(json.dumps(report), encoding="utf-8")
    (FOLDER / "report.new").rename(FOLDER / "report.json")


def _note() -> None:
    box.at = box.at or time.monotonic()
    box.out = box.out or ("cut", None)
    box.handlers = box.handlers or _handlers()


# whatever still lands is noted, and the work done again
def _despite_interrupts(work: Callable[[], None]) -> None:
    while True:
        try:
            return work()
        except (KeyboardInterrupt, HandlerError) as error:
            seen.append(type(error).__name__)


def _main() -> None:
    global began
    try:
        began = time.monotonic()
        (FOLDER / "ready").touch()
        try:
            box.out = "ok", _call()
        except BaseException as error:
            box.out = "error", error
            seen.append(type(error).__name__)
    except (KeyboardInterrupt, HandlerError) as error:
        seen.append(type(error).__name__)
    _despite_interrupts(_note)
    _despite_interrupts(_finish)


faulthandler.register(signal.SIGUSR1, file=(FOLDER / "stacks").open("w"), all_threads=True)
signal.signal(signal.SIGALRM, _raise)
before = _handlers()
began = 0.0
with sigterm_interrupts() if PLAN.in_bake else contextlib.nullcontext():
    before = _handlers()
    _main()
