import _thread
import io
import os
import queue
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import typer
from rich.text import Text

from bake import Context
from bake.cli.common.context import context
from bake.steps import machine_lock as machine_lock_module
from bake.steps.machine_lock import machine_lock
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib import BaseSpace, LintStep, LintSteps
from tests.utils.interrupt import wait_until
from tests.utils.stepped import is_machine_lock_held, lint_steps


def _lock_space(held: dict[str, bool]) -> BaseSpace:
    def record(name: str) -> Callable[[], None]:
        def run() -> None:
            held[name] = is_machine_lock_held("brew")

        return run

    class LockSpace(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(
                {
                    "brew": LintStep(record("brew"), tier="fast", at="check", machine_lock="brew"),
                    "plain": LintStep(record("plain"), tier="fast", at="check"),
                    "rustup": LintStep(
                        record("rustup"), tier="fast", at="check", machine_lock="rustup"
                    ),
                }
            )

    return LockSpace()


@contextmanager
def _held_by_another_thread() -> Generator[threading.Event]:
    # stands in for a second bake process: any other holder of the OS lock blocks the same way
    release, taken = threading.Event(), threading.Event()

    def hold() -> None:
        with machine_lock("brew"):
            taken.set()
            release.wait(timeout=30)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert taken.wait(timeout=10)
        yield release
    finally:
        release.set()
        thread.join(timeout=10)


@pytest.fixture
def _holder_details(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the holder details are the process's own, so they are set as that process would have them
    monkeypatch.setattr(sys, "argv", ["bake", "update"])
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def held_elsewhere(_holder_details: None) -> Generator[threading.Event]:
    _ = _holder_details
    with _held_by_another_thread() as release:
        yield release


def test_a_step_holds_its_machine_lock_only_while_it_runs(real_ctx: Context) -> None:
    held: dict[str, bool] = {}

    with real_ctx:
        _lock_space(held).lint()

    assert held == {"brew": True, "plain": False, "rustup": False}
    assert not is_machine_lock_held("brew")


def _crash() -> None:
    raise ZeroDivisionError


def test_a_failed_step_releases_its_machine_lock(real_ctx: Context) -> None:
    class FailingLockSpace(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(
                {"brew": LintStep(_crash, tier="fast", at="check", machine_lock="brew")},
            )

    with real_ctx, pytest.raises(typer.Exit):
        FailingLockSpace().lint()

    assert not is_machine_lock_held("brew")


def test_a_step_waits_for_its_machine_lock_and_names_the_holder(
    tmp_path: Path,
    log_console: None,
    _holder_details: None,
    capsys: pytest.CaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = log_console, _holder_details
    # read in a log: on a terminal the waiting line is in the step's window and goes with a pass
    held: dict[str, bool] = {}
    capsys.readouterr()
    describe = machine_lock_module._describe_holder

    with _held_by_another_thread() as release:
        # a timer could free the lock before a slow runner reaches the step, so the waiter frees it
        def describe_then_release(path: Path) -> str:
            text = describe(path)
            release.set()
            return text

        monkeypatch.setattr(machine_lock_module, "_describe_holder", describe_then_release)
        with context(chdir=tmp_path, dry_run=False):
            _lock_space(held).lint()

    err = strip_ansi(capsys.readouterr().err)
    # on Windows the temp folder is under the home folder, so it is shown from ~
    folder = machine_lock_module._home_relative(Path.cwd())
    assert (
        f'waiting for machine lock "brew": held by pid {os.getpid()} (bake update in {folder})'
    ) in err
    assert held["brew"] is True
    assert f"{MARKS.ok} brew" in err


@pytest.mark.usefixtures("default_sigint")
def test_ctrl_c_ends_a_parallel_step_that_waits_for_its_machine_lock(
    real_ctx: Context,
    capfd: pytest.CaptureFixture[str],
    held_elsewhere: threading.Event,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = capfd, held_elsewhere
    wait = machine_lock_module._wait
    stops: queue.Queue[threading.Event] = queue.Queue()

    def wait_and_tell(
        *args: Any, say: Callable[[str], None], stop: threading.Event, **options: Any
    ) -> None:
        def say_and_tell(line: str) -> None:
            say(line)
            stops.put(stop)

        wait(*args, say=say_and_tell, stop=stop, **options)

    monkeypatch.setattr(machine_lock_module, "_wait", wait_and_tell)
    ran: list[str] = []
    workers: list[threading.Thread] = []

    def interrupt() -> None:
        workers.append(threading.current_thread())
        stop = stops.get(timeout=20)
        _thread.interrupt_main()
        assert wait_until(stop.is_set)

    class WaitingSpace(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps(
                {
                    "interrupts": LintStep(interrupt, tier="fast", at="check", parallel=True),
                    "waits": LintStep(
                        lambda: ran.append("waits"),
                        tier="fast",
                        at="check",
                        parallel=True,
                        machine_lock="brew",
                    ),
                }
            )

    before = set(threading.enumerate())
    with real_ctx, pytest.raises(KeyboardInterrupt):
        WaitingSpace().lint(concurrency=2)

    # the interpreter joins every worker at exit, so one still waiting would hang bake
    deadline = time.monotonic() + 3
    while set(threading.enumerate()) - before and time.monotonic() < deadline:
        time.sleep(0.01)
    assert set(threading.enumerate()) - before == set()
    assert ran == []
    [entry] = real_ctx.summary.entries
    first, *rest = Text.from_markup(entry.message).plain.splitlines()
    assert first.startswith("lint  0 passed, 2 failed  ")
    assert first.endswith(" (interrupted)")
    assert rest == ["  ✗ interrupts (exit 130)", "  ✗ waits (exit 130)"]


def test_a_dry_run_takes_no_machine_lock(tmp_path: Path, held_elsewhere: threading.Event) -> None:
    _ = held_elsewhere
    held: dict[str, bool] = {}

    with context(chdir=tmp_path, dry_run=True):
        _lock_space(held).lint()

    assert held["brew"] is True


class PromptSpace(BaseSpace):
    def _get_lint_steps(self, **_: object) -> LintSteps:
        return lint_steps(
            {
                "quiet": LintStep(lambda: self.ctx.run("echo fine"), tier="fast", at="check"),
                "prompts": LintStep(
                    lambda: self.ctx.run("echo asked", interactive=True),
                    tier="fast",
                    at="check",
                    interactive=True,
                ),
            }
        )


def test_an_interactive_step_is_an_open_block_on_a_terminal_while_the_others_fold(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx:
        PromptSpace().lint()

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert lines[0] == "check"
    assert lines[1].rsplit("  ", 1)[0] == f"{MARKS.ok} quiet  "
    assert lines[2:4] == ["● prompts", f"{MARKS.cmd} echo asked"]
    assert f"{MARKS.cmd} echo fine" not in lines


def test_an_interactive_step_runs_with_no_terminal(
    real_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        PromptSpace().lint()

    out, err = capfd.readouterr()
    assert "asked" in out
    assert f"{MARKS.ok} prompts" in strip_ansi(err)
