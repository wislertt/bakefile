import io
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

import pytest
import typer
from rich.live import Live

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import run
from bake.ui.run.main import _sigint_deferred
from bake.ui.run.step_batch import StepBatch
from bake.ui.run.waiting import Call, call_together, waiting
from bake.utils._sigterm import SIGTERM_EXIT_CODE, sigterm_interrupts
from bake.utils.settings import bake_settings
from tests.utils.interrupt import interrupt_once_waiting, sigterm_bake_while_it_runs, wait_until

COMMAND = "fnox get DB_PASSWORD"
ERASE_LINE, SHOW_CURSOR = "\x1b[2K", "\x1b[?25h"


def _console(monkeypatch: pytest.MonkeyPatch, *, live: bool, coloured: bool = True) -> io.StringIO:
    shown = io.StringIO()
    err = console.Console(
        file=shown,
        force_terminal=True,
        force_interactive=live,
        color_system="standard" if coloured else None,
        no_color=not coloured,
        width=80,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "err", err)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return shown


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    return _console(monkeypatch, live=True)


@pytest.fixture
def log(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    return _console(monkeypatch, live=False)


def _spun(shown: str) -> bool:
    return any(f"{mark} " in strip_ansi(shown) for mark in MARKS.spinner if mark not in "-|")


def _left_on_screen(shown: str) -> str:
    # the live area is one line, so what follows its last erase is what stays
    return re.sub(r"\d+\.\ds", "TIME", strip_ansi(shown.rpartition(ERASE_LINE)[2])).strip()


def test_on_a_terminal_the_spinner_line_turns_into_the_result_row(terminal: io.StringIO) -> None:
    with waiting("DB_PASSWORD", COMMAND) as wait:
        wait.note = "refreshed"

    shown = terminal.getvalue()
    assert re.search(
        rf"\x1b\[34m[{re.escape(''.join(MARKS.spinner))}]\x1b\[0m \x1b\[1mDB_PASSWORD\x1b\[0m  "
        rf"\x1b\[2m\$ {COMMAND}\x1b\[0m +\x1b\[2m +0\.\ds\x1b\[0m",
        shown,
    )
    assert _left_on_screen(shown) == f"{MARKS.ok} DB_PASSWORD  refreshed  TIME"
    assert MARKS.start not in shown
    assert SHOW_CURSOR in shown


def test_without_a_live_terminal_a_start_row_and_a_result_row_print(log: io.StringIO) -> None:
    with waiting("DB_PASSWORD", COMMAND, name_width=13) as wait:
        assert strip_ansi(log.getvalue()) == f"{MARKS.start} DB_PASSWORD    $ {COMMAND}\n"
        wait.status, wait.note = "warned", "expires tomorrow"

    lines = strip_ansi(log.getvalue()).splitlines()
    assert len(lines) == 2
    assert re.fullmatch(rf"{MARKS.warn} DB_PASSWORD    expires tomorrow  \d+\.\ds", lines[1])
    assert ERASE_LINE not in log.getvalue()


@pytest.mark.parametrize("live", [True, False])
def test_with_no_colour_no_style_is_written(monkeypatch: pytest.MonkeyPatch, live: bool) -> None:
    shown = _console(monkeypatch, live=live, coloured=False)
    with waiting("DB_PASSWORD", COMMAND):
        pass
    assert re.search(r"\x1b\[[\d;]*m", shown.getvalue()) is None
    assert f"{MARKS.ok} DB_PASSWORD" in shown.getvalue()


@pytest.mark.parametrize(
    ("raised", "state"),
    [
        (ValueError("fake-secret"), "failed"),
        (KeyboardInterrupt(), "interrupted"),
        (typer.Exit(3), "failed"),
    ],
    ids=["error", "ctrl-c", "exit"],
)
@pytest.mark.parametrize("live", [True, False])
def test_an_exception_ends_the_spinner_in_a_failed_row(
    monkeypatch: pytest.MonkeyPatch, live: bool, raised: BaseException, state: str
) -> None:
    shown = _console(monkeypatch, live=live)

    with pytest.raises(type(raised)), waiting("DB_PASSWORD", COMMAND) as wait:
        wait.note, wait.shows_row = "refreshed", False
        raise raised

    text = shown.getvalue()
    last = _left_on_screen(text).splitlines()[-1]
    assert last == f"{MARKS.fail} DB_PASSWORD  {state}  TIME"
    assert f"\x1b[31m{state}\x1b[0m" in text
    assert "fake-secret" not in text
    assert (SHOW_CURSOR in text) == live


def test_a_failure_may_name_its_own_state(log: io.StringIO) -> None:
    with pytest.raises(ValueError), waiting("DB_PASSWORD") as wait:
        wait.state = "rejected"
        raise ValueError
    assert f"{MARKS.fail} DB_PASSWORD  rejected  " in strip_ansi(log.getvalue())


def test_an_exit_with_code_0_is_no_failure(log: io.StringIO) -> None:
    with pytest.raises(typer.Exit), waiting("DB_PASSWORD"):
        raise typer.Exit(0)
    assert f"{MARKS.ok} DB_PASSWORD  " in strip_ansi(log.getvalue())


def test_a_caller_may_print_the_row_itself_after_the_wait(
    monkeypatch: pytest.MonkeyPatch, terminal: io.StringIO
) -> None:
    clock = [10.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])

    with waiting("DB_PASSWORD", COMMAND) as wait:
        wait.shows_row = False
        clock[0] += 2.5

    assert _spun(terminal.getvalue())
    assert _left_on_screen(terminal.getvalue()) == ""
    assert wait.seconds == 2.5


