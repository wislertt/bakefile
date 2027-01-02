import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Generator
from pathlib import Path

import pytest

from tests.utils.core import running
from tests.utils.interrupt import wait_until

if sys.platform == "win32":
    pytest.skip("no process groups on Windows", allow_module_level=True)

IMPORTS = """
import os, signal, subprocess, sys, threading, time
from bake.ui.run.core import Command, execute
from bake.ui.run.stopping import Asks
from bake.ui.run.workers import workers
from tests.utils.core import Heard, sh

def run(text, **options):
    return execute(sh(text, **options), Heard())
"""
ROOT = Path(__file__).parents[4]

STDERR_IS_HELD = (
    "Fatal Python error: _enter_buffered_busy: "
    "could not acquire lock for <_io.BufferedWriter name='<stderr>'>"
)

Start = Callable[..., "subprocess.Popen[str]"]


@pytest.fixture
def mark() -> Generator[str]:
    mark = f"coretest{os.getpid()}x{time.monotonic_ns()}"
    yield mark
    for line in running(mark):
        pytest.fail(f"left running: {line}")


@pytest.fixture
def start(tmp_path: Path) -> Generator[Start]:
    started: list[subprocess.Popen[str]] = []

    def start(source: str, *args: str) -> "subprocess.Popen[str]":
        script = tmp_path / "program.py"
        script.write_text(IMPORTS + source, encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, str(script), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONPATH": str(ROOT)},
            start_new_session=True,
        )
        started.append(proc)
        return proc

    yield start
    for proc in started:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()


def _wait_for_command(mark: str) -> None:
    assert wait_until(lambda: any(line.split()[1] == "/bin/sh" for line in running(mark)))


def _output(proc: "subprocess.Popen[str]", *, within: float) -> str:
    return proc.communicate(timeout=within)[0]


@pytest.mark.parametrize("call", ["run({0})", "run_lines({0}, on_line=print)"])
def test_sigterm_ends_a_program_as_it_would_without_a_run(
    start: Start, mark: str, call: str
) -> None:
    command = "f'sleep 60; : {sys.argv[1]}'"
    source = f"from bake.ui.run import run_lines\n{call.format(command)}\nprint('no')"
    proc = start(source, mark)
    _wait_for_command(mark)
    proc.terminate()

    assert _output(proc, within=5) == ""
    assert proc.returncode == -signal.SIGTERM
    assert running(mark) == []


def test_sigterm_ends_the_commands_of_other_threads_too(
    start: Start, mark: str, tmp_path: Path
) -> None:
    source = """
def other():
    try:
        run(f"trap '' INT; sleep 60; : {sys.argv[1]}")
    except KeyboardInterrupt:
        run(f"touch {sys.argv[2]}")
threading.Thread(target=other).start()
run(f"sleep 60; : {sys.argv[1]}")
"""
    proc = start(source, mark, str(tmp_path / "next"))
    assert wait_until(lambda: len([x for x in running(mark) if " /bin/sh" in x]) == 2)
    proc.terminate()

    _output(proc, within=8)
    assert proc.returncode == -signal.SIGTERM
    assert running(mark) == []
    assert not (tmp_path / "next").exists()


def test_sigterm_ends_a_command_stuck_behind_its_display_too(start: Start, mark: str) -> None:
    source = """
from bake.ui.run import core
core.LEAVE_AFTER = 0.3
class Hangs(Heard):
    def started(self, pid):
        time.sleep(1000)
execute(sh(f"sleep 60; : {sys.argv[1]}"), Hangs())
"""
    proc = start(source, mark)
    _wait_for_command(mark)
    time.sleep(0.2)
    proc.terminate()

    _output(proc, within=4)
    assert proc.returncode == -signal.SIGTERM
    assert running(mark) == []


def test_sigterm_ends_the_wait_for_a_display_after_a_timeout(start: Start, tmp_path: Path) -> None:
    source = """
class Hangs(Heard):
    def ended(self, end):
        # the wait is past its first second by then
        time.sleep(1.5)
        open(sys.argv[1], "w").close()
        time.sleep(1000)
execute(sh("sleep 60", timeout=0.1), Hangs())
"""
    waits = tmp_path / "waits"
    proc = start(source, str(waits))
    assert wait_until(waits.exists)
    proc.terminate()

    _output(proc, within=4)
    assert proc.returncode == -signal.SIGTERM


def test_blocked_sigterm_raises_without_a_wait(start: Start) -> None:
    source = """
from bake.ui.run.stopping import SigtermInterrupt
# a signal for the program goes to a thread that lets it through
lets_through = threading.Thread(target=time.sleep, args=(60,), daemon=True)
lets_through.start()
signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTERM])
def send():
    global sent
    sent = time.monotonic()
    signal.pthread_kill(lets_through.ident, signal.SIGTERM)
threading.Timer(0.3, send).start()
try:
    execute(Command(["sleep", "60"], "sleep"), Heard())
except SigtermInterrupt:
    # the wait it must not make takes 1 s
    print(time.monotonic() - sent < 0.9)
"""

    assert _output(start(source), within=5) == "True\n"


