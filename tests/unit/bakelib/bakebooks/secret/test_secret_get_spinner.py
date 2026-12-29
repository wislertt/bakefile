import io
import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import FetchFn, FnoxFetchFn, KeyringCache
from tests.utils.cli import read_terminal, record_terminal
from tests.utils.interrupt import wait_until

VALUE = "fake-value-7f3a"
AFTER_GET = "after-get"
SPINNER = [mark for mark in MARKS.spinner if mark not in "-|"]
ERASE_LINE, HIDE_CURSOR, SHOW_CURSOR = "\x1b[2K", "\x1b[?25l", "\x1b[?25h"

GET_APP = f"""
import sys
import time

import keyring
import typer
from keyring.backend import KeyringBackend

from bake.cli.common.context import context
from bake.cli.common.debug_command import DebugCommandGroup
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import CallableFetchFn, FnoxFetchFn, SecretError, fnox

case = sys.argv[1]
stored = {{}}


class DictKeyring(KeyringBackend):
    priority = 1

    def get_password(self, service, username):
        return stored.get((service, username))

    def set_password(self, service, username, password):
        stored[service, username] = password

    def delete_password(self, service, username):
        del stored[service, username]


class AskingFnoxFetchFn(FnoxFetchFn):
    pass


class Book(SecretUtils):
    def get_secret_fetch_fns(self):
        if case == "declared":
            return (fnox.DeclaredFnoxFetchFn("API_KEY", read_seeds=dict),)
        if case == "subclass":
            return (AskingFnoxFetchFn("API_KEY"),)
        if case == "custom":
            return (CallableFetchFn("API_KEY", fetch=lambda: fetch("API_KEY")),)
        return (FnoxFetchFn("API_KEY"),)


def fetch(key, seeds=None, *, saves=True):
    time.sleep(30 if case == "interrupted" else 0.3)
    if case == "failed":
        raise SecretError("the vault is sealed")
    return "{VALUE}"


fnox.fetch_from_fnox = fetch
keyring.set_keyring(DictKeyring())
book = Book()
if case == "cached":
    book.vault().set("API_KEY", "{VALUE}")
app = typer.Typer(cls=DebugCommandGroup)
app.add_typer(book._app)
try:
    app(["secret", "get", "API_KEY"], obj=context().obj)
finally:
    if case == "python-after-get":
        book.vault().delete("API_KEY")
        print("{AFTER_GET}", file=sys.stderr, flush=True)
        book.get_secret("API_KEY")
"""


@dataclass
class _Shown:
    exit_code: int
    stdout: bytes
    terminal: str

    def spun(self) -> bool:
        shown = strip_ansi(self.terminal)
        return any(f"{mark} API_KEY  $ fnox get API_KEY" in shown for mark in SPINNER)

    def left(self) -> str:
        # the live area is one line, so what follows its last erase is what stays
        return strip_ansi(self.terminal.rpartition(ERASE_LINE)[2]).replace("\r\n", "\n")


@dataclass
class _App:
    script: Path

    def _start(self, case: str, stdout: int, stderr: int) -> subprocess.Popen[bytes]:
        folder = self.script.parent
        env = {
            "HOME": str(folder),
            "USERPROFILE": str(folder),
            "XDG_CONFIG_HOME": str(folder / ".config"),
            "XDG_CACHE_HOME": str(folder / ".cache"),
            "PATH": os.defpath,
            "TERM": "xterm",
            "PYTHONUTF8": "1",
        }
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        return subprocess.Popen(
            [sys.executable, str(self.script), case],
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            cwd=folder,
            env=env,
            start_new_session=True,
        )

    def piped(self, case: str) -> tuple[int, bytes, bytes]:
        with self._start(case, subprocess.PIPE, subprocess.PIPE) as bake:
            stdout, stderr = bake.communicate(timeout=30)
        return bake.returncode, stdout, stderr

    def on_terminal(self, case: str, *, captured: bool = True) -> _Shown:
        import pty

        ours, theirs = pty.openpty()
        with self._start(case, subprocess.PIPE if captured else theirs, theirs) as bake:
            os.close(theirs)
            try:
                shown = b""
                if case == "interrupted":
                    shown = read_terminal(ours, until=b"fnox get API_KEY")
                    bake.send_signal(signal.SIGINT)
                shown += read_terminal(ours)
                stdout = bake.stdout.read() if bake.stdout else b""
                exit_code = bake.wait(timeout=30)
            finally:
                bake.kill()
                os.close(ours)
        return _Shown(exit_code, stdout, shown.decode())


@pytest.fixture
def app(tmp_path: Path) -> _App:
    script = tmp_path / "get_app.py"
    script.write_text(GET_APP, encoding="utf-8")
    return _App(script)


needs_pty = pytest.mark.skipif(os.name != "posix", reason="PTY only on Unix")