@pytest.mark.parametrize("live", [True, False])
def test_without_a_result_row_even_an_exception_prints_none(
    monkeypatch: pytest.MonkeyPatch, live: bool
) -> None:
    shown = _console(monkeypatch, live=live)

    with pytest.raises(ValueError), waiting("DB_PASSWORD", COMMAND, result_row=False):
        raise ValueError

    start = "" if live else f"{MARKS.start} DB_PASSWORD  $ {COMMAND}"
    assert _left_on_screen(shown.getvalue()) == start


def test_a_quiet_command_inside_starts_no_second_spinner(terminal: io.StringIO) -> None:
    with waiting("DB_PASSWORD", COMMAND):
        run(
            ["echo", "fake-secret"],
            stream=False,
            capture_output=True,
            echo=False,
            redact=True,
            check=False,
        )

    shown = strip_ansi(terminal.getvalue())
    assert "echo" not in shown
    assert "fake-secret" not in shown
    assert _left_on_screen(terminal.getvalue()) == f"{MARKS.ok} DB_PASSWORD  TIME"


def test_inside_a_collapsing_step_the_rows_go_to_its_window(terminal: io.StringIO) -> None:
    with (
        pytest.raises(typer.Exit),
        console.step("outer", collapse=True),
        waiting("DB_PASSWORD", COMMAND),
    ):
        raise typer.Exit(1)

    after = strip_ansi(terminal.getvalue().rpartition(ERASE_LINE)[2]).splitlines()
    assert after[0].startswith(f"{MARKS.fail} outer")
    assert after[1].endswith(f"{MARKS.start} DB_PASSWORD  $ {COMMAND}")
    assert f"{MARKS.fail} DB_PASSWORD  failed" in after[2]


def test_a_wait_that_may_ask_for_input_never_animates(terminal: io.StringIO) -> None:
    with waiting("DB_PASSWORD", animated=False):
        assert strip_ansi(terminal.getvalue()) == f"{MARKS.start} DB_PASSWORD\n"

    lines = strip_ansi(terminal.getvalue()).splitlines()
    assert re.fullmatch(rf"{MARKS.ok} DB_PASSWORD  \d+\.\ds", lines[1])
    assert ERASE_LINE not in terminal.getvalue()


def test_without_its_rows_a_wait_shows_only_the_spinner(terminal: io.StringIO) -> None:
    with waiting("DB_PASSWORD", COMMAND, start_row=False, result_row=False):
        pass

    assert _spun(terminal.getvalue())
    assert _left_on_screen(terminal.getvalue()) == ""


def test_without_its_rows_a_wait_shows_nothing_in_a_log(log: io.StringIO) -> None:
    with waiting("DB_PASSWORD", COMMAND, start_row=False, result_row=False):
        pass

    assert log.getvalue() == ""


@pytest.mark.usefixtures("default_sigint")
def test_ctrl_c_ends_the_running_children_and_one_that_starts_after_it(
    monkeypatch: pytest.MonkeyPatch, terminal: io.StringIO
) -> None:
    interrupt = interrupt_once_waiting(monkeypatch)
    codes: list[int] = []

    def child() -> None:
        sleep = [sys.executable, "-c", "import time; time.sleep(20)"]
        codes.append(
            run(sleep, stream=False, capture_output=True, check=False, echo=False).returncode
        )

    def two_children() -> None:
        interrupt()
        child()
        child()

    never_started = Call("NEXT", COMMAND, child)
    interrupted = Call("DB_PASSWORD", COMMAND, two_children)
    with pytest.raises(KeyboardInterrupt):
        call_together([interrupted, never_started], max_workers=1)

    assert interrupted.future.exception() is None
    assert len(codes) == 2
    assert 0 not in codes
    assert never_started.future.cancelled()
    assert terminal.getvalue().rindex(SHOW_CURSOR) > terminal.getvalue().rindex("\x1b[?25l")


