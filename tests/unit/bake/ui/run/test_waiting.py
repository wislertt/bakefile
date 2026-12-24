import io
import re
import sys
import time

import pytest
import typer

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import run
from bake.ui.run.waiting import Call, call_together, waiting
from bake.utils.settings import bake_settings
from tests.utils.interrupt import interrupt_once_waiting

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
