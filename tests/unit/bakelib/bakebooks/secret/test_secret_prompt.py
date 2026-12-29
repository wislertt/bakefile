import os
import re
import select
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils._sigterm import SigtermInterrupt
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import FetchFn, NullFetchFn, SecretError, UserInputFetchFn
from bakelib.refreshable_cache.fnox import DeclaredFnoxFetchFn
from bakelib.refreshable_cache.utils import _read_some, ask_hidden
from tests.utils.fake_fnox import FakeFnox

if sys.platform == "win32":
    pytest.skip("no pty on Windows", allow_module_level=True)

import pty
import termios

KEY = "DEMO_TOKEN"
PIPE_FORM = f"`some-command | bake secret set {KEY}`"
MULTI_LINE = "\r".join(["fake-begin", *(f"fake-{n:02}-" + "x" * 64 for n in range(60)), "fake-end"])
LONG = "fake-" + "y" * 5000


class _Typed(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (NullFetchFn[str | None](KEY),)


class _Asked(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (UserInputFetchFn(KEY, label="demo token"),)


class _AskedSeed(SecretUtils):
    def _ask_for_the_seed(self) -> dict[str, str | None]:
        return {KEY: UserInputFetchFn(KEY)()}

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return tuple(DeclaredFnoxFetchFn(key, self._ask_for_the_seed) for key in ("ONE", "TWO"))


class Terminal:
    def __init__(self) -> None:
        self.screen_end, self.program_end = pty.openpty()
        self.modes = termios.tcgetattr(self.program_end)
        self.screen = b""
        self._answered = threading.Event()
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None

    def answer(self, *pieces: str, brackets: bool = False, pause: float = 0) -> None:
        self._thread = threading.Thread(
            target=self._run, args=(pieces, brackets, pause), daemon=True
        )
        self._thread.start()

    def _run(self, pieces: tuple[str, ...], brackets: bool, pause: float) -> None:
        give_up = time.monotonic() + 30
        self._show_until(lambda: b": " in self.screen or time.monotonic() > give_up)
        if brackets and b"\x1b[?2004h" in self.screen:
            pieces = ("\x1b[200~", *pieces, "\x1b[201~")
        for piece in pieces:
            # a slave's input queue is as short as 1024 bytes
            for start in range(0, len(piece), 256):
                os.write(
                    self.screen_end, piece[start : start + 256].encode(errors="surrogateescape")
                )
            time.sleep(pause)
        self._answered.set()
        self._show_until(self._stopped.is_set)

    def _show_until(self, is_done: Callable[[], bool]) -> None:
        while (more := select.select([self.screen_end], [], [], 0.02)[0]) or not is_done():
            if more:
                shown = os.read(self.screen_end, 4096)
                if not shown:
                    return
                self.screen += shown

    def stop(self) -> None:
        self._stopped.set()
        if self._thread:
            self._thread.join(timeout=10)

    def close(self) -> None:
        self.stop()
        os.close(self.program_end)
        os.close(self.screen_end)

    def left_for_the_shell(self) -> bytes:
        raw = termios.tcgetattr(self.program_end)
        raw[3] &= ~(termios.ICANON | termios.ECHO)
        termios.tcsetattr(self.program_end, termios.TCSANOW, raw)
        left = b""
        is_over = False
        give_up = time.monotonic() + 30
        while not is_over:
            assert time.monotonic() < give_up, "the answer was never typed whole"
            # asked first: what the answer wrote last is there by then
            is_over = self._answered.is_set()
            while select.select([self.program_end], [], [], 0.05)[0]:
                left += os.read(self.program_end, 4096)
        return left


@pytest.fixture
def terminal() -> Iterator[Terminal]:
    terminal = Terminal()
    yield terminal
    terminal.close()


@pytest.fixture
def short_wait_after_enter(monkeypatch: pytest.MonkeyPatch) -> None:
    # only for answers with nothing after their end: a plain paste may pause between its lines
    monkeypatch.setattr("bakelib.refreshable_cache.utils.SECONDS_BETWEEN_PASTED_LINES", 0.02)


@contextmanager
def _attached(terminal: Terminal) -> Generator[None]:
    with (
        os.fdopen(os.dup(terminal.program_end), encoding="utf-8") as stdin,
        os.fdopen(os.dup(terminal.program_end), "w", encoding="utf-8") as stderr,
        pytest.MonkeyPatch.context() as patch,
    ):
        # not in the fixture: pytest puts its own streams back before the test's body
        patch.setattr("sys.stdin", stdin)
        patch.setattr("sys.stderr", stderr)
        yield


def _set(bakebook: SecretUtils, terminal: Terminal) -> int | str | None:
    with _attached(terminal), pytest.raises(SystemExit) as stopped:
        bakebook._app(["secret", "set", KEY], obj=context().obj)
    return stopped.value.code


def _assert_nothing_escaped(terminal: Terminal) -> None:
    assert termios.tcgetattr(terminal.program_end) == terminal.modes
    assert terminal.left_for_the_shell() == b""
    terminal.stop()
    assert b"fake" not in terminal.screen
    assert terminal.screen.count(b"\x1b[?2004h") == terminal.screen.count(b"\x1b[?2004l") == 1


@pytest.mark.parametrize(
    ("brackets", "end"),
    [
        pytest.param(True, "", id="bracketed-no-final-newline"),
        pytest.param(True, "\r", id="bracketed-final-newline", marks=pytest.mark.slow),
        pytest.param(False, "", id="plain-no-final-newline", marks=pytest.mark.slow),
        pytest.param(False, "\r", id="plain-final-newline"),
    ],
)
def test_set_refuses_a_multi_line_paste_and_leaves_the_shell_none_of_it(
    terminal: Terminal, brackets: bool, end: str
) -> None:
    bakebook = _Typed()
    bakebook.vault().set(KEY, "kept-old")
    terminal.answer(MULTI_LINE + end, brackets=brackets)

    assert _set(bakebook, terminal) == 1

    _assert_nothing_escaped(terminal)
    message = " ".join(strip_ansi(terminal.screen.decode()).replace("│", " ").split())
    assert PIPE_FORM in message
    assert "saved" not in message
    assert bakebook.get_secret(KEY) == "kept-old"


@pytest.mark.slow
def test_set_reads_a_bracketed_paste_that_arrives_in_slow_pieces(terminal: Terminal) -> None:
    bakebook = _Typed()
    terminal.answer("fake-one\r", "fake-two\r", "fake-three", brackets=True, pause=0.5)

    assert _set(bakebook, terminal) == 1

    _assert_nothing_escaped(terminal)
    assert bakebook.get_secret(KEY) is None


@pytest.mark.usefixtures("short_wait_after_enter")
@pytest.mark.parametrize(
    ("typed", "brackets", "stored"),
    [
        pytest.param((LONG + "\r",), False, LONG, id="long", marks=pytest.mark.slow),
        pytest.param((LONG + "\r",), True, LONG, id="long-bracketed"),
        pytest.param(
            (" fäke ✓\t\r",), False, " fäke ✓\t", id="spaces-and-accents", marks=pytest.mark.slow
        ),
        pytest.param(
            ("fake-wrong\x15fake one\x17twoo\x7f\r",),
            False,
            "fake two",
            id="line-word-and-character-erased",
        ),
        pytest.param(
            ("  \x17fake one \t\x17two\r",),
            False,
            "fake two",
            id="spaces-and-word-before-spaces-erased",
            marks=pytest.mark.slow,
        ),
        pytest.param(("fake\x1a-one\r",), False, "fake-one", id="suspend-key"),
    ],
)
def test_set_saves_a_single_line_whole(
    terminal: Terminal, typed: tuple[str, ...], brackets: bool, stored: str
) -> None:
    bakebook = _Typed()
    terminal.answer(*typed, brackets=brackets)

    assert _set(bakebook, terminal) == 0

    _assert_nothing_escaped(terminal)
    assert bakebook.get_secret(KEY) == stored


@pytest.mark.usefixtures("short_wait_after_enter")
def test_set_saves_a_bracketed_paste_once_enter_is_pressed(terminal: Terminal) -> None:
    bakebook = _Typed()
    terminal.answer("\x1b[200~fake-one\x1b[201~", "\r", pause=0.1)

    assert _set(bakebook, terminal) == 0

    assert bakebook.get_secret(KEY) == "fake-one"


@pytest.mark.usefixtures("short_wait_after_enter")
def test_set_stops_at_ctrl_d_and_saves_nothing(terminal: Terminal) -> None:
    bakebook = _Typed()
    terminal.answer("fake-part\x04")

    assert _set(bakebook, terminal) == 1

    _assert_nothing_escaped(terminal)
    assert bakebook.get_secret(KEY) is None


@pytest.mark.usefixtures("short_wait_after_enter")
def test_set_refuses_typed_bytes_that_are_not_text(terminal: Terminal) -> None:
    bakebook = _Typed()
    terminal.answer("fake-\udcff\r")

    assert _set(bakebook, terminal) == 1

    _assert_nothing_escaped(terminal)
    assert "the input is not UTF-8 text" in strip_ansi(terminal.screen.decode())
    assert bakebook.get_secret(KEY) is None


def test_set_stops_when_the_terminal_goes_away(
    terminal: Terminal, monkeypatch: pytest.MonkeyPatch
) -> None:
    bakebook = _Typed()
    reader, writer = os.pipe()
    os.close(writer)
    monkeypatch.setattr(
        "bakelib.refreshable_cache.utils._read_some", lambda _fd: _read_some(reader)
    )
    terminal.answer()

    assert _set(bakebook, terminal) == 1

    os.close(reader)
    _assert_nothing_escaped(terminal)
    assert bakebook.get_secret(KEY) is None


def test_a_fetch_function_that_asks_refuses_a_multi_line_paste_too(terminal: Terminal) -> None:
    terminal.answer(MULTI_LINE)

    with _attached(terminal), pytest.raises(SecretError) as caught:
        UserInputFetchFn(KEY, label="demo token")()

    assert PIPE_FORM in caught.value.message
    assert "fake" not in caught.value.message
    _assert_nothing_escaped(terminal)
    assert b"Paste your demo token" in terminal.screen


@pytest.mark.usefixtures("short_wait_after_enter")
def test_get_asks_on_the_terminal_and_gives_a_command_substitution_only_the_value(
    terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.answer("fake-one\r")

    with _attached(terminal), pytest.raises(SystemExit) as stopped:
        _Asked()._app(["secret", "get", KEY], obj=context().obj)

    assert stopped.value.code == 0
    assert capsys.readouterr().out == "fake-one\n"
    _assert_nothing_escaped(terminal)
    assert b"Paste your demo token" in terminal.screen


@pytest.fixture
def fake_fnox(monkeypatch: pytest.MonkeyPatch) -> FakeFnox:
    fake = FakeFnox()
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


def _press_ctrl_c(_fd: int) -> bytes:
    raise KeyboardInterrupt


def _lose_the_terminal(_fd: int) -> bytes:
    raise EOFError


@pytest.mark.usefixtures("short_wait_after_enter")
@pytest.mark.parametrize("name", ["get", "refresh"])
@pytest.mark.parametrize(
    ("read", "code", "is_interrupted"),
    [
        (_press_ctrl_c, 130, True),
        (lambda _fd: b"\x04", 1, False),
        (_lose_the_terminal, 1, False),
    ],
    ids=["ctrl-c", "ctrl-d", "terminal-gone"],
)
def test_only_ctrl_c_at_the_prompt_is_called_an_interrupt(
    terminal: Terminal,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    read: Callable[[int], bytes],
    code: int,
    is_interrupted: bool,
) -> None:
    monkeypatch.delenv(KEY, raising=False)
    monkeypatch.setattr("bakelib.refreshable_cache.utils._read_some", read)
    terminal.answer()

    with _attached(terminal), pytest.raises(SystemExit) as stopped:
        _Asked()._app(["secret", name, KEY], obj=context().obj)

    terminal.stop()
    assert stopped.value.code == code
    assert capsys.readouterr().out == ""
    rows = re.findall(
        rf"{MARKS.fail} {KEY}  interrupted  \d+\.\ds", strip_ansi(terminal.screen.decode())
    )
    assert len(rows) == is_interrupted


@pytest.mark.usefixtures("fake_fnox", "short_wait_after_enter")
@pytest.mark.parametrize(
    ("read", "code"),
    [(_press_ctrl_c, 130), (lambda _fd: b"\x04", 1), (_lose_the_terminal, 1)],
    ids=["ctrl-c", "ctrl-d", "terminal-gone"],
)
def test_a_stopped_set_keeps_the_old_value_and_only_ctrl_c_exits_130(
    terminal: Terminal,
    monkeypatch: pytest.MonkeyPatch,
    read: Callable[[int], bytes],
    code: int,
) -> None:
    bakebook = _Typed()
    bakebook.vault().set(KEY, "kept-old")
    monkeypatch.setattr("bakelib.refreshable_cache.utils._read_some", read)
    terminal.answer()

    assert _set(bakebook, terminal) == code

    _assert_nothing_escaped(terminal)
    assert "saved" not in strip_ansi(terminal.screen.decode())
    is_kept = bakebook.get_secret(KEY) == "kept-old"
    assert is_kept


@pytest.mark.parametrize(
    ("args", "interrupted"),
    [
        (("get", "ONE"), ["ONE"]),
        (("refresh", "ONE"), ["ONE"]),
        (("refresh",), ["ONE", "TWO"]),
    ],
    ids=["get", "refresh-one", "refresh-all"],
)
def test_ctrl_c_at_a_seed_prompt_exits_130_with_one_row_for_each_key(
    terminal: Terminal,
    monkeypatch: pytest.MonkeyPatch,
    fake_fnox: FakeFnox,
    args: tuple[str, ...],
    interrupted: list[str],
) -> None:
    monkeypatch.delenv(KEY, raising=False)
    monkeypatch.setattr("bakelib.refreshable_cache.utils._read_some", _press_ctrl_c)
    terminal.answer()

    with _attached(terminal), pytest.raises(SystemExit) as stopped:
        _AskedSeed()._app(["secret", *args], obj=context().obj)

    terminal.stop()
    assert stopped.value.code == 130
    assert not any("get" in call for call in fake_fnox.calls)
    shown = strip_ansi(terminal.screen.decode())
    assert re.findall(rf"{MARKS.fail} (\w+)  interrupted", shown) == interrupted


ASK_ON_A_CONTROLLING_TERMINAL = """
import fcntl, sys, termios
from bakelib.refreshable_cache.utils import ask_hidden
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
before = termios.tcgetattr(0)
try:
    ask_hidden("DEMO_TOKEN", "Value of DEMO_TOKEN")
except KeyboardInterrupt:
    sys.exit(7 if termios.tcgetattr(0) == before else 8)
"""


def test_ctrl_c_gives_the_terminal_its_settings_back(terminal: Terminal) -> None:
    terminal.answer("fake-part\x03")

    result = subprocess.run(
        [sys.executable, "-c", ASK_ON_A_CONTROLLING_TERMINAL],
        stdin=terminal.program_end,
        stdout=subprocess.PIPE,
        stderr=terminal.program_end,
        start_new_session=True,
        timeout=60,
        check=False,
    )

    terminal.stop()
    assert result.returncode == 7, terminal.screen
    assert b"fake" not in terminal.screen


def test_sigterm_gives_the_terminal_its_settings_back(
    terminal: Terminal, monkeypatch: pytest.MonkeyPatch
) -> None:
    echo_while_asking: list[int] = []

    def _receive_sigterm(fd: int) -> bytes:
        echo_while_asking.append(termios.tcgetattr(fd)[3] & termios.ECHO)
        raise SigtermInterrupt

    monkeypatch.setattr("bakelib.refreshable_cache.utils._read_some", _receive_sigterm)
    terminal.answer()

    with _attached(terminal), pytest.raises(SigtermInterrupt):
        ask_hidden(KEY, f"Value of {KEY}")

    terminal.stop()
    assert echo_while_asking == [0]
    assert termios.tcgetattr(terminal.program_end) == terminal.modes


ASK_AS_A_SHELL_JOB = """
import fcntl, os, signal, sys, termios
from bakelib.refreshable_cache.utils import ask_hidden
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
signal.signal(signal.SIGTTOU, signal.SIG_IGN)
job = os.fork()
if job == 0:
    os.setpgid(0, 0)
    os.tcsetpgrp(0, os.getpid())
    print(ascii(ask_hidden("DEMO_TOKEN", "Value of DEMO_TOKEN")), flush=True)
    os._exit(0)
_, status = os.waitpid(job, os.WUNTRACED)
if os.WIFSTOPPED(status):
    os.killpg(job, signal.SIGKILL)
    sys.exit("suspended")
sys.exit(os.waitstatus_to_exitcode(status))
"""


@pytest.mark.parametrize("name", ["VSUSP", "VDSUSP"])
@pytest.mark.slow
def test_a_suspend_key_neither_stops_bake_nor_joins_the_value(
    terminal: Terminal, name: str
) -> None:
    if not hasattr(termios, name):
        pytest.skip(f"no {name} on this system")
    key = terminal.modes[6][getattr(termios, name)].decode()
    terminal.answer("fake-", key, "one\r", pause=0.1)

    result = subprocess.run(
        [sys.executable, "-c", ASK_AS_A_SHELL_JOB],
        stdin=terminal.program_end,
        stdout=subprocess.PIPE,
        stderr=terminal.program_end,
        start_new_session=True,
        timeout=60,
        check=False,
    )

    terminal.stop()
    assert result.stdout == b"'fake-one'\n", terminal.screen
    assert result.returncode == 0
    assert b"fake" not in terminal.screen
