import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import keyring
import pytest

from bake._typer_compat import Abort
from bake.ui import console
from bake.ui.look import MARKS
from bake.ui.run import run
from bake.ui.run.step import current_step
from bake.ui.run.step_batch import StepBatch
from bake.utils.settings import bake_settings
from bakelib.refreshable_cache import CallableFetchFn, FnoxFetchFn, NullFetchFn, SecretError
from bakelib.refreshable_cache.fnox import DeclaredFnoxFetchFn
from tests.unit.bakelib.bakebooks.secret.test_secret_refresh import (
    ERASE_LINE,
    KEPT_ROW,
    NOT_STORED_ROW,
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
from tests.utils.interrupt import wait_until

KEYS = tuple(f"KEY_{number}" for number in range(8))
BAD_KEYS = ("BAD_0", "BAD_1")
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


@pytest.mark.parametrize(
    ("error", "reasons"),
    [
        (SecretError("the seed store is locked"), ["the seed store is locked"] * 2),
        (
            SystemExit(0),
            [f"Could not fetch '{key}': its fetch function raised SystemExit" for key in BAD_KEYS],
        ),
    ],
)
def test_a_failed_seed_read_fails_each_key_that_uses_it_and_is_not_repeated(
    events: _Events, error: BaseException, reasons: list[str]
) -> None:
    def refuse() -> dict[str, str | None]:
        events.add("seeds")
        raise error

    bad = [DeclaredFnoxFetchFn(key, refuse) for key in BAD_KEYS]
    result = _refresh(_book(FnoxFetchFn("KEY_0"), *bad))

    assert result.exit_code == 1
    assert events.names().count("seeds") == 1
    assert events.names().count("fetch") == 1
    lines = _lines(result.stderr)
    for key, reason in zip(BAD_KEYS, reasons, strict=True):
        assert f"{MARKS.start} {key}  $ fnox get {key}" in lines
        failed = lines.index(f"{MARKS.fail} {key}  failed  TIME")
        assert lines[failed + 1] == f"  {MARKS.gutter} {reason}"


def test_an_abort_while_reading_the_seeds_stops_the_refresh(events: _Events) -> None:
    def abort() -> dict[str, str | None]:
        raise Abort

    result = _refresh(_book(FnoxFetchFn("KEY_0"), DeclaredFnoxFetchFn("KEY_1", abort)))

    assert result.exit_code != 0
    assert events.names() == []
    rows = [line for line in _lines(result.stderr) if line.startswith(MARKS.fail)]
    assert rows == [
        *(f"{MARKS.fail} KEY_{number}  interrupted  TIME" for number in range(2)),
        f"{MARKS.fail} refresh  2 interrupted, nothing saved  TIME",
    ]


def test_each_running_fetch_has_a_live_row_and_then_a_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = _live_terminal(monkeypatch)
    keys = ("API_KEY", "BAD", "DB_KEY")
    fnox = FakeFnox(remote={"API_KEY": VALUE, "DB_KEY": VALUE})

    def spins(key: str) -> bool:
        row = f"{key:<7}  $ fnox get {key}"
        return any(f"{mark} {row}" in strip_ansi(shown.getvalue()) for mark in SPINNER)

    def fetch(argv: list[str], **kwargs: Any) -> Any:
        if "get" in argv:
            assert wait_until(lambda: all(map(spins, keys)))
        return fnox(argv, **kwargs)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fetch)

    assert _refresh(_book(*map(FnoxFetchFn, keys))).exit_code == 1

    before, _, left = shown.getvalue().rpartition(ERASE_LINE)
    assert "refreshed" not in before
    rows = _lines(left)
    assert f"{MARKS.ok} API_KEY  refreshed  TIME" in rows
    assert f"{MARKS.fail} BAD      failed  TIME" in rows
    assert f"{MARKS.ok} DB_KEY   refreshed  TIME" in rows