@needs_pty
@pytest.mark.parametrize("case", ["fetched", "declared"])
@pytest.mark.slow
def test_a_captured_get_spins_on_the_terminal_and_captures_only_the_value(
    app: _App, case: str
) -> None:
    shown = app.on_terminal(case)

    assert (shown.exit_code, shown.stdout) == (0, f"{VALUE}\n".encode())
    assert shown.spun()
    assert shown.left() == ""
    assert VALUE not in shown.terminal


@needs_pty
@pytest.mark.slow
def test_the_spinner_clears_before_the_value_prints_on_the_same_terminal(app: _App) -> None:
    shown = app.on_terminal("fetched", captured=False)

    assert shown.exit_code == 0
    assert shown.spun()
    assert shown.left() == f"{VALUE}\n"
    assert shown.terminal.endswith(f"{VALUE}\r\n")


@needs_pty
@pytest.mark.slow
def test_a_failed_fetch_leaves_only_the_error_box(app: _App) -> None:
    shown = app.on_terminal("failed")

    assert (shown.exit_code, shown.stdout) == (1, b"")
    assert shown.spun()
    assert "the vault is sealed" in shown.left()
    assert "API_KEY" not in shown.left()


@needs_pty
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.slow
def test_ctrl_c_during_the_fetch_restores_the_cursor_and_leaves_an_interrupted_row(
    app: _App,
) -> None:
    shown = app.on_terminal("interrupted")

    assert (shown.exit_code, shown.stdout) == (130, b"")
    assert shown.spun()
    assert shown.terminal.rindex(SHOW_CURSOR) > shown.terminal.rindex(HIDE_CURSOR)
    assert re.fullmatch(rf"{MARKS.fail} API_KEY  interrupted  \d+\.\ds\n", shown.left())


@needs_pty
@pytest.mark.parametrize("case", ["cached", "custom", "subclass"])
@pytest.mark.slow
def test_no_spinner_for_a_cached_value_or_a_fetch_function_that_may_ask(
    app: _App, case: str
) -> None:
    shown = app.on_terminal(case)

    assert (shown.exit_code, shown.stdout, shown.terminal) == (0, f"{VALUE}\n".encode(), "")


@pytest.mark.parametrize("case", ["fetched", "cached", "custom"])
@pytest.mark.slow
def test_a_piped_get_prints_the_value_and_nothing_on_stderr(app: _App, case: str) -> None:
    exit_code, stdout, stderr = app.piped(case)

    assert (exit_code, stdout.splitlines(), stderr) == (0, [VALUE.encode()], b"")


@needs_pty
@pytest.mark.slow
def test_a_python_fetch_after_a_get_in_the_same_process_has_no_spinner(app: _App) -> None:
    shown = app.on_terminal("python-after-get")
    during_get, _, after_get = shown.terminal.partition(f"{AFTER_GET}\r\n")

    assert (shown.exit_code, shown.stdout) == (0, f"{VALUE}\n".encode())
    assert "fnox get API_KEY" in during_get
    assert after_get == ""


def test_the_spinner_of_a_get_clears_before_the_value_prints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (FnoxFetchFn("API_KEY"),)

    def spins() -> bool:
        shown = strip_ansi(screen.getvalue().decode())
        return any(f"{mark} API_KEY  $ fnox get API_KEY" in shown for mark in SPINNER)

    def fetch(*_: object, **_kwargs: object) -> str:
        assert wait_until(spins)
        return VALUE

    screen = io.BytesIO()
    stream = io.TextIOWrapper(screen, encoding="utf-8", newline="", write_through=True)
    _, terminal = record_terminal(coloured=True)
    terminal.file, terminal.is_interactive, terminal.width = stream, True, 80
    monkeypatch.setattr(console, "err", terminal)
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.fetch_from_fnox", fetch)

    with pytest.raises(SystemExit) as stopped:
        Book()._app(["secret", "get", "API_KEY"], obj=context().obj)

    assert stopped.value.code == 0
    left = strip_ansi(screen.getvalue().decode().rpartition(ERASE_LINE)[2])
    assert left.lstrip("\r") == f"{VALUE}\n"


def test_a_python_caller_gets_no_spinner(monkeypatch: pytest.MonkeyPatch) -> None:
    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (FnoxFetchFn("API_KEY"),)

    shown, terminal = record_terminal(coloured=True)
    terminal.is_interactive = True
    monkeypatch.setattr(console, "err", terminal)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.fetch_from_fnox", lambda _: VALUE)
    monkeypatch.setattr(KeyringCache, "_get_entry", lambda _: None)
    monkeypatch.setattr(KeyringCache, "set", lambda *_: None)

    assert Book().get_secret("API_KEY") == VALUE
    assert shown.getvalue() == ""
