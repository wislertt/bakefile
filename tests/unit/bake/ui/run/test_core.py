import ast
import contextvars
import io
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from bake.ui import open_lines
from bake.ui.run import core, output, stopping, workers
from bake.ui.run.core import Command, execute
from bake.ui.run.output import Keep
from bake.ui.run.stopping import shared_asks
from tests.unit.bake.ui.run.time_out import time_out_once
from tests.utils.core import Heard, helper, running, sh
from tests.utils.interrupt import wait_until

if sys.platform == "win32":
    pytest.skip("the commands here need a POSIX shell", allow_module_level=True)

from tests.utils.terminal import on_a_terminal, on_an_unread_terminal

pytestmark = pytest.mark.usefixtures("default_sigint")

CORE = open_lines, stopping, output, core, workers
CORE_FILES = [Path(module.__file__) for module in CORE]


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda path: path.stem)
def test_a_core_file_imports_only_the_standard_library(path: Path) -> None:
    allowed = {*sys.stdlib_module_names, *(module.__name__ for module in CORE)}
    imported = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            imported.add(node.module or "")
    assert imported
    assert {
        name for name in imported if name not in allowed and name.split(".")[0] not in allowed
    } == set()


def test_a_plain_command_writes_to_the_programs_own_output(
    capfd: pytest.CaptureFixture[str],
) -> None:
    print("before", flush=False)
    end = execute(sh("echo out; echo err >&2; exit 3", show=True), Heard())

    assert (end.code, end.stdout, end.stderr) == (3, None, None)
    assert capfd.readouterr() == ("before\nout\n", "err\n")


def test_a_window_opens_below_what_the_program_printed(
    capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Window(Heard):
        def starting(self) -> None:
            os.write(1, b"window\n")

    # pytest's own stdout keeps nothing back
    with open(1, "w", encoding="utf-8", closefd=False) as stdout, monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stdout)
        print("before", flush=False)
        execute(sh("true"), Window())

    assert capfd.readouterr().out == "before\nwindow\n"


def test_a_hidden_command_shows_nothing(capfd: pytest.CaptureFixture[str]) -> None:
    assert execute(sh("echo out; echo err >&2"), Heard()).code == 0
    assert capfd.readouterr() == ("", "")


def test_a_capture_keeps_every_byte() -> None:
    end = execute(sh("printf 'a\\0\\377b'; printf err >&2", keep=Keep.ALL), Heard())

    assert (end.stdout, end.stderr) == (b"a\0\xffb", b"err")


def test_a_shown_capture_is_relayed_and_kept(capfd: pytest.CaptureFixture[str]) -> None:
    end = execute(sh("echo err >&2; sleep 0.1; printf out", keep=Keep.ALL, show=True), Heard())

    assert (end.stdout, end.stderr, end.open_line) == (b"out", b"err\n", True)
    assert capfd.readouterr() == ("out", "err\n")


def test_a_large_capture_and_input_do_not_block_each_other() -> None:
    data = os.urandom(3_000_000)
    end = execute(Command(["cat"], "cat", input=data, show=False, keep=Keep.ALL), Heard())

    assert end.stdout == data


def test_a_command_that_reads_no_input_ends_normally() -> None:
    command = Command(["true"], "true", input=b"x" * 3_000_000, show=False)

    assert execute(command, Heard()).code == 0


def test_a_tail_holds_the_last_fifty_lines_and_little_more() -> None:
    end = execute(sh("seq 1 400000", keep=Keep.TAIL), Heard())

    assert end.stdout is not None
    lines = end.stdout.splitlines()
    assert lines[-50:] == [b"%d" % n for n in range(399_951, 400_001)]
    assert len(end.stdout) < 200_000


def test_a_tail_without_line_breaks_stays_near_a_mebibyte() -> None:
    end = execute(sh("head -c 5000000 /dev/zero", keep=Keep.TAIL), Heard())

    assert end.stdout is not None
    assert 1 << 20 <= len(end.stdout) <= (1 << 20) + 65536