@pytest.mark.usefixtures("default_sigint")
def test_ctrl_c_while_fetching_saves_nothing_and_marks_every_key(
    monkeypatch: pytest.MonkeyPatch, events: _Events
) -> None:
    shown = _live_terminal(monkeypatch)

    def check(key: str) -> Callable[[], None]:
        def refuse_bad() -> None:
            if key == "BAD":
                raise SecretError("the store is locked")

        return refuse_bad

    def fetch(argv: list[str], **_: Any) -> Any:
        if "get" not in argv:
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[-1] == "KEY_0":
            return subprocess.CompletedProcess(argv, 0, VALUE, "")
        signal.raise_signal(signal.SIGINT)
        # only the kill on Ctrl-C ends this child in time
        sleep = [sys.executable, "-c", "import time; time.sleep(20)"]
        return run(sleep, stream=False, capture_output=True, check=False, echo=False)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fetch)
    book = _book(*map(FnoxFetchFn, ("KEY_0", "BAD", "KEY_1")), NullFetchFn("TYPED"))
    for key in ("KEY_0", "BAD", "KEY_1"):
        monkeypatch.setattr(book.vault().get_cache(key), "check_refresh", check(key))
    book.vault().set("TYPED", VALUE)
    events.seen.clear()
    result = _refresh(book)

    assert result.exit_code == 130
    assert "save" not in events.names()
    assert _lines(shown.getvalue().rpartition(SHOW_CURSOR)[2])[-7:] == [
        f"{MARKS.fail} KEY_0  interrupted  TIME",
        f"{MARKS.fail} BAD    failed",
        f"  {MARKS.gutter} the store is locked",
        f"{MARKS.fail} KEY_1  interrupted  TIME",
        f"{MARKS.warn} TYPED  {KEPT_ROW}",
        "",
        f"{MARKS.fail} refresh  1 kept, 1 failed, 2 interrupted, nothing saved  TIME",
    ]


@pytest.mark.usefixtures("events", "default_sigint")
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

    result = _refresh(_book(*map(FnoxFetchFn, KEYS[:3]), NullFetchFn("TYPED")))

    assert result.exit_code == 130
    assert len(saved) == 1
    assert [line for line in _lines(result.stderr) if not line.startswith(MARKS.start)] == [
        f"{MARKS.ok} KEY_0  refreshed  TIME",
        f"{MARKS.fail} KEY_1  interrupted  TIME",
        f"{MARKS.fail} KEY_2  interrupted  TIME",
        f"{MARKS.skip} TYPED  {NOT_STORED_ROW}",
        f"  {MARKS.gutter} Run `bake secret set TYPED` to save a value.",
        "",
        f"{MARKS.fail} refresh  1 refreshed, 1 not refreshed, 2 interrupted, "
        "KEY_1 may have been saved  TIME",
    ]


@pytest.mark.usefixtures("events")
def test_ctrl_c_in_a_later_fetch_tells_only_what_was_saved() -> None:
    def stop() -> str:
        raise KeyboardInterrupt

    result = _refresh(_book(FnoxFetchFn("KEY_0"), CallableFetchFn("ASKS", fetch=stop)))

    assert result.exit_code == 130
    assert _lines(result.stderr)[-1] == (f"{MARKS.fail} refresh  1 refreshed, 1 interrupted  TIME")