def test_a_ctrl_c_stops_a_command_run_in_a_thread(start: Start, mark: str) -> None:
    source = """
signal.signal(signal.SIGINT, lambda *_: None)
def work():
    try:
        run(f"sleep 60; : {sys.argv[1]}")
    except KeyboardInterrupt:
        print("stopped", flush=True)
thread = threading.Thread(target=work)
thread.start()
thread.join()
"""
    proc = start(source, mark)
    _wait_for_command(mark)
    assert wait_until(lambda: _in_group(proc.pid, "read _"))
    os.killpg(proc.pid, signal.SIGINT)

    assert _output(proc, within=5) == "stopped\n"
    assert running(mark) == []


def _in_group(group: int, text: str) -> bool:
    listed = subprocess.run(
        ["ps", "-Ao", "pgid=,args=", "-ww"], capture_output=True, text=True, check=True
    ).stdout
    return any(x.split()[0] == str(group) and text in x for x in listed.splitlines())


@pytest.mark.parametrize("is_noisy", [False, True])
def test_a_program_that_exits_stops_what_its_daemon_threads_run(
    start: Start, mark: str, is_noisy: bool
) -> None:
    source = f"""
text = "trap 'exit' INT; while :; do {"echo a;" if is_noisy else ""} sleep 0.05; done"
text += f"; : {{sys.argv[1]}}"
threading.Thread(target=run, args=(text,), kwargs=dict(show={is_noisy}), daemon=True).start()
time.sleep(0.5)
"""
    proc = start(source, mark)

    output = _output(proc, within=8)
    # Python aborts when it exits while the thread, whose run just ended, writes its traceback
    is_abort = f"{STDERR_IS_HELD} at interpreter shutdown" in output
    assert proc.returncode == (-signal.SIGABRT if is_abort else 0), output
    assert running(mark) == []


def test_a_program_that_exits_after_a_ctrl_c_leaves_a_cleanup_its_time(start: Start) -> None:
    # no sleep in the loop: bash 3.2, the `sh` of macOS, can drop a Ctrl-C while it starts a child
    source = """
text = "trap 'sleep 1 && echo cleaned; exit' INT; echo ready; while :; do :; done"
threading.excepthook = print
threading.Thread(target=run, args=(text,), kwargs=dict(show=True), daemon=True).start()
try:
    print("waiting", flush=True)
    # a signal that lands right before a sleep is raised only after it
    for _ in range(600):
        time.sleep(0.1)
except KeyboardInterrupt:
    time.sleep(0.5)
"""
    proc = start(source)
    assert proc.stdout is not None
    assert {proc.stdout.readline() for _ in range(2)} == {"ready\n", "waiting\n"}
    os.killpg(proc.pid, signal.SIGINT)

    assert _output(proc, within=10).startswith("cleaned\n")


def test_a_program_can_run_a_command_at_its_exit(start: Start) -> None:
    proc = start("import atexit\natexit.register(run, 'echo bye', show=True)\nrun('true')")

    assert _output(proc, within=10) == "bye\n"


NESTED = """
levels, how, mark = int(sys.argv[1]), sys.argv[2], sys.argv[3]
is_interactive = levels > 1 and "interactive" in how
if "ignores-int" in how:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
if levels > 1:
    argv = [sys.executable, sys.argv[0], str(levels - 1), how.replace("timeout", "inner"), mark]
    timeout = levels * 0.75 if "timeout" in how else None
else:
    argv, timeout = ["/bin/sh", "-c", sys.argv[4]], None
    argv[2] += f"; : {mark}"
if levels > 1:
    argv.append(sys.argv[4])
def work():
    try:
        execute(Command(argv, "x", timeout=timeout, own_session=not is_interactive), Heard())
    except BaseException as error:
        print(levels, type(error).__name__, flush=True)
if levels == 1 and how == "inner" and "in-a-thread" in sys.argv[4]:
    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
else:
    work()
"""
IGNORES_INT = "trap '' INT; sleep 60"
IGNORES_BOTH = "trap '' INT TERM; sleep 60"
IN_A_THREAD = ": in-a-thread; sleep 60"
WITH_A_HELPER = "sleep 60 & sleep 60"


