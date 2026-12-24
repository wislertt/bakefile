import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import keyring
import pytest

from bake.ui.look import MARKS
from bake.ui.run import run
from bake.utils.settings import bake_settings
from bakelib.refreshable_cache import CallableFetchFn, FnoxFetchFn, SecretError
from bakelib.refreshable_cache.fnox import DeclaredFnoxFetchFn
from tests.unit.bakelib.bakebooks.secret.test_secret_refresh import (
    ERASE_LINE,
    SPINNER,
    VALUE,
    _book,
    _lines,
    _live_terminal,
    _refresh,
    strip_ansi,
)
from tests.utils.cli import read_terminal
from tests.utils.fake_fnox import FakeFnox
from tests.utils.interrupt import interrupt_once_waiting

KEYS = tuple(f"KEY_{number}" for number in range(8))
HIDE_CURSOR, SHOW_CURSOR = "\x1b[?25l", "\x1b[?25h"


@pytest.fixture(autouse=True)
def not_in_github_actions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setattr(bake_settings, "bake_nested", False)


class _MeetingFnox(FakeFnox):
    def __init__(self, together: int) -> None:
        super().__init__(remote=dict.fromkeys(KEYS, VALUE))
        self.barrier = threading.Barrier(together)
        self.lock = threading.Lock()
        self.running = 0
        self.most_running = 0

    def __call__(
        self,
        argv: list[str],
        *,
        input: str | None = None,
        env: Mapping[str, str | None] | None = None,
        **kwargs: Any,
    ) -> Any:
        if "get" not in argv:
            return super().__call__(argv, input=input, env=env, **kwargs)
        with self.lock:
            self.running += 1
            self.most_running = max(self.most_running, self.running)
        try:
            # breaks, and fails the fetch, unless this many fetches run at once
            self.barrier.wait(timeout=20)
            return super().__call__(argv, input=input, env=env, **kwargs)
        finally:
            with self.lock:
                self.running -= 1


def test_a_bare_refresh_fetches_four_keys_at_once_and_never_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fnox = _MeetingFnox(together=4)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fnox)

    result = _refresh(_book(*map(FnoxFetchFn, KEYS)))

    assert result.exit_code == 0
    assert "8 refreshed" in result.stderr
    assert fnox.most_running == 4


@dataclass
class _Events:
    seen: list[tuple[str, bool]] = field(default_factory=list)

    def add(self, name: str) -> None:
        self.seen.append((name, threading.current_thread() is threading.main_thread()))

    def names(self) -> list[str]:
        return [name for name, _ in self.seen]


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> _Events:
    events = _Events()
    fnox = FakeFnox(remote=dict.fromkeys(KEYS, VALUE))
    save = keyring.set_password

    def fetch(argv: list[str], **kwargs: Any) -> Any:
        if "get" in argv:
            events.add("fetch")
        return fnox(argv, **kwargs)

    def set_password(*args: str) -> None:
        events.add("save")
        save(*args)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fetch)
    monkeypatch.setattr(keyring, "set_password", set_password)
    monkeypatch.setattr("bakelib.bakebooks.secret.secret._mask", lambda _: events.add("mask"))
    return events


def test_the_main_thread_masks_and_saves_after_every_fetch(events: _Events) -> None:
    result = _refresh(_book(*map(FnoxFetchFn, KEYS[:3])))

    assert result.exit_code == 0
    assert events.seen == [("fetch", False)] * 3 + [("mask", True), ("save", True)] * 3


def test_a_fetch_function_that_may_ask_runs_after_the_parallel_fetches(events: _Events) -> None:
    def ask() -> str:
        events.add("ask")
        return VALUE

    book = _book(CallableFetchFn("ASKS", fetch=ask), *map(FnoxFetchFn, KEYS[:2]))
    result = _refresh(book)

    assert result.exit_code == 0
    assert events.names() == ["fetch", "fetch", "ask", *["mask", "save"] * 3]
    assert ("ask", True) in events.seen
    rows = [line.split()[1] for line in _lines(result.stderr) if line.startswith(MARKS.ok)]
    assert rows == ["ASKS", "KEY_0", "KEY_1", "refresh"]


def test_the_seeds_are_read_once_in_the_main_thread(events: _Events) -> None:
    def read_seeds() -> dict[str, str | None]:
        events.add("seeds")
        return {"SEED": "fake-seed"}

    book = _book(*(DeclaredFnoxFetchFn(key, read_seeds=read_seeds) for key in KEYS[:3]))
    result = _refresh(book)

    assert result.exit_code == 0
    assert events.seen[0] == ("seeds", True)
    assert events.names().count("seeds") == 1
    assert "fake-seed" not in result.output