def _sleep(codes: list[int]) -> None:
    sleep = [sys.executable, "-c", "import time; time.sleep(20)"]
    codes.append(run(sleep, stream=False, capture_output=True, check=False, echo=False).returncode)


@pytest.mark.usefixtures("log")
def test_ctrl_c_ends_the_children_of_a_group_inside_a_parallel_step() -> None:
    codes: list[int] = []
    raised: list[BaseException] = []
    fetched, running = Call("FETCHED", COMMAND, lambda: None), threading.Event()

    def slow() -> None:
        running.set()
        _sleep(codes)

    def in_step(batch: StepBatch) -> None:
        try:
            with batch.step("secrets"):
                call_together([fetched, Call("SLOW", COMMAND, slow)], max_workers=2)
        except KeyboardInterrupt as exc:
            raised.append(exc)

    with pytest.raises(KeyboardInterrupt), StepBatch(["secrets"]) as batch:
        worker = threading.Thread(target=in_step, args=(batch,))
        worker.start()
        assert running.wait(timeout=20)
        raise KeyboardInterrupt

    worker.join(timeout=30)
    assert fetched.future.exception(timeout=0) is None
    assert 0 not in codes
    # the caller of the group saves nothing, since the group raises
    assert len(raised) == 1


@pytest.mark.parametrize("live", [True, False])
def test_ctrl_c_ends_the_children_of_a_group_inside_nested_parallel_steps(
    monkeypatch: pytest.MonkeyPatch, live: bool
) -> None:
    _console(monkeypatch, live=live)
    codes: list[int] = []
    ends: list[str] = []
    running = threading.Event()

    def slow() -> None:
        running.set()
        _sleep(codes)

    call = Call("SLOW", COMMAND, slow)

    def refresh() -> None:
        try:
            call_together([call], max_workers=1)
            ends.append("saved")
        except KeyboardInterrupt:
            ends.append("interrupted")

    def in_step(batch: StepBatch, depth: int) -> None:
        with batch.step("secrets"):
            if depth == 0:
                refresh()
                return
            with StepBatch(["secrets"], collapse=True) as inner:
                worker = threading.Thread(target=in_step, args=(inner, depth - 1))
                worker.start()
                worker.join()

    with pytest.raises(KeyboardInterrupt), StepBatch(["secrets"], collapse=True) as batch:
        outermost = threading.Thread(target=in_step, args=(batch, 2))
        outermost.start()
        assert running.wait(timeout=20)
        raise KeyboardInterrupt

    outermost.join(timeout=30)
    assert ends == ["interrupted"]
    assert call.future.exception(timeout=20) is None
    assert len(codes) == 1
    assert codes[0] != 0


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no process groups")
@pytest.mark.usefixtures("default_sigint", "terminal")
def test_ctrl_c_ends_a_helper_that_ignores_sigterm_and_outlives_its_leader(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    interrupt = interrupt_once_waiting(monkeypatch)
    ready, ended = tmp_path / "ready", tmp_path / "ended"
    helper = f"trap '' TERM; touch '{ready}'; sleep 20; touch '{ended}'"

    def interrupt_when_ready() -> None:
        while not ready.exists():
            time.sleep(0.01)
        interrupt()

    def fetch() -> int:
        threading.Thread(target=interrupt_when_ready, daemon=True).start()
        script = ["sh", "-c", 'sh -c "$1" & wait', "sh", helper]
        return run(script, stream=False, capture_output=True, check=False, echo=False).returncode

    call = Call("DB_PASSWORD", COMMAND, fetch)
    with pytest.raises(KeyboardInterrupt):
        call_together([call], max_workers=1)

    assert call.future.result(timeout=20) == -signal.SIGTERM
    assert not ended.exists()


@pytest.mark.usefixtures("default_sigint", "terminal")
def test_a_second_ctrl_c_does_not_cut_the_kill_short(monkeypatch: pytest.MonkeyPatch) -> None:
    interrupt = interrupt_once_waiting(monkeypatch)
    codes: list[int] = []
    stop = Live.stop

    def interrupted_stop(live: Live) -> None:
        signal.raise_signal(signal.SIGINT)
        stop(live)

    monkeypatch.setattr(Live, "stop", interrupted_stop)
    if sys.platform != "win32":
        killpg = os.killpg

        def interrupted_killpg(group: int, signum: int) -> None:
            signal.raise_signal(signal.SIGINT)
            killpg(group, signum)

        monkeypatch.setattr(os, "killpg", interrupted_killpg)

    def fetch() -> None:
        interrupt()
        _sleep(codes)

    call = Call("DB_PASSWORD", COMMAND, fetch)
    with pytest.raises(KeyboardInterrupt):
        call_together([call], max_workers=1)

    # on Windows the kill may outlast the group's own wait for its workers
    assert call.future.exception(timeout=20) is None
    assert len(codes) == 1
    assert codes[0] != 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint", "terminal")
def test_a_sigterm_after_a_ctrl_c_does_not_cut_the_kill_short(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    interrupt = interrupt_once_waiting(monkeypatch)
    ready = tmp_path / "ready"
    killpg = os.killpg

    def killpg_then_sigterm(group: int, signum: int) -> None:
        killpg(group, signum)
        if signum == signal.SIGTERM:
            signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(os, "killpg", killpg_then_sigterm)

    def interrupt_when_ready() -> None:
        assert wait_until(ready.exists)
        interrupt()

    def fetch() -> int:
        threading.Thread(target=interrupt_when_ready, daemon=True).start()
        script = ["sh", "-c", f"trap '' TERM; touch '{ready}'; sleep 5"]
        return run(script, stream=False, capture_output=True, check=False, echo=False).returncode

    call = Call("DB_PASSWORD", COMMAND, fetch)
    with pytest.raises(SystemExit) as raised, sigterm_interrupts():
        call_together([call], max_workers=1)

    assert raised.value.code == SIGTERM_EXIT_CODE
    assert call.future.result(timeout=20) == -signal.SIGKILL


@pytest.mark.usefixtures("default_sigint")
def test_a_ctrl_c_inside_the_handler_of_another_does_not_hang() -> None:
    inside: list[str] = []

    def interrupt_again(_frame: object, event: str, _arg: object) -> None:
        if event == "return" and not inside:
            inside.append(event)
            signal.raise_signal(signal.SIGINT)

    with _sigint_deferred() as interrupted:
        sys.setprofile(interrupt_again)
        try:
            signal.raise_signal(signal.SIGINT)
        finally:
            sys.setprofile(None)

    assert inside
    assert interrupted.is_set()


def test_an_ended_call_keeps_its_live_row_until_the_group_ends(terminal: io.StringIO) -> None:
    def shows(*rows: str) -> bool:
        shown = strip_ansi(terminal.getvalue())
        return all(re.search(rf"{row} +\d+\.\ds", shown) for row in rows)

    def fail() -> None:
        raise ValueError

    def last() -> None:
        give_up = threading.Event()
        timer = threading.Timer(20, give_up.set)
        timer.start()
        rows = (rf"{re.escape(MARKS.ok)} GOOD  fetched", rf"{re.escape(MARKS.fail)} BAD   failed")
        while not shows(*rows):
            assert not give_up.is_set()
            time.sleep(0.01)
        timer.cancel()

    calls = [Call(name, COMMAND, do) for name, do in (("GOOD", str), ("BAD", fail), ("LAST", last))]
    call_together(calls, max_workers=3)

    assert calls[2].future.exception() is None
    assert isinstance(calls[1].future.exception(), ValueError)
    assert _left_on_screen(terminal.getvalue()) == ""


def test_off_a_terminal_every_start_row_prints_before_the_first_call_ends(log: io.StringIO) -> None:
    at_start: list[str] = []
    first = Call("ONE", "get ONE", lambda: at_start.append(log.getvalue()))

    call_together([first, Call("TWO", "get TWO", lambda: None)], max_workers=1, name_width=4)

    rows = f"{MARKS.start} ONE   $ get ONE\n{MARKS.start} TWO   $ get TWO\n"
    assert strip_ansi(at_start[0]) == rows
    assert strip_ansi(log.getvalue()) == rows


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_sigterm_kills_the_commands_of_calls_made_together(tmp_path: Path) -> None:
    body = (
        "from bake.ui.run.waiting import Call, call_together\n"
        "    fetch = lambda: run(COMMAND, stream=False, capture_output=True, check=False)\n"
        "    call_together([Call('one', 'fetch', fetch)], max_workers=1)"
    )

    code, ended = sigterm_bake_while_it_runs(body, tmp_path)

    assert (code, ended) == (143, [True, True])


def test_no_line_of_a_row_is_a_live_command(
    log: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    with pytest.raises(OSError), waiting("a\n::error::x", "rm ##[error]y"):
        raise OSError

    shown = strip_ansi(log.getvalue()).splitlines()
    assert sum("::error::x" in line for line in shown) == 2
    assert not [line for line in shown if line.lstrip().startswith("::") or "##[" in line]