@pytest.mark.parametrize("cause", ["ctrl-c", "timeout"])
@pytest.mark.parametrize("command", [IGNORES_INT, IGNORES_BOTH, IN_A_THREAD, WITH_A_HELPER])
def test_a_program_that_runs_a_program_leaves_nothing_of_it(
    start: Start, mark: str, command: str, cause: str
) -> None:
    proc = start(NESTED, "2", cause, mark, command)
    _wait_for_command(mark)
    if cause == "ctrl-c":
        time.sleep(0.2)
        os.killpg(proc.pid, signal.SIGINT)

    printed = _output(proc, within=20)
    expected = "KeyboardInterrupt" if cause == "ctrl-c" else "TimeoutExpired"
    assert f"2 {expected}" in printed
    assert running(mark) == []


@pytest.mark.parametrize("levels", ["2", "3"])
@pytest.mark.parametrize("how", ["timeout ignores-int", "timeout interactive"])
def test_a_stop_that_starts_with_sigterm_leaves_nothing_of_a_nested_program(
    start: Start, mark: str, how: str, levels: str
) -> None:
    proc = start(NESTED, levels, how, mark, IGNORES_BOTH)

    assert f"{levels} TimeoutExpired" in _output(proc, within=20)
    assert running(mark) == []


def test_a_child_forked_during_a_run_ends_on_sigterm(start: Start) -> None:
    source = """
import multiprocessing, warnings
warnings.simplefilter("ignore")
children = []
def fork():
    time.sleep(0.3)
    child = multiprocessing.get_context("fork").Process(target=time.sleep, args=(30,))
    child.start()
    children.append(child)
thread = threading.Thread(target=fork)
thread.start()
run("sleep 0.8")
thread.join()
children[0].terminate()
children[0].join(3)
print(children[0].exitcode)
children[0].kill()
"""
    assert _output(start(source), within=15) == "-15\n"


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux lists a joined thread for longer")
def test_a_fork_right_after_a_run_warns_about_no_thread(start: Start) -> None:
    proc = start("""
import warnings
warnings.simplefilter("error")
os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
for _ in range(100):
    run("true")
    if (pid := os.fork()) == 0:
        os._exit(0)
    os.waitpid(pid, 0)
print("no warning")
""")

    assert _output(proc, within=60) == "no warning\n"


def test_a_capture_works_in_a_program_with_many_open_files(start: Start) -> None:
    source = """
import resource
hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
resource.setrlimit(resource.RLIMIT_NOFILE, (2000, hard))
files = [open("/dev/null") for _ in range(1500)]
from bake.ui.run.output import Keep
print(run("echo a; sleep 0.2; echo b", keep=Keep.ALL).stdout)
heard = Heard(wants_lines=True)
execute(sh("echo a; sleep 0.2; echo b"), heard)
print(heard.lines)
"""
    assert _output(start(source), within=10) == "b'a\\nb\\n'\n[b'a', b'b']\n"


SIGNALS_AT_RANDOM = """
import random
def ring(*_):
    raise ZeroDivisionError
signal.signal(signal.SIGALRM, ring)
def one():
    run(f"exec sleep 20; : {sys.argv[1]}", timeout=0.03)
def several():
    workers([one] * 6, 3, Asks())
raised = 0
for _ in range(int(sys.argv[3])):
    signal.setitimer(signal.ITIMER_REAL, random.uniform(0.0001, float(sys.argv[4])))
    try:
        globals()[sys.argv[2]]()
    except ZeroDivisionError:
        raised += 1
    except subprocess.TimeoutExpired:
        pass
    signal.setitimer(signal.ITIMER_REAL, 0)
children = subprocess.run(["ps", "-wwAo", "ppid=,args="], capture_output=True, text=True).stdout
left = [x for x in children.splitlines() if x.split()[0] == str(os.getpid()) and " ps " not in x]
print(raised > int(sys.argv[3]) / 3, [x for x in left if "ps -wwAo" not in x])
"""


@pytest.mark.parametrize(("what", "times", "spread"), [("one", 60, 0.006), ("several", 40, 0.03)])
def test_exceptions_at_random_moments_leave_no_command(
    start: Start, mark: str, what: str, times: int, spread: float
) -> None:
    proc = start(SIGNALS_AT_RANDOM, mark, what, str(times), str(spread))

    printed = _output(proc, within=60)
    # Python reports, and drops, an exception that lands in a callback of its own
    assert printed.splitlines()[-1:] == ["True []"], printed
    assert "Exception in thread" not in printed


AT_EVERY_LINE = """
import traceback
from bake.ui.run import stopping
stopping.SLICE = 0.03
handlers = signal.SIGINT, signal.SIGTERM
before = [signal.getsignal(number) for number in handlers]
at = seen = 0
def on_line(frame, event, _):
    global seen
    seen += event == "line"
    if seen == at:
        raise ZeroDivisionError
    return on_line
def is_running(group):
    try:
        os.killpg(group, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True
while seen >= at:
    at, seen, heard = at + 1, 0, Heard()
    sys.settrace(lambda frame, *_: on_line if frame.f_globals is vars(stopping) else None)
    try:
        execute(sh(f"trap '' INT; sleep 0.05; : {sys.argv[1]}"), heard)
    except ZeroDivisionError as error:
        lines = [frame.lineno for frame in traceback.extract_tb(error.__traceback__)]
        if heard.pid and is_running(heard.pid):
            print("the command runs on after", *lines)
        if before != [signal.getsignal(number) for number in handlers]:
            print("the handlers are not put back after", *lines)
            break
    sys.settrace(None)
print(at > 30)
"""