def test_a_key_refused_before_its_fetch_fails_alone_without_a_time(events: _Events) -> None:
    def refuse() -> dict[str, str | None]:
        raise SecretError("the seed store is locked")

    result = _refresh(
        _book(FnoxFetchFn("KEY_0"), DeclaredFnoxFetchFn("BAD", refuse), FnoxFetchFn("KEY_1"))
    )

    assert result.exit_code == 1
    assert events.names().count("fetch") == 2
    assert _lines(result.stderr)[:6] == [
        f"{MARKS.start} KEY_0  $ fnox get KEY_0",
        f"{MARKS.ok} KEY_0  refreshed  TIME",
        f"{MARKS.fail} BAD    failed",
        f"  {MARKS.gutter} the seed store is locked",
        f"{MARKS.start} KEY_1  $ fnox get KEY_1",
        f"{MARKS.ok} KEY_1  refreshed  TIME",
    ]


def test_ctrl_c_while_fetching_saves_nothing_and_marks_every_key(
    monkeypatch: pytest.MonkeyPatch, events: _Events
) -> None:
    shown = _live_terminal(monkeypatch)
    interrupt = interrupt_once_waiting(monkeypatch)

    def refuse() -> dict[str, str | None]:
        raise SecretError("the seed store is locked")

    def fetch(argv: list[str], **_: Any) -> Any:
        if "get" not in argv:
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[-1] == "KEY_0":
            return subprocess.CompletedProcess(argv, 0, VALUE, "")
        interrupt()
        # only the kill on Ctrl-C ends this child in time
        sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
        return run(sleep, stream=False, check=False, echo=False)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fetch)
    book = _book(FnoxFetchFn("KEY_0"), DeclaredFnoxFetchFn("BAD", refuse), FnoxFetchFn("KEY_1"))
    result = _refresh(book)

    assert result.exit_code == 130
    assert events.names() == []
    assert _lines(shown.getvalue().rpartition(SHOW_CURSOR)[2])[-4:] == [
        f"{MARKS.fail} KEY_0  interrupted  TIME",
        f"{MARKS.fail} BAD    failed",
        f"  {MARKS.gutter} the seed store is locked",
        f"{MARKS.fail} KEY_1  interrupted  TIME",
    ]


@pytest.mark.usefixtures("events")
def test_ctrl_c_while_saving_keeps_the_keys_already_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    save = keyring.set_password
    saved: list[str] = []

    def interrupted_at_the_second(service: str, username: str, password: str) -> None:
        if saved:
            raise KeyboardInterrupt
        saved.append(username)
        save(service, username, password)

    monkeypatch.setattr(keyring, "set_password", interrupted_at_the_second)

    result = _refresh(_book(*map(FnoxFetchFn, KEYS[:3])))

    assert result.exit_code == 130
    assert len(saved) == 1
    assert [line for line in _lines(result.stderr) if not line.startswith(MARKS.start)] == [
        f"{MARKS.ok} KEY_0  refreshed  TIME",
        f"{MARKS.fail} KEY_1  interrupted  TIME",
    ]


FAKE_FNOX = f"""#!/bin/sh
log="$HOME/fnox.log"
if [ "$1" = config-files ]; then
    echo "config $$" >> "$log"
    # the checks before the fetches list the files once per key
    if [ -e "$HOME/slow" ] && [ "$(grep -c config "$log")" -gt 3 ]; then
        trap 'exit 0' TERM
        sleep 60
    fi
    exit 0
fi
echo "start $$" >> "$log"
sleep "${{FAKE_SECONDS:-0.5}}"
echo "end $$" >> "$log"
if [ "$3" = BAD ]; then
    echo "Error: fake-fnox-text" >&2
    exit 1
fi
echo "{VALUE}"
"""

REFRESH_APP = """
import os

import keyring
import typer
from keyring.backend import KeyringBackend

from bake.cli.common.context import context
from bake.cli.common.debug_command import DebugCommandGroup
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import FnoxFetchFn


class SavingKeyring(KeyringBackend):
    priority = 1

    def get_password(self, service, username):
        return None

    def set_password(self, service, username, password):
        with open("saved.log", "a") as log:
            log.write("saved\\n")


class Book(SecretUtils):
    def get_secret_fetch_fns(self):
        return tuple(FnoxFetchFn(key) for key in os.environ["FAKE_KEYS"].split())


keyring.set_keyring(SavingKeyring())
app = typer.Typer(cls=DebugCommandGroup)
app.add_typer(Book()._app)
app(["secret", "refresh"], obj=context().obj)
"""