def test_a_display_is_told_each_event_in_order() -> None:
    heard = Heard(wants_lines=True)
    end = execute(sh("echo a; printf b"), heard)

    assert heard.told == ["starting", "started", "line", "line", "ended"]
    assert heard.lines == [b"a", b"b"]
    assert heard.pid > 0
    assert heard.end == end


def test_merged_output_keeps_its_order() -> None:
    heard = Heard(wants_lines=True)
    execute(sh("echo 1; echo 2 >&2; echo 3", merged=True), heard)

    assert heard.lines == [b"1", b"2", b"3"]


def test_the_display_sees_the_callers_context_variables() -> None:
    colour = contextvars.ContextVar("colour", default="none")
    seen = []

    class Sees(Heard):
        def starting(self) -> None:
            seen.append(colour.get())

        def line(self, raw: bytes) -> None:
            seen.append(colour.get())
            _ = raw

    colour.set("red")
    execute(sh("echo a"), Sees(wants_lines=True))

    assert seen == ["red", "red"]


@pytest.mark.parametrize("event", ["starting", "started", "line", "ended"])
@pytest.mark.parametrize(("error", "is_logged"), [(KeyError, True), (BrokenPipeError, False)])
def test_a_display_that_raises_changes_no_result(
    event: str, error: type[Exception], is_logged: bool, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*_: object) -> None:
        raise error("secret")

    heard = Heard(wants_lines=True)
    setattr(heard, event, fail)
    end = execute(sh("seq 1 20000", keep=Keep.ALL), heard)

    assert end.stdout == b"".join(b"%d\n" % n for n in range(1, 20_001))
    assert (error.__name__ in caplog.text) == is_logged
    assert "secret" not in caplog.text


def test_nothing_of_a_run_is_left_when_it_returns() -> None:
    before = threading.active_count(), signal.getsignal(signal.SIGINT)
    for _ in range(20):
        execute(sh("echo a", keep=Keep.ALL), Heard())
        assert (threading.active_count(), signal.getsignal(signal.SIGINT)) == before


def test_the_thread_that_starts_the_runner_has_ended_too(monkeypatch: pytest.MonkeyPatch) -> None:
    start, ended = threading.Thread.start, []

    def start_slowly(thread: threading.Thread) -> None:
        start(thread)
        time.sleep(0.3)
        ended.append(thread.name)

    monkeypatch.setattr(threading.Thread, "start", start_slowly)
    execute(sh("true"), Heard())

    assert ended == ["bake-run"]


def test_a_timeout_stops_the_command_and_holds_what_a_capture_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    heard, said = Heard(), tmp_path / "said"
    text = f"echo a; touch {said}; sleep 60"
    timeout = time_out_once(said.exists, monkeypatch)
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        execute(sh(text, keep=Keep.ALL, timeout=timeout), heard)

    assert (raised.value.cmd, raised.value.output) == (text, b"a\n")
    assert heard.end is not None
    assert heard.end.code == -signal.SIGINT
    assert isinstance(heard.end.error, subprocess.TimeoutExpired)


def test_a_ctrl_c_stops_the_command_and_raises() -> None:
    class Interrupts(Heard):
        def started(self, pid: int) -> None:
            super().started(pid)
            os.kill(os.getpid(), signal.SIGINT)

    heard = Interrupts()
    with pytest.raises(KeyboardInterrupt):
        execute(sh("sleep 60"), heard)

    assert heard.end is not None
    assert heard.end.code == -signal.SIGINT


def test_a_ctrl_c_while_the_programs_output_is_flushed_starts_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Interrupts(io.StringIO):
        def flush(self) -> None:
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(0.2)

    heard = Heard()
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(sys, "stdout", Interrupts())
        execute(sh("true", show=True), heard)

    assert heard.end is not None
    assert heard.end.code is None


def test_a_ctrl_c_before_the_start_starts_nothing(tmp_path: Path) -> None:
    class Interrupts(Heard):
        def starting(self) -> None:
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(0.2)

    heard = Interrupts()
    with pytest.raises(KeyboardInterrupt):
        execute(sh(f"touch {tmp_path}/ran"), heard)

    assert heard.end is not None
    assert heard.end.code is None
    assert not (tmp_path / "ran").exists()