def test_an_exception_on_any_line_leaves_no_command_and_no_handler(start: Start, mark: str) -> None:
    assert _output(start(AT_EVERY_LINE, mark), within=60) == "True\n"


def test_two_exceptions_at_one_moment_still_put_the_handlers_back(start: Start) -> None:
    source = """
def ring(*_):
    raise ZeroDivisionError
both = signal.SIGUSR1, signal.SIGUSR2
for number in both:
    signal.signal(number, ring)
before = signal.getsignal(signal.SIGINT)
def send():
    time.sleep(0.3)
    for number in both:
        signal.pthread_kill(threading.main_thread().ident, number)
threading.Thread(target=send).start()
heard = Heard()
try:
    # no shell: the one of Ubuntu 26.04 loses a SIGINT that comes as it starts
    execute(Command(["sleep", "60"], "sleep"), heard)
except ZeroDivisionError:
    print(signal.getsignal(signal.SIGINT) == before)
while heard.end is None:
    time.sleep(0.01)
print(heard.end.code)
"""
    assert _output(start(source), within=10) == "True\n-2\n"


IN_WORKERS = """
texts = "sleep 60", "trap '' INT; sleep 60", "sleep 60 & sleep 60", "touch " + sys.argv[2]
jobs = [lambda text=text: run(f"{text}; : {sys.argv[1]}") for text in texts]
def work():
    try:
        workers(jobs, 3, Asks())
    except BaseException as error:
        print(type(error).__name__, flush=True)
"""
ON_MAIN = "work()"
# the interpreter's own handler raises on the main thread only
OFF_MAIN = """
signal.signal(signal.SIGINT, lambda *_: None)
thread = threading.Thread(target=work)
thread.start()
thread.join()
"""


@pytest.mark.parametrize("where", [ON_MAIN, OFF_MAIN], ids=["main", "thread"])
def test_a_ctrl_c_stops_the_commands_of_all_workers(
    start: Start, mark: str, tmp_path: Path, where: str
) -> None:
    proc = start(IN_WORKERS + where, mark, str(tmp_path / "next"))
    assert wait_until(lambda: len([x for x in running(mark) if " /bin/sh" in x]) >= 3)
    assert where == ON_MAIN or wait_until(lambda: _in_group(proc.pid, "read _"))
    time.sleep(0.2)
    os.killpg(proc.pid, signal.SIGINT)

    assert _output(proc, within=7) == "KeyboardInterrupt\n"
    assert running(mark) == []
    assert not (tmp_path / "next").exists()


def test_sigterm_stops_the_commands_of_all_workers(start: Start, mark: str, tmp_path: Path) -> None:
    proc = start(IN_WORKERS + ON_MAIN, mark, str(tmp_path / "next"))
    assert wait_until(lambda: len([x for x in running(mark) if " /bin/sh" in x]) >= 3)
    time.sleep(0.2)
    proc.terminate()

    _output(proc, within=7)
    assert proc.returncode == -signal.SIGTERM
    assert running(mark) == []
    assert not (tmp_path / "next").exists()


ON_A_TERMINAL = """
import termios
run("true")
is_hidden = "hidden-run" in sys.argv[1]
try:
    run(sys.argv[1], show=not is_hidden, timeout=1 if is_hidden else None)
except subprocess.TimeoutExpired:
    pass
print("echo", bool(termios.tcgetattr(0)[3] & termios.ECHO), flush=True)
"""


def _on_a_terminal(start: Start, command: str) -> str:
    source = f"""
import pty
if len(sys.argv) > 2:
    pty.spawn([sys.executable, *sys.argv[:2]])
    sys.exit()
{ON_A_TERMINAL}"""
    return _output(start(source, command, "outside"), within=20)


def test_a_killed_command_leaves_the_terminal_as_it_was(start: Start) -> None:
    shown = _on_a_terminal(start, "stty -echo; printf hidden; kill -9 $$")

    assert shown == "hidden\x1b[?25h\x1b[0mecho True\n"


def test_a_stopped_hidden_command_leaves_the_terminal_as_it_was_too(start: Start) -> None:
    assert _on_a_terminal(start, "stty -echo; sleep 60; : hidden-run") == "echo True\n"


def test_a_command_that_ends_by_itself_may_change_the_terminal(start: Start) -> None:
    assert _on_a_terminal(start, "stty -echo") == "echo False\n"