@dataclass
class _App:
    folder: Path

    def start(self, keys: str, stderr: int, seconds: str = "0.5") -> subprocess.Popen[bytes]:
        env = {
            "HOME": str(self.folder),
            "XDG_CONFIG_HOME": str(self.folder / ".config"),
            "XDG_CACHE_HOME": str(self.folder / ".cache"),
            "PATH": f"{self.folder / 'bin'}{os.pathsep}{os.defpath}",
            "TERM": "xterm",
            "PYTHONUTF8": "1",
            "FAKE_KEYS": keys,
            "FAKE_SECONDS": seconds,
        }
        return subprocess.Popen(
            [sys.executable, str(self.folder / "app.py")],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=stderr,
            cwd=self.folder,
            env=env,
            start_new_session=True,
        )

    def on_terminal(
        self, keys: str, *, interrupt_at: str = "", seconds: str = "0.5"
    ) -> tuple[int, str]:
        import pty

        ours, theirs = pty.openpty()
        with self.start(keys, theirs, seconds) as bake:
            os.close(theirs)
            try:
                shown = b""
                if interrupt_at:
                    shown = read_terminal(ours, until=interrupt_at.encode())
                    # every row is drawn and every child started by now
                    shown += read_terminal(ours, seconds=1)
                    bake.send_signal(signal.SIGINT)
                shown += read_terminal(ours)
                exit_code = bake.wait(timeout=30)
            finally:
                bake.kill()
                os.close(ours)
        return exit_code, shown.decode()

    def log(self) -> list[str]:
        return (self.folder / "fnox.log").read_text().splitlines()

    def saved(self) -> int:
        log = self.folder / "saved.log"
        return len(log.read_text().splitlines()) if log.exists() else 0

    def running_children(self) -> list[int]:
        return [pid for pid in (int(line.split()[1]) for line in self.log()) if _is_running(pid)]


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.fixture
def app(tmp_path: Path) -> _App:
    fnox = tmp_path / "bin" / "fnox"
    fnox.parent.mkdir()
    fnox.write_text(FAKE_FNOX, encoding="utf-8")
    fnox.chmod(0o755)
    (tmp_path / "app.py").write_text(REFRESH_APP, encoding="utf-8")
    return _App(tmp_path)


needs_posix = pytest.mark.skipif(os.name != "posix", reason="a PTY and a shell script")


@needs_posix
def test_on_a_terminal_each_running_fetch_has_a_live_row_and_then_a_result(app: _App) -> None:
    exit_code, terminal = app.on_terminal("API_KEY BAD DB_KEY")

    assert exit_code == 1
    before, _, left = terminal.rpartition(ERASE_LINE)
    for key in ("API_KEY", "BAD    ", "DB_KEY "):
        row = f"{key}  $ fnox get {key.strip()}"
        assert any(f"{mark} {row}" in strip_ansi(before) for mark in SPINNER)
    assert "refreshed" not in before
    rows = [re.sub(r"  TIME$", "", line) for line in _lines(left) if line[:1] in "+x\u2713\u2717"]
    assert f"{MARKS.ok} API_KEY  refreshed" in rows
    assert f"{MARKS.fail} BAD      failed" in rows
    assert f"{MARKS.ok} DB_KEY   refreshed" in rows
    assert terminal.rindex(SHOW_CURSOR) > terminal.rindex(HIDE_CURSOR)
    assert app.log()[-6:-3] == [line for line in app.log() if line.startswith("start")]
    assert app.saved() == 2
    assert VALUE not in terminal
    assert "fake-fnox-text" not in terminal


@needs_posix
@pytest.mark.parametrize("slow_config_files", [False, True])
def test_ctrl_c_on_a_terminal_ends_every_child_and_saves_nothing(
    app: _App, slow_config_files: bool
) -> None:
    # slow, Ctrl-C ends the first child of each fetch, which then starts its second
    if slow_config_files:
        (app.folder / "slow").touch()

    exit_code, terminal = app.on_terminal(
        "KEY_A KEY_B KEY_C", interrupt_at="fnox get KEY_C", seconds="60"
    )

    assert exit_code == 130
    assert _lines(terminal.rpartition(SHOW_CURSOR)[2])[-3:] == [
        f"{MARKS.fail} KEY_{name}  interrupted  TIME" for name in "ABC"
    ]
    assert app.running_children() == []
    assert not any(line.startswith("end") for line in app.log())
    assert app.saved() == 0


@needs_posix
def test_in_a_pipe_every_row_is_whole_and_nothing_moves(app: _App) -> None:
    with app.start("API_KEY DB_KEY", subprocess.PIPE) as bake:
        stdout, stderr = bake.communicate(timeout=30)

    assert (bake.returncode, stdout) == (0, b"")
    assert b"\x1b" not in stderr
    assert b"\r" not in stderr
    assert _lines(stderr.decode()) == [
        f"{MARKS.start} API_KEY  $ fnox get API_KEY",
        f"{MARKS.ok} API_KEY  refreshed  TIME",
        f"{MARKS.start} DB_KEY   $ fnox get DB_KEY",
        f"{MARKS.ok} DB_KEY   refreshed  TIME",
        "",
        f"{MARKS.ok} refresh  2 refreshed  TIME",
    ]