def test_an_exception_of_another_handler_stops_the_command_and_is_raised() -> None:
    def ring(*_: object) -> None:
        raise ZeroDivisionError

    before = signal.signal(signal.SIGALRM, ring)
    heard = Heard()
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.2)
        with pytest.raises(ZeroDivisionError):
            execute(sh("sleep 60"), heard)
    finally:
        signal.signal(signal.SIGALRM, before)

    assert heard.end is not None
    assert heard.end.code == -signal.SIGINT


def test_a_command_without_a_thread_starts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_: object) -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", refuse)
    heard = Heard()
    with pytest.raises(RuntimeError, match="new thread"):
        execute(sh("true"), heard)

    assert heard.told == []


def test_a_capture_without_a_thread_for_its_output_is_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_: object) -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(output.Reader, "start", refuse)
    heard = Heard()
    with pytest.raises(RuntimeError, match="new thread"):
        # no shell: the one of Ubuntu 26.04 loses a SIGINT that comes as it starts
        execute(Command(["sleep", "60"], "sleep", keep=Keep.ALL), heard)

    assert heard.end is not None
    assert heard.end.code == -signal.SIGINT


def test_a_reader_that_dies_is_the_runs_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise MemoryError

    monkeypatch.setattr(output, "write_all", fail)
    with pytest.raises(RuntimeError, match="could not be read: MemoryError"):
        execute(sh("echo a; sleep 60", keep=Keep.ALL, show=True), Heard())


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_fault_inside_the_run_is_never_taken_for_a_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(_: object) -> None:
        raise MemoryError

    monkeypatch.setattr(output.Reader, "finish", fail)
    with pytest.raises(RuntimeError, match="true ended without a result"):
        execute(sh("true", keep=Keep.ALL), Heard())


def test_a_start_that_fails_raises_the_systems_error() -> None:
    heard = Heard()
    with pytest.raises(FileNotFoundError) as raised:
        execute(Command(["no-such-program"], "no-such-program"), heard)

    assert raised.value.filename == "no-such-program"
    assert heard.told == ["starting", "ended"]


@pytest.mark.parametrize(
    ("argv", "error"),
    [(["no-such-program", "secret"], FileNotFoundError), (["true", "secret\0"], ValueError)],
)
def test_a_start_error_under_another_name_holds_no_command(
    argv: list[str], error: type[Exception]
) -> None:
    heard = Heard()
    command = Command(argv, "login ***", env={"TOKEN": "secret"})
    with pytest.raises(error) as raised:
        execute(command, heard)

    assert "login ***" in str(raised.value)
    assert "secret" not in str(raised.value)
    assert raised.value.__context__ is None
    assert raised.value.__cause__ is None
    frames = {frame.name for frame in traceback.extract_tb(raised.value.__traceback__)}
    assert frames == {"test_a_start_error_under_another_name_holds_no_command", "execute"}


@pytest.mark.parametrize("wants_lines", [False, True])
@pytest.mark.slow
def test_a_capture_waits_for_a_helper_that_holds_the_output(wants_lines: bool) -> None:
    script = helper("import time; time.sleep(1.3); print('late')")
    end = execute(sh(script, keep=Keep.ALL), Heard(wants_lines=wants_lines))

    assert end.stdout == b"late\n"


@pytest.mark.parametrize("keep", [Keep.NOTHING, Keep.TAIL])
def test_a_helper_that_holds_the_output_is_not_waited_for_otherwise(keep: Keep) -> None:
    script = helper("import time; time.sleep(20); print('late')")
    heard = Heard(wants_lines=True)
    began = time.monotonic()
    execute(sh(f"echo a; {script}; printf b", keep=keep), heard)

    assert time.monotonic() - began < 10
    assert heard.lines == [b"a", b"b"]