@pytest.mark.usefixtures("events", "default_sigint")
@pytest.mark.parametrize("stop_at", ["save", "fetch"])
def test_ctrl_c_on_a_parallel_step_ends_the_running_save_and_starts_no_other(
    monkeypatch: pytest.MonkeyPatch, stop_at: str
) -> None:
    reached, interrupted = threading.Event(), threading.Event()
    save = keyring.set_password
    saved: list[str] = []
    fetched: list[str] = []

    def wait_for_ctrl_c(at: str) -> None:
        if at == stop_at:
            reached.set()
            assert interrupted.wait(timeout=20)

    def set_password(service: str, username: str, password: str) -> None:
        wait_for_ctrl_c("save")
        save(service, username, password)
        saved.append(username)

    def fetch() -> str:
        fetched.append("ASKS")
        wait_for_ctrl_c("fetch")
        return VALUE

    monkeypatch.setattr(keyring, "set_password", set_password)
    book = _book(FnoxFetchFn("KEY_0"), CallableFetchFn("ASKS", fetch=fetch), FnoxFetchFn("KEY_1"))
    monkeypatch.setattr(type(book), "ctx", SimpleNamespace(dry_run=False))
    rows: list[str] = []
    ended_with: list[BaseException] = []

    def refresh() -> None:
        try:
            with batch.step("secrets"):
                step = current_step()
                assert step is not None
                assert step.window is not None
                rows_of_step = step.window.record
                try:
                    book.secret_refresh()
                finally:
                    rows.extend(_lines("\n".join(rows_of_step)))
        except BaseException as e:
            ended_with.append(e)
            raise

    def interrupt_the_batch() -> None:
        assert reached.wait(timeout=20)
        signal.raise_signal(signal.SIGINT)
        # the main thread notes the signal, late on a busy computer
        wait_until(lambda: batch.interrupted, timeout=10)
        interrupted.set()

    batch = StepBatch(["secrets"])
    threading.Thread(target=interrupt_the_batch, daemon=True).start()
    with pytest.raises(KeyboardInterrupt):
        batch.run([refresh], 1)

    assert [type(e) for e in ended_with] == [KeyboardInterrupt]
    assert saved == ["KEY_0"]
    assert fetched == ([] if stop_at == "save" else ["ASKS"])
    ended = [re.sub(r"  TIME$", "", row) for row in rows if row[:1] in (MARKS.ok, MARKS.fail)]
    assert ended == [
        f"{MARKS.ok} KEY_0  refreshed",
        f"{MARKS.fail} ASKS   interrupted",
        f"{MARKS.fail} KEY_1  interrupted",
        f"{MARKS.fail} refresh  1 refreshed, 2 interrupted",
    ]
    assert VALUE not in "".join(rows)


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
@pytest.mark.slow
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
    assert app.saved() == 2
    assert VALUE not in terminal
    assert "fake-fnox-text" not in terminal


@needs_posix
@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize("slow_config_files", [False, True])
@pytest.mark.slow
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
    assert _lines(terminal.rpartition(SHOW_CURSOR)[2])[-5:] == [
        *(f"{MARKS.fail} KEY_{name}  interrupted  TIME" for name in "ABC"),
        "",
        f"{MARKS.fail} refresh  3 interrupted, nothing saved  TIME",
    ]
    assert app.running_children() == []
    assert not any(line.startswith("end") for line in app.log())
    assert app.saved() == 0


@needs_posix
def test_a_refresh_on_a_real_pipe_writes_whole_rows_and_nothing_moves(
    app: _App, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", run)
    monkeypatch.setenv("PATH", f"{app.folder / 'bin'}{os.pathsep}{os.defpath}")
    monkeypatch.setenv("HOME", str(app.folder))
    monkeypatch.setenv("FAKE_SECONDS", "0.05")
    for name in ("FORCE_COLOR", "CLICOLOR_FORCE", "TTY_INTERACTIVE", "TTY_COMPATIBLE"):
        monkeypatch.delenv(name, raising=False)
    ours, theirs = os.pipe()
    with os.fdopen(ours, "rb") as pipe:
        with os.fdopen(theirs, "w", encoding="utf-8") as stderr:
            monkeypatch.setattr(console, "err", console.Console(file=stderr))
            result = _refresh(_book(FnoxFetchFn("API_KEY"), FnoxFetchFn("DB_KEY")))
        shown = pipe.read()

    assert (result.exit_code, result.output) == (0, "")
    assert len([line for line in app.log() if line.startswith("end")]) == 2
    _assert_whole_rows(shown)


def _assert_whole_rows(stderr: bytes) -> None:
    assert b"\x1b" not in stderr
    assert b"\r" not in stderr
    assert _lines(stderr.decode()) == [
        f"{MARKS.start} API_KEY  $ fnox get API_KEY",
        f"{MARKS.start} DB_KEY   $ fnox get DB_KEY",
        f"{MARKS.ok} API_KEY  refreshed  TIME",
        f"{MARKS.ok} DB_KEY   refreshed  TIME",
        "",
        f"{MARKS.ok} refresh  2 refreshed  TIME",
    ]


@needs_posix
@pytest.mark.slow
def test_in_a_pipe_every_row_is_whole_and_nothing_moves(app: _App) -> None:
    with app.start("API_KEY DB_KEY", subprocess.PIPE) as bake:
        stdout, stderr = bake.communicate(timeout=30)

    assert (bake.returncode, stdout) == (0, b"")
    _assert_whole_rows(stderr)
