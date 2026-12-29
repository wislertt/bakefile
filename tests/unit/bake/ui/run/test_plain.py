import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import RunError, main, run
from bake.ui.run.window import Folded
from bake.utils.settings import bake_settings
from tests.utils.interrupt import wait_until

if sys.platform != "win32":
    import termios

    from tests.utils.terminal import on_a_terminal, on_an_unread_terminal

COLOR = ("FORCE_COLOR", "CLICOLOR_FORCE")
SAYS_COLOR = f"import os; print([os.environ.get(name) for name in {COLOR}])"
# a helper waits in here until the test makes the file, 20 s at most
UNTIL_GO = "for _ in $(seq 200); do [ ! -e go ] || break; sleep 0.1; done"


def _printed(capfd: pytest.CaptureFixture[str]) -> tuple[str, list[str]]:
    captured = capfd.readouterr()
    return captured.out, strip_ansi(captured.err).splitlines()


@pytest.fixture
def colorful(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("NO_COLOR", *COLOR):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(bake_settings, "bake_nested", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)


@pytest.mark.usefixtures("colorful")
def test_a_stdout_that_is_no_terminal_gets_no_forced_colour(
    capfd: pytest.CaptureFixture[str],
) -> None:
    run([sys.executable, "-c", SAYS_COLOR], echo=False)

    assert capfd.readouterr().out.splitlines() == ["[None, None]"]


@pytest.mark.usefixtures("colorful")
@pytest.mark.parametrize("where", ["terminal", "github_actions"])
def test_a_terminal_and_github_actions_keep_the_colour(
    where: str, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    if where == "terminal":
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    else:
        monkeypatch.setattr(bake_settings, "github_actions", True)

    run([sys.executable, "-c", SAYS_COLOR], echo=False)

    assert capfd.readouterr().out.splitlines() == ["['1', '1']"]


SHOWN_BY_BAKE = {
    "fold": "run(command, collapse=True, check=False)",
    "step": "with step('build', collapse=True): run(command)",
    "batch": "ParallelCliTaskRunner([CliTask('a', command), CliTask('b', 'true')]).run()",
}


# the program's stdout is a file: only a batch, whose output goes to stderr, keeps its colour
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.parametrize("no_color", ["", "1"])
@pytest.mark.parametrize("shown_by", SHOWN_BY_BAKE)
@pytest.mark.slow
def test_colour_is_forced_only_where_the_output_goes_to_a_terminal(
    shown_by: str, no_color: str
) -> None:
    script = (
        "import os, sys\n"
        f"for name in ('CI', 'GITHUB_ACTIONS', *{COLOR}): os.environ.pop(name, None)\n"
        f"os.environ['NO_COLOR'] = {no_color!r}\n"
        "os.environ['TERM'] = 'xterm-256color'\n"
        "sys.stdout = open(os.devnull, 'w')\n"
        "from bake.ui.run import CliTask, ParallelCliTaskRunner, run\n"
        "from bake.ui.run.step import step\n"
        "command = 'echo \"<$FORCE_COLOR$CLICOLOR_FORCE>\"; exit 3'\n"
        f"{SHOWN_BY_BAKE[shown_by]}\n"
    )
    with on_a_terminal(script) as terminal:
        terminal.program.wait(timeout=30)
        said = b"<11>" if shown_by == "batch" and not no_color else b"<>"
        assert wait_until(lambda: said in terminal.screen, timeout=5)


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell")
@pytest.mark.usefixtures("colorful")
@pytest.mark.parametrize("in_actions", [False, True])
def test_a_line_handler_gets_colour_in_github_actions(
    in_actions: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", in_actions)
    lines: list[str] = []
    main.run_lines([sys.executable, "-c", SAYS_COLOR], on_line=lines.append)

    assert lines == ["['1', '1']" if in_actions else "[None, None]"]


@pytest.mark.usefixtures("colorful")
@pytest.mark.parametrize("options", [{}, {"stream": True}, {"stream": True, "collapse": True}])
def test_a_capture_gets_no_forced_colour_on_a_terminal(
    options: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    for stream in sys.stdout, sys.stderr:
        monkeypatch.setattr(stream, "isatty", lambda: True)
    monkeypatch.setattr(console.err, "is_interactive", True)
    result = run([sys.executable, "-c", SAYS_COLOR], capture_output=True, **options)

    assert result.stdout.splitlines() == ["[None, None]"]


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell")
@pytest.mark.usefixtures("colorful")
@pytest.mark.parametrize("in_actions", [False, True])
def test_what_a_helper_writes_after_a_plain_run_is_still_shown(
    in_actions: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", in_actions)
    shown = ""

    def is_shown() -> bool:
        nonlocal shown
        shown += capfd.readouterr().out
        return shown == "main\nlate\n"

    began = time.monotonic()
    run(f"({UNTIL_GO}; echo late) & echo main", echo=False, cwd=tmp_path)

    assert time.monotonic() - began < 10
    (tmp_path / "go").touch()
    assert wait_until(is_shown)


@pytest.mark.usefixtures("log_console")
def test_a_redacted_command_shows_neither_itself_nor_its_output(
    capfd: pytest.CaptureFixture[str],
) -> None:
    run("echo token; echo token >&2", redact=True)

    out, err = _printed(capfd)
    assert out == ""
    assert err[0] == f"{MARKS.cmd} <redacted>"
    assert re.fullmatch(rf"{MARKS.ok} <redacted>  \d+\.\ds", err[1])
    assert len(err) == 2


@pytest.mark.usefixtures("log_console")
@pytest.mark.parametrize("check", [True, False])
def test_a_capture_that_times_out_shows_its_last_50_lines(
    check: bool, capfd: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        run("seq 1 60; exec sleep 20", capture_output=True, timeout=1.5, check=check)

    _, err = _printed(capfd)
    assert re.search(r"  timed out  \d+\.\ds$", err[1])
    assert err[2:] == [f"  {MARKS.gutter} {number}" for number in range(11, 61)]


@pytest.mark.usefixtures("log_console")
def test_a_redacted_capture_that_times_out_shows_no_output(
    capfd: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        run("echo token; exec sleep 20", capture_output=True, timeout=0.5, redact=True)

    _, err = _printed(capfd)
    assert len(err) == 2
    assert "token" not in "".join(err)


@pytest.mark.usefixtures("log_console")
def test_a_program_that_is_missing_is_said_to_have_not_started(
    capfd: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(FileNotFoundError):
        run(["no-such-program-here"])

    _, err = _printed(capfd)
    assert err[0] == f"{MARKS.cmd} no-such-program-here"
    assert re.fullmatch(rf"{MARKS.fail} no-such-program-here  could not start  \d+\.\ds", err[1])


@pytest.mark.usefixtures("log_console")
def test_a_failure_is_said_even_with_echo_false(capfd: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(RunError):
        run("exit 3", echo=False)

    _, err = _printed(capfd)
    assert len(err) == 1
    assert re.fullmatch(rf"{MARKS.fail} exit 3  exit 3  \d+\.\ds", err[0])


@pytest.mark.usefixtures("log_console")
def test_a_failure_the_caller_let_pass_is_said_when_it_is_raised_after_all(
    capfd: pytest.CaptureFixture[str],
) -> None:
    result = run("exit 3", check=False, echo=False)
    assert _printed(capfd) == ("", [])

    with pytest.raises(RunError):
        result.check_returncode()

    _, err = _printed(capfd)
    assert len(err) == 1
    assert re.fullmatch(rf"{MARKS.fail} exit 3  exit 3  \d+\.\ds", err[0])


def test_a_command_given_a_pipe_nobody_writes_to_reads_an_empty_input() -> None:
    result = run("cat; echo end", stdin=subprocess.PIPE, capture_output=True, echo=False, timeout=9)

    assert result.stdout == "end\n"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
def test_a_command_that_is_stopped_leaves_the_terminal_as_it_was(tmp_path: Path) -> None:
    ready = tmp_path / "ready"
    script = (
        "import subprocess\nfrom bake.ui import run\n"
        f"try: run('stty -echo -icanon; touch {ready}; exec sleep 20', timeout=2)\n"
        "except subprocess.TimeoutExpired: pass\n"
        "input()\n"
    )

    with on_a_terminal(script) as terminal:
        before = termios.tcgetattr(terminal.follower)
        assert wait_until(ready.exists)
        assert termios.tcgetattr(terminal.follower)[3] != before[3]
        assert wait_until(lambda: b"timed out" in terminal.screen)
        assert termios.tcgetattr(terminal.follower)[3] == before[3]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.slow
def test_commands_that_overlap_leave_the_terminal_as_it_was_before_the_first(
    tmp_path: Path,
) -> None:
    raw, late, over = tmp_path / "raw", tmp_path / "late", tmp_path / "over"
    # the first is stopped while the second, which only ever saw its mode, still runs
    script = (
        "import subprocess, threading, time\nfrom pathlib import Path\nfrom bake.ui import run\n"
        "def stopped(command, timeout):\n"
        "    try: run(command, timeout=timeout, capture_output=True)\n"
        "    except subprocess.TimeoutExpired: pass\n"
        f"first = threading.Thread(target=stopped, args=('stty -echo -icanon; touch {raw}; "
        "exec sleep 60', 2))\n"
        "first.start()\n"
        f"while not Path({str(raw)!r}).exists(): time.sleep(0.01)\n"
        f"stopped('touch {late}; exec sleep 60', 4)\n"
        f"first.join(); Path({str(over)!r}).touch()\n"
        f"while Path({str(over)!r}).exists(): time.sleep(0.01)\n"
    )

    with on_a_terminal(script) as terminal:
        line_mode = termios.ECHO | termios.ICANON
        assert wait_until(late.exists)
        assert termios.tcgetattr(terminal.follower)[3] & line_mode == 0
        assert wait_until(over.exists, timeout=30)
        assert termios.tcgetattr(terminal.follower)[3] & line_mode == line_mode
        over.unlink()
        assert terminal.program.wait(timeout=10) == 0


# a program that changes the terminal while another one uses it is stopped by the system
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
def test_a_program_in_the_background_leaves_the_terminal_alone_and_goes_on() -> None:
    background = (
        "import subprocess, sys\nfrom bake.ui import run\n"
        "try: run('exec sleep 9', timeout=0.1, capture_output=True)\n"
        "except subprocess.TimeoutExpired: sys.exit(7)\n"
    )
    script = (
        "import subprocess, sys\n"
        f"command = [sys.executable, '-c', {background!r}]\n"
        "sys.exit(subprocess.Popen(command, process_group=0).wait(10))\n"
    )

    with on_a_terminal(script) as terminal:
        assert terminal.program.wait(timeout=15) == 7


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.slow
def test_a_fold_times_out_while_the_terminal_takes_no_output(tmp_path: Path) -> None:
    caught = tmp_path / "caught"
    script = (
        "import os\nfrom pathlib import Path\n"
        "for name in ('CI', 'GITHUB_ACTIONS'): os.environ.pop(name, None)\n"
        "os.environ['TERM'] = 'xterm-256color'\n"
        "from bake.ui import run\n"
        "try: run(f'yes > {os.ttyname(2)}', collapse=True, timeout=1)\n"
        "except BaseException as error:\n"
        f"    Path({str(caught)!r}).write_text(type(error).__name__)\n"
    )

    with on_an_unread_terminal(script):
        assert wait_until(lambda: caught.exists() and caught.read_text() != "", timeout=30)
        assert caught.read_text() == "TimeoutExpired"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.parametrize(
    "call",
    [
        "run(command, collapse=True)",
        "ParallelCliTaskRunner([CliTask('a', command), CliTask('b', command)]).run()",
    ],
    ids=["fold", "batch"],
)
@pytest.mark.slow
def test_a_program_ends_by_itself_after_a_stop_while_its_terminal_takes_no_output(
    call: str,
) -> None:
    script = (
        "import os, signal, sys, threading\n"
        "for name in ('CI', 'GITHUB_ACTIONS'): os.environ.pop(name, None)\n"
        "os.environ['TERM'] = 'xterm-256color'\n"
        "from bake.ui.run import CliTask, ParallelCliTaskRunner, run\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "threading.Timer(1, os.kill, (os.getpid(), signal.SIGINT)).start()\n"
        "command = f'yes > {os.ttyname(2)}'\n"
        f"try: {call}\n"
        "except KeyboardInterrupt: sys.exit(7)\n"
    )

    with on_an_unread_terminal(script) as program:
        assert wait_until(lambda: program.poll() is not None, timeout=30)
        assert program.returncode == 7


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.parametrize("ending", ["SIGINT", "SIGTERM", "timeout"])
@pytest.mark.slow
def test_a_step_ends_while_the_terminal_takes_no_output(tmp_path: Path, ending: str) -> None:
    caught = tmp_path / "caught"
    script = (
        "import os, signal, threading\nfrom pathlib import Path\n"
        "for name in ('CI', 'GITHUB_ACTIONS'): os.environ.pop(name, None)\n"
        "from bake.ui.run import run\nfrom bake.ui.run.step import step\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        f"ending = {ending!r}\n"
        "if ending != 'timeout':\n"
        "    number = getattr(signal, ending)\n"
        "    threading.Timer(1, os.kill, (os.getpid(), number)).start()\n"
        "try:\n"
        "    with step('s'): run('yes', timeout=1 if ending == 'timeout' else None)\n"
        "except BaseException as error:\n"
        f"    Path({str(caught)!r}).write_text(type(error).__name__)\n"
        "    raise SystemExit(7)\n"
    )

    with on_an_unread_terminal(script) as program:
        assert wait_until(lambda: program.poll() is not None, timeout=30)
        if ending == "SIGTERM":
            assert program.returncode == -signal.SIGTERM
            return
        assert program.returncode == 7
        assert caught.read_text() == (
            "TimeoutExpired" if ending == "timeout" else "KeyboardInterrupt"
        )


def _in_a_step_on_a_full_pipe(body: str) -> str:
    return (
        "import os, signal, sys, time\n"
        "for name in ('CI', 'GITHUB_ACTIONS'): os.environ.pop(name, None)\n"
        "from bake.ui.run.step import step\n"
        "from bake.utils._sigterm import sigterm_interrupts\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "try:\n"
        "    with sigterm_interrupts(), step('build'):\n"
        "        os.set_blocking(2, False)\n"
        "        try:\n"
        "            while True: os.write(2, b'x')\n"
        "        except BlockingIOError: os.set_blocking(2, True)\n"
        "        print('full', flush=True)\n"
        f"        {body}\n"
        "except KeyboardInterrupt: sys.exit(130)\n"
        "except ValueError: sys.exit(1)\n"
    )


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize(("number", "code"), [("SIGINT", 130), ("SIGTERM", 143)])
@pytest.mark.slow
def test_a_stopped_step_does_not_wait_for_a_pipe_that_nobody_reads(number: str, code: int) -> None:
    body = f"os.kill(os.getpid(), signal.{number}); time.sleep(20)"
    with subprocess.Popen(
        [sys.executable, "-c", _in_a_step_on_a_full_pipe(body)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    ) as program:
        try:
            assert program.wait(timeout=12) == code
        finally:
            program.kill()


# `less` reads on only when you scroll
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX pipes")
@pytest.mark.slow
def test_a_failed_step_waits_for_a_pipe_whose_reader_pauses() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", _in_a_step_on_a_full_pipe("raise ValueError")],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as program:
        assert program.stdout is not None
        assert program.stdout.readline() == b"full\n"
        time.sleep(2)
        assert "✗ build" in program.communicate(timeout=12)[1].decode()
        assert program.returncode == 1


FAILS = "run('echo the-reason; exit 3', capture_output=True)"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.parametrize(
    ("body", "shown"),
    [
        (f"with step('build', collapse=True): fill(); {FAILS}", ["✗ build", "the-reason"]),
        # the terminal takes the start of the lines, then no more
        ("with step('build', collapse=True): run('seq 1 9000; exit 3')", ["✗ build", "9000"]),
        ("with step('build'): fill(); raise ValueError", ["✗ build"]),
        ("with waiting('sync'): fill(); raise ValueError", ["✗ sync"]),
        # the step passes while the caller handles an exception
        (
            "try: raise ValueError\n"
            "    except ValueError:\n"
            "        with step('build', collapse=True): fill()",
            ["✓ build"],
        ),
    ],
    ids=["folded-step", "folded-step-midway", "step", "waiting", "passed-in-except"],
)
@pytest.mark.slow
def test_how_a_step_ended_shows_once_its_terminal_takes_output_again(
    tmp_path: Path, body: str, shown: list[str]
) -> None:
    caught = tmp_path / "caught"
    script = (
        "import os, time\nfrom pathlib import Path\n"
        "for name in ('CI', 'GITHUB_ACTIONS', 'NO_COLOR'): os.environ.pop(name, None)\n"
        "os.environ['TERM'] = 'xterm-256color'\n"
        "from bake.ui.run import run\nfrom bake.ui.run.step import step\n"
        "from bake.ui.run.waiting import waiting\n"
        "def fill():\n"
        "    os.set_blocking(2, False)\n"
        "    try:\n"
        "        while True: os.write(2, b'x')\n"
        "    except BlockingIOError: os.set_blocking(2, True)\n"
        f"try:\n    {body}\n"
        "except Exception: pass\n"
        f"Path({str(caught)!r}).touch()\n"
        "time.sleep(20)\n"
    )

    with on_a_terminal(script, read_after=caught) as terminal:
        assert wait_until(
            lambda: all(
                line in strip_ansi(terminal.screen.decode(errors="replace")) for line in shown
            )
        ), terminal.screen[-300:]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
@pytest.mark.slow
def test_a_failed_folded_step_shows_a_long_output_whole_before_the_program_ends() -> None:
    script = (
        "import os\n"
        "for name in ('CI', 'GITHUB_ACTIONS', 'NO_COLOR'): os.environ.pop(name, None)\n"
        "os.environ['TERM'] = 'xterm-256color'\n"
        "from bake.ui.run import run\nfrom bake.ui.run.step import step\n"
        "with step('build', collapse=True): run('seq 1 40000; exit 3')\n"
    )

    with on_a_terminal(script) as terminal:
        # the program's own error comes after the output
        assert wait_until(lambda: b"RunError" in terminal.screen, timeout=40)
        assert terminal.program.wait(timeout=10) == 1
        assert terminal.screen.count(b"\n") > 40000


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX terminals")
def test_a_ctrl_c_while_a_failed_folded_step_prints_ends_the_program_cleanly() -> None:
    script = (
        "import os\n"
        "for name in ('CI', 'GITHUB_ACTIONS', 'NO_COLOR'): os.environ.pop(name, None)\n"
        "os.environ['TERM'] = 'xterm-256color'\n"
        "from bake.ui.run import run\nfrom bake.ui.run.step import step\n"
        "with step('build', collapse=True): run('seq 1 40000; exit 3')\n"
    )

    with on_a_terminal(script) as terminal:
        assert wait_until(lambda: terminal.screen.count(b"\n") > 2000, timeout=40)
        terminal.program.send_signal(signal.SIGINT)
        assert terminal.program.wait(timeout=5) == -signal.SIGINT
        assert terminal.screen.count(b"\n") < 40000


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_a_ctrl_c_just_before_an_interactive_command_starts_is_not_lost() -> None:
    script = (
        "import os, signal, sys\nfrom bake.ui import run\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "def interrupt(event, args):\n"
        "    if event == 'subprocess.Popen': os.kill(os.getpid(), signal.SIGINT)\n"
        "sys.addaudithook(interrupt)\n"
        "try: run(['sleep', '30'], interactive=True)\n"
        "except KeyboardInterrupt: sys.exit(7)\n"
    )

    result = subprocess.run([sys.executable, "-c", script], check=False, timeout=20)

    assert result.returncode == 7


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_a_ctrl_c_python_notes_late_still_reaches_an_interactive_command() -> None:
    # another thread takes the signal, so the main thread notes it when its long wait slice ends
    script = (
        "import os, signal, sys\nfrom bake.ui import run\nfrom bake.ui.run import stopping\n"
        "stopping.SLICE = 0.6\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGINT])\n"
        "def interrupt(event, args):\n"
        "    if event == 'subprocess.Popen':\n"
        "        signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGINT])\n"
        "        os.kill(os.getpid(), signal.SIGINT)\n"
        "sys.addaudithook(interrupt)\n"
        "try: run(['sleep', '30'], interactive=True)\n"
        "except KeyboardInterrupt: sys.exit(7)\n"
    )

    result = subprocess.run([sys.executable, "-c", script], check=False, timeout=20)

    assert result.returncode == 7


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_a_ctrl_c_while_an_interactive_command_starts_is_left_to_the_command(
    tmp_path: Path,
) -> None:
    # the command runs already when Popen comes back late, as on a busy computer
    script = (
        "import os, signal, subprocess, sys, time\nfrom bake.ui import run\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "class Slow(subprocess.Popen):\n"
        "    def __init__(self, *args, **options):\n"
        "        super().__init__(*args, **options)\n"
        "        while not os.path.exists('ready'): time.sleep(0.01)\n"
        "        os.kill(os.getpid(), signal.SIGINT)\n"
        "        time.sleep(0.2)\n"
        "subprocess.Popen = Slow\n"
        "command = \"trap 'touch heard' INT; touch ready; \"\n"
        "command += 'while [ ! -e heard ]; do sleep 0.05; done; sleep 0.5; touch finished'\n"
        "try: run(command, interactive=True)\n"
        "except KeyboardInterrupt: sys.exit(7)\n"
    )

    result = subprocess.run([sys.executable, "-c", script], check=False, cwd=tmp_path, timeout=20)

    assert result.returncode == 7
    assert (tmp_path / "finished").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize(("second", "finishes"), [(signal.SIGINT, True), (signal.SIGTERM, False)])
def test_after_a_ctrl_c_a_second_one_leaves_the_interactive_command_of_a_worker_thread_running(
    tmp_path: Path, second: signal.Signals, finishes: bool
) -> None:
    script = (
        "import signal, threading\nfrom bake.ui import run\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "command = \"trap 'touch heard' INT; touch ready; \"\n"
        "command += 'while [ ! -e go ]; do sleep 0.05; done; touch finished'\n"
        "worker = threading.Thread(target=run, args=(command,), kwargs={'interactive': True})\n"
        "worker.start()\nworker.join()\n"
    )

    with subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as program:
        assert wait_until((tmp_path / "ready").exists, timeout=20)
        os.killpg(program.pid, signal.SIGINT)
        assert wait_until((tmp_path / "heard").exists, timeout=20)
        time.sleep(0.5)
        assert program.poll() is None
        os.killpg(program.pid, second)
        time.sleep(0.5)
        (tmp_path / "go").touch()
        program.wait(timeout=20)

    assert (tmp_path / "finished").exists() == finishes


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_an_interactive_command_in_a_worker_thread_gets_one_ctrl_c_once(tmp_path: Path) -> None:
    # the terminal gives it to the whole process group
    script = (
        "import signal, threading\nfrom bake.ui import run\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "command = \"trap 'echo heard >> heard' INT; sleep 0.5; touch ready; \"\n"
        "command += 'while [ ! -e heard ]; do sleep 0.05; done; sleep 0.5; touch finished'\n"
        "worker = threading.Thread(target=run, args=(command,), kwargs={'interactive': True})\n"
        "worker.start()\nworker.join()\n"
    )

    with subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as program:
        assert wait_until((tmp_path / "ready").exists, timeout=20)
        os.killpg(program.pid, signal.SIGINT)
        program.wait(timeout=20)

    assert wait_until((tmp_path / "finished").exists, timeout=5)
    assert (tmp_path / "heard").read_text().splitlines() == ["heard"]


def test_a_plain_command_writes_to_the_programs_own_terminal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # no pty between the two: the command sees the very same file
    monkeypatch.setattr(console.err, "is_interactive", True)
    seen = tmp_path / "seen"
    code = (
        f"import os; s = os.fstat(1); open({str(seen)!r}, 'w').write(f'{{s.st_dev}} {{s.st_ino}}')"
    )

    run([sys.executable, "-c", code])

    own = os.fstat(1)
    assert seen.read_text() == f"{own.st_dev} {own.st_ino}"


@pytest.fixture
def in_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    monkeypatch.setattr(bake_settings, "bake_nested", False)


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell")
def test_a_server_left_running_in_github_actions_outlives_the_program(tmp_path: Path) -> None:
    alive = tmp_path / "alive"
    script = (
        "from bake.ui.run import run\n"
        f"run('({UNTIL_GO}; echo late; echo alive > {alive}) & echo main', echo=False)\n"
    )
    env = {**os.environ, "CI": "true", "GITHUB_ACTIONS": "true"}
    log = tmp_path / "log"
    with log.open("wb") as file:
        subprocess.run(
            [sys.executable, "-c", script], env=env, stdout=file, check=True, cwd=tmp_path
        )
    assert not alive.exists()
    (tmp_path / "go").touch()

    assert wait_until(alive.exists)
    assert log.read_text() == "main\nlate\n"


OPEN_LINES = {
    "plain": lambda: run("printf 50%% >&2", echo=False),
    "interactive": lambda: run("printf 50%% >&2", echo=False, interactive=True),
    "failed": lambda: run("printf 50%% >&2; exit 3", echo=False, check=False),
    "capture": lambda: run("printf 50%% >&2", echo=False, capture_output=True, stream=True),
    # the runner reads the two streams apart, so the end of a line on stdout ends none on stderr
    "capture_with_stdout_last": lambda: run(
        "printf 50%% >&2; sleep 0.3; echo", echo=False, capture_output=True, stream=True
    ),
}


@pytest.mark.usefixtures("in_actions")
@pytest.mark.parametrize("left_by", OPEN_LINES)
def test_an_annotation_starts_its_line_after_a_command_that_left_one_open(
    left_by: str, capfd: pytest.CaptureFixture[str]
) -> None:
    OPEN_LINES[left_by]()
    console.error("bad")
    console.error("worse")

    assert capfd.readouterr().err == "50%\n::error::bad\n::error::worse\n"


@pytest.mark.usefixtures("in_actions")
def test_a_group_starts_its_line_after_a_command_that_left_one_open(
    capfd: pytest.CaptureFixture[str],
) -> None:
    run("printf 50%% >&2", echo=False)
    with console.step("build"):
        pass

    assert capfd.readouterr().err.startswith("50%\n::group::build\n::endgroup::\n")


@pytest.mark.usefixtures("in_actions")
def test_a_workflow_command_on_stdout_ends_the_line_left_there(
    capfd: pytest.CaptureFixture[str],
) -> None:
    run("printf 50%%", echo=False)
    console.echo("::notice::done")

    assert capfd.readouterr() == ("50%\n::notice::done\n", "")


@pytest.mark.usefixtures("in_actions")
def test_an_annotation_starts_its_line_while_a_command_of_a_worker_thread_runs(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    wrote, go_on = tmp_path / "wrote", tmp_path / "go-on"
    waits = f"until [ -e {go_on.as_posix()} ]; do sleep 0.05; done"
    command = f"printf 50%% >&2; touch {wrote.as_posix()}; {waits}"
    worker = threading.Thread(target=run, args=(command,), kwargs={"echo": False})
    console.info("before")
    worker.start()
    try:
        assert wait_until(wrote.exists)
        console.error("bad")
    finally:
        go_on.touch()
        worker.join()

    assert capfd.readouterr().err.endswith("50%\n::error::bad\n")


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell")
@pytest.mark.usefixtures("in_actions")
def test_an_annotation_starts_its_line_while_a_helper_left_running_writes(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    wrote = tmp_path / "wrote"
    run(f"(sleep 0.5; printf 50%% >&2; touch {wrote}; sleep 1) &")
    assert wait_until(wrote.exists)
    console.error("bad")

    assert capfd.readouterr().err.endswith("50%\n::error::bad\n")


@pytest.mark.usefixtures("in_actions")
def test_no_blank_line_goes_before_what_starts_its_line_anyway(
    capfd: pytest.CaptureFixture[str],
) -> None:
    run("echo done >&2", echo=False, capture_output=True, stream=True)
    console.error("after a capture")
    run("printf 50%% >&2")
    console.error("after a result line")
    run("printf 50%% >&2", echo=False)
    console.info("no command")

    lines = capfd.readouterr().err.splitlines()
    assert "" not in lines
    assert lines[:2] == ["done", "::error::after a capture"]


def test_outside_github_actions_no_line_break_is_added(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    run("printf 50%%", echo=False)
    console.echo("::notice::done")

    assert capfd.readouterr().out == "50%::notice::done\n"


def test_a_fold_is_closed_while_its_runner_ends_it() -> None:
    stopped = threading.Event()

    class Live:
        def stop(self) -> None:
            stopped.set()

    # the runner sets it to None right after the first look
    class EndedMeanwhile(Folded):
        looks = iter([Live()])

        def __getattribute__(self, name: str) -> object:
            if name == "_live":
                return next(EndedMeanwhile.looks, None)
            return super().__getattribute__(name)

    fold = EndedMeanwhile(name="a", quiet_pass=False, name_style="")
    fold.close()

    assert stopped.is_set()