@pytest.mark.parametrize("looks_past_limit", [False, True])
def test_a_reader_held_up_right_after_its_read_has_not_settled(
    looks_past_limit: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    has_read, go_on = threading.Event(), threading.Event()
    read = os.read
    out, into = os.pipe()

    def held_up_read(fd: int, size: int) -> bytes:
        data = read(fd, size)
        if fd == out:
            has_read.set()
            go_on.wait(10)
        return data

    monkeypatch.setattr(output.os, "read", held_up_read)
    lines: list[bytes] = []
    reader = output.Reader(os.fdopen(out, "rb", 0), Keep.NOTHING, None, lines.append)
    ended_at = time.monotonic() - (output.SETTLE_LIMIT if looks_past_limit else 0)
    reader.start()
    try:
        os.write(into, b"last\n")
        assert has_read.wait(5)
        reader.has_settled(ended_at)
        time.sleep(output.QUIET_AFTER * 2)
        assert not reader.has_settled(ended_at)
        go_on.set()
        assert wait_until(lambda: reader.has_settled(ended_at))
        assert lines == [b"last"]
    finally:
        go_on.set()
        os.close(into)
        reader.join(5)


def test_a_long_output_without_a_line_break_costs_little() -> None:
    heard = Heard(wants_lines=True)
    began = time.process_time()
    execute(sh("head -c 48000000 /dev/zero; echo; printf end"), heard)

    # 3 s and more when every read copies all that came before
    assert time.process_time() - began < 1.5
    assert [len(line) for line in heard.lines] == [48_000_000, 3]


class Slow(Heard):
    def line(self, raw: bytes) -> None:
        super().line(raw)
        time.sleep(0.001)


@pytest.mark.parametrize("later", ["time.sleep(9)", "os.write(1, b'late' * 9); time.sleep(9)"])
@pytest.mark.slow
def test_a_slow_display_gets_every_line_of_a_command_that_leaves_a_helper(later: str) -> None:
    script = helper(f"import signal, time; signal.alarm(8); time.sleep(1); {later}")
    heard = Slow(wants_lines=True)
    execute(sh(f"{script}; seq 1 1000; sleep 0.2; seq 1001 2000"), heard)

    assert heard.lines[:2000] == [b"%d" % number for number in range(1, 2001)]


@pytest.mark.slow
def test_a_helper_that_never_stops_writing_costs_one_second_and_changes_no_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # a busy computer can hold the helper up for longer than the real limit
    monkeypatch.setattr(output, "QUIET_AFTER", 0.5)
    script = helper(
        "import signal, time; signal.alarm(3);"
        " exec('while True: print(1, flush=True); time.sleep(0.002)')"
    )

    def seconds() -> float:
        heard = Heard(wants_lines=True)
        end = execute(sh(script, keep=Keep.TAIL), heard)
        kept, lines = end.stdout, len(heard.lines)
        time.sleep(0.2)

        assert end.seconds >= 1
        assert end.stdout == kept
        assert len(heard.lines) == lines
        assert heard.told[-1] == "ended"
        return end.seconds

    # a busy computer only makes it later
    assert any(seconds() < 1.8 for _ in range(3))


@pytest.mark.slow
def test_a_group_seen_gone_is_never_signalled_again(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    kill = os.killpg

    def killpg(group: int, number: int) -> None:
        sent.append("gone")
        kill(group, number)
        sent[-1] = "there"

    monkeypatch.setattr(os, "killpg", killpg)
    script = helper("import time; time.sleep(2)")
    with pytest.raises(subprocess.TimeoutExpired):
        execute(sh(script, keep=Keep.ALL, timeout=0.6), Heard())

    assert sent[-1] == "gone"
    assert sent.count("gone") == 1


@pytest.mark.slow
def test_a_helper_of_the_group_that_holds_a_capture_is_stopped_by_the_timeout() -> None:
    heard = Heard()
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        execute(sh("(trap '' INT; sleep 60; echo no) & echo a", keep=Keep.ALL, timeout=1), heard)

    assert raised.value.output == b"a\n"
    assert heard.end is not None
    # the SIGTERM comes at 4.5 s, the kill at 6 s
    assert 4.4 < heard.end.seconds < 5.7


def test_an_unreadable_old_handler_does_not_hang_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    real = signal.getsignal
    monkeypatch.setattr(signal, "getsignal", lambda n: None if n == signal.SIGINT else real(n))

    assert execute(sh("true"), Heard()).code == 0


def test_a_closed_stdout_does_not_stop_a_plain_command(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stdout", closed)
    monkeypatch.setattr(sys, "stderr", None)

    assert execute(sh("true", show=True), Heard()).code == 0


def test_a_pipe_that_is_full_for_a_moment_gets_the_whole_output() -> None:
    read, write = os.pipe()
    os.set_blocking(write, False)
    data = bytes(range(256)) * 1024
    with ThreadPoolExecutor(1) as others, os.fdopen(read, "rb") as reader:
        writing = others.submit(output.write_all, write, data)
        time.sleep(0.05)
        got = reader.read(len(data))
        writing.result()
        os.close(write)

    assert got == data


# Windows cannot look into a pipe: a read that waits is taken to have found it empty
def test_on_windows_a_reader_settles_while_a_helper_holds_its_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    read, write = os.pipe()
    reader = output.Reader(os.fdopen(read, "rb"), Keep.TAIL)
    reader.start()
    try:
        os.write(write, b"a\n")
        ended_at = time.monotonic()
        assert not reader.has_settled(ended_at)
        assert wait_until(lambda: reader.has_settled(ended_at - output.SETTLE_LIMIT))
        assert reader.finish() == b"a\n"
    finally:
        os.close(write)
        reader.join(5)


def test_a_screen_that_takes_nothing_more_does_not_cut_a_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read, write = os.pipe()
    os.close(read)
    real = output.write_all
    monkeypatch.setattr(output, "write_all", lambda _, data, is_over: real(write, data, is_over))
    end = execute(sh("seq 1 50000", keep=Keep.ALL, show=True), Heard())
    os.close(write)

    assert end.stdout is not None
    assert end.stdout.endswith(b"50000\n")


def test_an_unseen_ctrl_c_that_ends_an_interactive_command_on_windows_is_an_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class EndedByCtrlC(subprocess.Popen[bytes]):
        def wait(self, timeout: float | None = None) -> int:
            super().wait(timeout)
            self.returncode = 0xC000013A
            return self.returncode

    monkeypatch.setattr(subprocess, "Popen", EndedByCtrlC)

    command = Command(["/bin/sh", "-c", ":"], ":", own_session=False)
    with ThreadPoolExecutor(1) as others, pytest.raises(KeyboardInterrupt):
        others.submit(execute, command, Heard()).result()


@pytest.mark.parametrize("code", [130, "kill -INT $$"])
def test_an_interactive_command_that_ends_as_by_a_ctrl_c_raises_only_where_none_can_be_seen(
    code: int | str,
) -> None:
    text = code if isinstance(code, str) else f"exit {code}"
    command = Command(["/bin/sh", "-c", text], text, own_session=False)

    assert execute(command, Heard()).code in core.CTRL_C_CODES
    with ThreadPoolExecutor(1) as others, pytest.raises(KeyboardInterrupt):
        others.submit(execute, command, Heard()).result()


def test_an_interactive_command_outlives_a_ctrl_c_and_then_raises(tmp_path: Path) -> None:
    class Interrupts(Heard):
        def started(self, pid: int) -> None:
            super().started(pid)
            # one that comes sooner is repeated to the command
            wait_until(lambda: not stopping.recorder.starts)
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(0.2)
            go.touch()

    heard, go = Interrupts(), tmp_path / "go"
    text = f"until [ -e {go} ]; do sleep 0.05; done; touch {tmp_path}/ran"
    with pytest.raises(KeyboardInterrupt):
        execute(Command(["/bin/sh", "-c", text], text, own_session=False), heard)

    assert (tmp_path / "ran").exists()
    assert heard.end is not None
    assert heard.end.code == 0


class ShowsSlowly(Heard):
    def __init__(self) -> None:
        super().__init__()
        self.shown: list[int] = []

    def ended(self, end: core.End) -> None:
        super().ended(end)
        for number in range(20):
            time.sleep(0.05)
            self.shown.append(number)


def test_a_slow_display_shows_everything_before_a_timeout_is_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(core, "SLOW_DISPLAY_LIMIT", 0.1)
    display = ShowsSlowly()
    with pytest.raises(subprocess.TimeoutExpired):
        execute(Command(["sleep", "60"], "sleep", timeout=0.1), display)

    assert display.shown == list(range(20))


def test_a_caller_held_up_as_it_reads_the_clock_still_waits_for_a_slow_display(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = tmp_path / "said"
    timeout = time_out_once(said.exists, monkeypatch)
    read_clock = core.time.monotonic
    display = ShowsSlowly()

    def held_up() -> float:
        now = read_clock()
        if threading.current_thread() is threading.main_thread():
            wait_until(lambda: "ended" in display.told)
        return now

    monkeypatch.setattr(core, "time", SimpleNamespace(monotonic=held_up))
    with pytest.raises(subprocess.TimeoutExpired):
        execute(sh(f"touch {said}; exec sleep 60", timeout=timeout), display)

    assert display.shown == list(range(20))


class Blocks(Heard):
    # until the test ends, in nothing that `stuck_for` sees
    def __init__(self) -> None:
        super().__init__()
        self.released = threading.Event()

    def ended(self, end: core.End) -> None:
        super().ended(end)
        self.released.wait(20)


@pytest.mark.slow
def test_a_display_stuck_in_a_write_is_left_a_second_after_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Writes(Heard):
        def ended(self, end: core.End) -> None:
            super().ended(end)
            output.unlocked(screen).write("x" * 1_000_000)

    read, write = os.pipe()
    with open(write, "w", encoding="utf-8") as screen:
        monkeypatch.setattr(sys, "__stderr__", screen)
        began = time.monotonic()
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                execute(Command(["sleep", "60"], "sleep", timeout=0.1), Writes())
            assert 1 < time.monotonic() - began < 5
        finally:
            # the stuck write fails now
            os.close(read)
            wait_until(lambda: output.stuck_for() < 0.1)


@pytest.mark.slow
@pytest.mark.parametrize("options", ["", ", capture_output=True, stream=True", ", collapse=True"])
def test_a_run_on_a_frozen_terminal_is_left_soon_after_a_timeout(
    options: str, tmp_path: Path
) -> None:
    took = tmp_path / "took"
    script = f"""
import os, subprocess, time
from bake.ui import run
began = time.monotonic()
try:
    run("yes abcdefgh", timeout=0.5{options})
except subprocess.TimeoutExpired:
    with open({str(took)!r} + ".new", "w") as file:
        file.write(str(time.monotonic() - began))
    os.rename({str(took)!r} + ".new", {str(took)!r})
"""
    with on_an_unread_terminal(script):
        assert wait_until(took.exists)
    assert float(took.read_text()) < 6


def test_a_killed_command_gets_its_terminal_reset_and_leaves_no_write_on_record() -> None:
    script = """
import sys
from bake.ui import run
from bake.ui.run.output import stuck_for
# no echo: a result row after the reset would clear the record too
run("kill -KILL $$", check=False, echo=False)
sys.exit(7 if stuck_for() > 0 else 0)
"""
    with on_a_terminal(script) as terminal:
        assert terminal.program.wait(timeout=30) == 0
        assert wait_until(lambda: output.SHOW_CURSOR_AND_RESET_COLOUR in terminal.screen, timeout=5)


def test_a_display_that_blocks_unseen_is_left_at_the_last_limit_after_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(core, "SLOW_DISPLAY_LIMIT", 0.1)
    monkeypatch.setattr(core, "LEAVE_AFTER", 1)
    display = Blocks()
    began = time.monotonic()
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            execute(Command(["sleep", "60"], "sleep", timeout=0.1), display)
        assert 1 < time.monotonic() - began < 5
    finally:
        display.released.set()


@pytest.mark.parametrize("timeout", [None, 60])
def test_a_display_that_blocks_unseen_is_left_at_the_last_limit_after_a_read_failure(
    timeout: float | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise MemoryError

    monkeypatch.setattr(output, "write_all", fail)
    monkeypatch.setattr(core, "SLOW_DISPLAY_LIMIT", 0.1)
    monkeypatch.setattr(core, "LEAVE_AFTER", 1)
    display = Blocks()
    began = time.monotonic()
    try:
        with pytest.raises(RuntimeError, match="could not be read: MemoryError"):
            execute(sh("echo a; sleep 60", keep=Keep.ALL, show=True, timeout=timeout), display)
        assert 1 < time.monotonic() - began < 5
    finally:
        display.released.set()


def test_a_ctrl_c_ends_the_wait_for_a_display_after_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(core, "SLOW_DISPLAY_LIMIT", 0.1)
    sent_at = 0.0

    class Interrupts(Blocks):
        def ended(self, end: core.End) -> None:
            nonlocal sent_at
            # the wait is past its first limit by then
            time.sleep(0.5)
            sent_at = time.monotonic()
            os.kill(os.getpid(), signal.SIGINT)
            super().ended(end)

    display = Interrupts()
    try:
        with pytest.raises(KeyboardInterrupt):
            execute(Command(["sleep", "60"], "sleep", timeout=0.1), display)
        assert time.monotonic() - sent_at < 1
    finally:
        display.released.set()


def test_a_command_stuck_behind_its_display_is_killed_at_the_last_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(core, "LEAVE_AFTER", 0.2)
    released = threading.Event()
    mark = f"stuck{os.getpid()}x"

    class Blocks(Heard):
        def started(self, pid: int) -> None:
            super().started(pid)
            released.wait(20)

    heard = Blocks()
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            execute(sh(f"sleep 60; : {mark}", timeout=0.1), heard)
        assert heard.told == ["starting", "started"]
        assert wait_until(lambda: running(mark) == [])
    finally:
        released.set()


@pytest.mark.slow
def test_off_the_main_thread_the_sigterm_comes_before_an_outer_programs_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(stopping, "UNSEEN_TERM_AT", 0.2)
    heard = Heard()
    command = sh("trap '' INT; while :; do sleep 0.05; done", timeout=1)
    with ThreadPoolExecutor(1) as others, pytest.raises(subprocess.TimeoutExpired):
        others.submit(execute, command, heard).result()

    assert heard.end is not None
    assert heard.end.code == -signal.SIGTERM
    assert heard.end.seconds < stopping.TERM_AT


def test_no_shared_asks_are_left_behind() -> None:
    execute(sh("true"), Heard())
    assert shared_asks.get() is None


def test_a_command_in_a_daemon_thread_does_not_outlive_the_program(tmp_path: Path) -> None:
    mark = f"daemon{os.getpid()}x"
    up = tmp_path / "up"
    script = f"""
import threading, time
from pathlib import Path
from bake import run
command = "touch {up}; sleep 30; : {mark}"
threading.Thread(target=run, args=(command,), kwargs={{"echo": False}}, daemon=True).start()
while not Path({str(up)!r}).exists():
    time.sleep(0.01)
"""
    ended = subprocess.run([sys.executable, "-c", script], check=False, timeout=20)

    assert ended.returncode == 0
    assert running(mark) == []


def test_a_capture_is_whole_in_a_program_that_closed_its_output(tmp_path: Path) -> None:
    kept = tmp_path / "kept"
    script = f"""
import os
from pathlib import Path
from bake import run
os.close(1)
os.close(2)
result = run("echo a; echo b >&2", capture_output=True, stream=True, echo=False)
Path({str(kept)!r}).write_text(result.stdout + result.stderr)
"""
    subprocess.run([sys.executable, "-c", script], check=False, timeout=20)

    assert kept.read_text() == "a\nb\n"


def test_a_ctrl_c_as_a_command_is_cleaned_up_is_not_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    clean_up = subprocess.Popen.__del__
    command = sh(": cleaned up")

    # Python drops what is raised in here
    def interrupted(proc: subprocess.Popen[bytes]) -> None:
        # another test's leftover can be collected at any moment
        if getattr(proc, "args", None) == command.argv:
            monkeypatch.undo()
            os.kill(os.getpid(), signal.SIGINT)
        clean_up(proc)

    monkeypatch.setattr(subprocess.Popen, "__del__", interrupted)

    with pytest.raises(KeyboardInterrupt):
        execute(command, Heard())
