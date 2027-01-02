import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import suppress
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX signals and terminals", allow_module_level=True)

import termios

from tests.utils.interrupt import wait_until
from tests.utils.misc import retry_on
from tests.utils.ways import ALL, BAKE, CAPTURE, Call, Program, Way, play, playing, ways

IN_A_PROGRAM = ("plain", "captured", "shown", "collapsed", "script")
STOPPABLE = (*IN_A_PROGRAM, "thread", "step", "parallel")

# two processes of one group, each in its own file, and both obey a Ctrl-C
GROUP = "sh -c 'echo $$ > helper; exec sleep 300' | sh -c 'echo $$ > command; exec sleep 300'"
ONE = "echo $$ > command; exec sleep 300"
WITH_A_HELPER = "sleep 300 & echo $! > helper; echo $$ > command; wait"
UNTIL_GO = "while [ ! -e go ]; do sleep 0.05; done"
LEAVES_THE_GROUP = (
    f"{sys.executable} -c \"import os, time; os.setsid(); open('helper', 'w')"
    '.write(str(os.getpid())); time.sleep(300)" & echo $$ > command; wait'
)
LOGS_SIGNALS = """
import signal, sys, time
def log(number, _frame):
    with open("signals", "a") as file:
        file.write(f"{signal.Signals(number).name} {time.monotonic()}\\n")
    if signal.Signals(number).name == sys.argv[1]:
        sys.exit()
signal.signal(signal.SIGINT, log)
signal.signal(signal.SIGTERM, log)
open("command", "w").write(str(__import__("os").getpid()))
while True:
    time.sleep(10)
"""

# not a shell: bash 3.2, the `sh` of macOS, can drop a Ctrl-C while it starts a child
OUTLIVES_CTRL_C = """
import os, pathlib, signal, sys, time
signal.signal(signal.SIGINT, lambda *_: pathlib.Path("caught").touch())
pathlib.Path("command").write_text(f"{os.getpid()}\\n")
while not os.path.exists("go"):
    time.sleep(0.05)
pathlib.Path("finished").touch()
sys.exit(int(sys.argv[1]))
"""


def _pid(program: Program, name: str) -> int:
    file = program.here / name
    assert wait_until(lambda: file.exists() and file.read_text().endswith("\n")), name
    return int(file.read_text())


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _are_gone(program: Program, *names: str) -> bool:
    pids = [_pid(program, name) for name in names]
    return wait_until(lambda: not any(map(_is_running, pids)), timeout=2)


@pytest.fixture(autouse=True)
def _leaves_nothing(tmp_path: Path) -> Generator[None]:
    yield
    for name in ("command", "helper"):
        for file in tmp_path.rglob(name):
            with suppress(ProcessLookupError, ValueError):
                os.kill(int(file.read_text()), signal.SIGKILL)


@ways(STOPPABLE)
def test_ctrl_c_leaves_nothing_running(way: str, tmp_path: Path) -> None:
    with playing(tmp_path, way, {"stop": (GROUP, {})}, terminal=True) as program:
        pids = [_pid(program, name) for name in ("helper", "command")]
        assert all(map(_is_running, pids))

        program.press_ctrl_c()
        program.end()

    assert _are_gone(program, "helper", "command")
    # a parallel run ends as a whole, so nothing in it can tell how
    if way != "parallel":
        outcome = program.outcome("stop")
        assert outcome.raised[0] == "KeyboardInterrupt"
        assert outcome.handlers_are_back


@ways(STOPPABLE)
def test_a_timeout_leaves_nothing_running(way: str, tmp_path: Path) -> None:
    program = play(tmp_path, way, {"stop": (GROUP, {"timeout": 1})})

    assert _are_gone(program, "helper", "command")
    assert program.outcome("stop").raised[0] == "TimeoutExpired"
    assert program.outcome("stop").handlers_are_back


class KnownRunHangError(AssertionError):
    pass


# the first calls are stopped while they still load what they need
@pytest.mark.parametrize(
    ("setup", "raised"),
    [("alarm", "LookupError"), ("ctrl-c", "KeyboardInterrupt")],
    ids=["handler", "ctrl-c"],
)
@ways([*IN_A_PROGRAM, "step"])
@retry_on(KnownRunHangError)
def test_an_exception_at_any_moment_leaves_nothing_running(
    way: str, setup: str, raised: str, tmp_path: Path
) -> None:
    # a retry gets the same `tmp_path`
    here = Path(tempfile.mkdtemp(dir=tmp_path))
    moments = [0.0005, 0.002, 0.004, 0.008, 0.015, 0.03, 0.06, 60]
    calls: dict[str, Call] = {}
    for number, moment in enumerate(moments):
        (here / str(number)).mkdir()
        calls[f"alarm after {moment}"] = (GROUP, {"cwd": str(number)})

    last = [here / str(len(moments) - 1) / name for name in ("command", "helper")]

    def last_has_started() -> bool:
        return all(file.exists() and file.read_text().endswith("\n") for file in last)

    with playing(here, way, calls, env={"WAYS_SETUP": setup}) as program:
        ended = program.process.poll
        wait_until(lambda: last_has_started() or ended() is not None, timeout=90)
        # the last call's own alarm is only the limit for a command that never starts
        if last_has_started():
            program.process.send_signal(signal.SIGALRM)
        program.end()

    last_outcome = program.outcome(f"alarm after {moments[-1]}")
    # the known hang of tests/README.md: a window waits for the lock that an earlier call left held
    is_known_hang = last_outcome.holds_log_lock and ", in apart\n" in last_outcome.held
    # where the last alarm landed tells what was slow
    assert last_has_started() or is_known_hang, last_outcome.held
    assert [program.outcome(name).raised[0] for name in calls] == [raised] * len(moments)
    assert all(program.outcome(name).handlers_are_back for name in calls)
    # an early alarm may find nothing started, or a file still empty
    texts = [file.read_text() for name in ("command", "helper") for file in here.rglob(name)]
    pids = [int(text) for text in texts if text]
    assert wait_until(lambda: not any(map(_is_running, pids)), timeout=2)
    if not last_has_started():
        raise KnownRunHangError(last_outcome.held)


# Python can swallow what a signal handler raises inside an import, and the command would run on
@pytest.mark.parametrize("in_bake", [False, True], ids=["program", "bake"])
@ways(ALL)
def test_no_import_of_a_run_is_where_a_stop_can_land(
    way: str, in_bake: bool, tmp_path: Path
) -> None:
    calls: dict[str, Call] = {
        "passes": ("echo a", {}),
        "fails": ("echo a; exit 3", {}),
        "times out": ("echo a; exec sleep 9", {"timeout": 0.3}),
        "has odd text": ("echo 'a\t\u65e5\u672c'", {}),
        "previewed": ("echo 'a\t\u65e5\u672c'", {"dry_run": True}),
    }

    program = play(tmp_path, way, calls, env={"WAYS_SETUP": "imports"}, in_bake=in_bake)

    assert program.outcome("passes").returncode == 0
    assert not (tmp_path / "imports").exists(), (tmp_path / "imports").read_text()


@pytest.mark.parametrize("in_bake", [False, True], ids=["program", "bake"])
def test_ctrl_c_drops_what_waits_in_the_queue_of_a_pool_map(in_bake: bool, tmp_path: Path) -> None:
    calls: dict[str, Call] = {"stop": ([ONE, "touch queued"], {})}

    with playing(tmp_path, Way("pool"), calls, terminal=True, in_bake=in_bake) as program:
        _pid(program, "command")
        program.press_ctrl_c()
        program.end()

    assert _are_gone(program, "command")
    assert program.outcome("stop").raised[0] == "KeyboardInterrupt"
    assert not (tmp_path / "queued").exists()


def test_an_exception_in_a_parallel_run_leaves_nothing_running(tmp_path: Path) -> None:
    calls: dict[str, Call] = {"alarm after 0.5": (GROUP, {})}

    with playing(tmp_path, "parallel", calls, env={"WAYS_SETUP": "alarm"}) as program:
        code = program.process.wait(20)

    assert code != 0
    assert _are_gone(program, "helper", "command")


@ways([*(way for way in STOPPABLE if way != "thread"), "interactive"])
def test_sigterm_ends_a_bake_command_with_143(way: str, tmp_path: Path) -> None:
    group = ("command",) if way == "interactive" else ("helper", "command")
    calls: dict[str, Call] = {"stop": (ONE if way == "interactive" else GROUP, {})}

    with playing(tmp_path, way, calls, in_bake=True, env={"WAYS_RAISE": "1"}) as program:
        for name in group:
            _pid(program, name)
        program.process.terminate()
        code = program.process.wait(20)

    assert _are_gone(program, *group)
    assert code == 143


def _stops_by_sigterm(way: str, tmp_path: Path, *, setup: str = "") -> int:
    group = ("command",) if way == "interactive" else ("helper", "command")
    calls: dict[str, Call] = {"stop": (ONE if way == "interactive" else GROUP, {})}
    variables = {"WAYS_RAISE": "1", "WAYS_SETUP": setup}

    with playing(tmp_path, way, calls, env=variables) as program:
        for name in group:
            _pid(program, name)
        program.process.terminate()
        code = program.process.wait(20)

    # a program that ends must have stopped its command before
    assert _are_gone(program, *group)
    return code


@ways([*IN_A_PROGRAM, "interactive"])
def test_sigterm_stops_the_command_then_ends_the_program(way: str, tmp_path: Path) -> None:
    assert _stops_by_sigterm(way, tmp_path) == -signal.SIGTERM


@ways(["plain", "captured", "interactive"])
def test_the_programs_own_sigterm_handler_is_kept(way: str, tmp_path: Path) -> None:
    # the code its handler exits with
    assert _stops_by_sigterm(way, tmp_path, setup="own-sigterm") == 7


# all at once, since each takes the 5 seconds until the kill
def test_a_stop_is_sigint_then_sigterm_then_a_kill(tmp_path: Path) -> None:
    obeys = dict.fromkeys(STOPPABLE, "nothing") | {"plain 2": "SIGINT", "plain 3": "SIGTERM"}
    running = {}
    for name, obeyed in obeys.items():
        cmd = f"exec {sys.executable} -c '{LOGS_SIGNALS}' {obeyed}"
        calls: dict[str, Call] = {"stop": (cmd, {"timeout": 4})}
        running[name] = playing(tmp_path / name, name.split()[0], calls)
    programs = {name: program.__enter__() for name, program in running.items()}
    try:
        for program in programs.values():
            program.end(40)
    finally:
        for program in running.values():
            program.__exit__(None, None, None)

    for name, program in programs.items():
        lines = (program.here / "signals").read_text().split()
        signals, times = lines[::2], [float(at) for at in lines[1::2]]
        # a signal may come twice, but never out of order
        assert sorted(signals) == signals, name
        assert set(signals) == ({"SIGINT"} if obeys[name] == "SIGINT" else {"SIGINT", "SIGTERM"}), (
            name
        )
        if obeys[name] != "SIGINT":
            assert times[signals.index("SIGTERM")] - times[0] < 4.4, name
        assert not _is_running(int((program.here / "command").read_text())), name
        ended = (program.here / "told").stat().st_mtime - (program.here / "signals").stat().st_mtime
        assert ended < 4, name


def test_a_timeout_of_an_interactive_command_stops_only_the_command(tmp_path: Path) -> None:
    program = play(tmp_path, "interactive", {"stop": (WITH_A_HELPER, {"timeout": 1})})

    assert program.outcome("stop").raised[0] == "TimeoutExpired"
    assert _are_gone(program, "command")
    assert _is_running(_pid(program, "helper"))


@pytest.mark.parametrize("code", [0, 3])
def test_ctrl_c_belongs_to_an_interactive_command(code: int, tmp_path: Path) -> None:
    cmd = [sys.executable, "-c", OUTLIVES_CTRL_C, str(code)]

    with playing(tmp_path, "interactive", {"stop": (cmd, {})}, terminal=True) as program:
        pid = _pid(program, "command")
        for _ in range(2):
            program.press_ctrl_c()
            assert wait_until((tmp_path / "caught").exists)
            time.sleep(0.7)
            assert _is_running(pid)
            assert program.process.poll() is None
            (tmp_path / "caught").unlink()
        (tmp_path / "go").touch()
        program.end()

    assert (tmp_path / "finished").exists()
    assert program.outcome("stop").raised[0] == "KeyboardInterrupt"
    assert program.outcome("stop").handlers_are_back


@ways(["plain", "captured", "interactive"])
def test_an_ignored_sigint_stays_ignored(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {"go on": (f"echo $$ > command; {UNTIL_GO}", {})}
    variables = {"WAYS_SETUP": "ignored-sigint"}

    with playing(tmp_path, way, calls, env=variables, terminal=True) as program:
        pid = _pid(program, "command")
        program.press_ctrl_c()
        time.sleep(0.5)
        assert _is_running(pid)
        (tmp_path / "go").touch()
        program.end()

    assert program.outcome("go on").returncode == 0
    assert program.outcome("go on").handlers_are_back


@ways(["plain", "captured"])
def test_the_programs_own_sigint_handler_is_not_called(way: str, tmp_path: Path) -> None:
    variables = {"WAYS_SETUP": "own-sigint"}

    with playing(tmp_path, way, {"stop": (GROUP, {})}, env=variables, terminal=True) as program:
        _pid(program, "command")
        program.press_ctrl_c()
        program.end()

    # the handler would raise SystemExit
    assert program.outcome("stop").raised[0] == "KeyboardInterrupt"
    assert program.outcome("stop").handlers_are_back


@ways(["plain", "captured", "interactive"])
@pytest.mark.parametrize("by", ["ctrl-c", "timeout"])
def test_a_stop_leaves_the_terminal_as_it_was(way: str, by: str, tmp_path: Path) -> None:
    cmd = "stty -echo -icanon; echo $$ > command; exec sleep 300"
    options = {} if by == "ctrl-c" else {"timeout": 1}

    with playing(tmp_path, way, {"stop": (cmd, options)}, terminal=True) as program:
        _pid(program, "command")
        terminal = os.open(program.terminal, os.O_RDWR | os.O_NOCTTY)
        echoes = termios.tcgetattr(terminal)[3] & termios.ECHO
        os.close(terminal)
        if by == "ctrl-c":
            program.press_ctrl_c()
        program.end()

    assert not echoes
    assert program.outcome("stop").terminal_is_as_it_was


@ways(["plain", "quiet", "collapsed", "interactive"])
def test_a_helper_left_after_a_normal_end_is_left_alone(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {"ends": ("sleep 300 & echo $! > helper; echo hi", {})}

    program = play(tmp_path, way, calls)

    assert program.outcome("ends").returncode == 0
    assert _is_running(_pid(program, "helper"))


@ways(["captured", "shown", "script-captured"])
def test_a_capture_waits_for_the_helper(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {"ends": (f"({UNTIL_GO}; echo late) & echo hi; touch ended", {})}

    with playing(tmp_path, way, calls) as program:
        assert wait_until((tmp_path / "ended").exists)
        time.sleep(0.5)
        assert not (tmp_path / "told").exists()
        (tmp_path / "go").touch()
        program.end()

    assert program.outcome("ends").stdout == "hi\nlate\n"


def test_a_timeout_ends_the_wait_of_a_capture_for_the_helper(tmp_path: Path) -> None:
    cmd = "sh -c 'echo $$ > helper; exec sleep 300' & echo hi"

    program = play(tmp_path, "captured", {"stop": (cmd, {"timeout": 1})})

    assert program.outcome("stop").raised[0] == "TimeoutExpired"
    assert program.outcome("stop").stdout == "hi\n"
    assert _are_gone(program, "helper")


@ways(["plain", "captured", "interactive"])
def test_only_an_interactive_command_shares_the_programs_session(way: str, tmp_path: Path) -> None:
    cmd = f"{sys.executable} -c 'import os; print(os.getsid(0))' > session"

    program = play(tmp_path, way, {"asks": (cmd, {})})

    is_shared = int((tmp_path / "session").read_text()) == program.told["session"]
    assert is_shared == (way == "interactive")


@ways(["plain", "captured", "thread"])
def test_a_helper_that_left_the_group_is_not_stopped(way: str, tmp_path: Path) -> None:
    started = time.monotonic()

    program = play(tmp_path, way, {"stop": (LEAVES_THE_GROUP, {"timeout": 1})})

    assert time.monotonic() - started < 9
    assert program.outcome("stop").raised[0] == "TimeoutExpired"
    assert _are_gone(program, "command")
    assert _is_running(_pid_without_line_end(program, "helper"))


def _pid_without_line_end(program: Program, name: str) -> int:
    return int((program.here / name).read_text())


@ways(["plain", "captured"])
@pytest.mark.parametrize(("joined", "may_start"), [(";", True), ("&&", False), ("set -e", False)])
def test_what_follows_a_stopped_command_is_stopped_too(
    way: str, joined: str, may_start: bool, tmp_path: Path
) -> None:
    first = f"sh -c 'trap \"exit 130\" INT; echo $$ > command; {UNTIL_GO}'"
    then = "sh -c 'echo $$ > helper; exec sleep 300'"
    cmd = f"set -e\n{first}\n{then}" if joined == "set -e" else f"{first} {joined} {then}"

    program = play(tmp_path, way, {"stop": (cmd, {"timeout": 1})})

    assert _are_gone(program, "command")
    if (tmp_path / "helper").exists():
        assert may_start
        assert _are_gone(program, "helper")


@pytest.mark.parametrize("options", [{}, CAPTURE])
def test_a_sigint_to_the_program_alone_leaves_a_threads_command(
    options: dict[str, bool], tmp_path: Path
) -> None:
    calls: dict[str, Call] = {"go on": (f"echo $$ > command; {UNTIL_GO}; touch finished", {})}

    with playing(tmp_path, Way("thread", options), calls) as program:
        pid = _pid(program, "command")
        program.process.send_signal(signal.SIGINT)
        time.sleep(0.7)
        assert _is_running(pid)
        (tmp_path / "go").touch()
        program.end()

    assert (tmp_path / "finished").exists()


def test_a_sigterm_to_the_program_leaves_a_threads_command(tmp_path: Path) -> None:
    with playing(tmp_path, "thread", {"go on": (ONE, {})}) as program:
        pid = _pid(program, "command")
        program.process.terminate()
        code = program.process.wait(20)

    assert code == -signal.SIGTERM
    time.sleep(0.5)
    assert _is_running(pid)


def test_a_sigterm_to_bake_stops_a_threads_command(tmp_path: Path) -> None:
    with playing(tmp_path, "thread", {"stop": (GROUP, {})}, in_bake=True) as program:
        _pid(program, "command")
        program.process.terminate()
        code = program.process.wait(20)

    assert _are_gone(program, "helper", "command")
    assert code == 143


STOPPED_IN_BAKE = f"""
import threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from bake import Bakebook, command

def sleep_a_minute():
    # a signal that lands right before a sleep is raised only after it
    for _ in range(600):
        time.sleep(0.1)

class Book(Bakebook):
    @command()
    def late(self, start: float = 0, end: float = 0, nested: bool = False) -> None:
        # once bake has ended, its context and folder are gone
        stopped, run, here = threading.Event(), self.ctx.run, Path.cwd()
        def work():
            stopped.wait()
            time.sleep(start)
            if nested:
                threading.Thread(target=run, args=({ONE!r},), kwargs={{'cwd': here}}).start()
            else:
                run({ONE!r}, cwd=here)
        thread = threading.Thread(target=work)
        thread.start()
        try:
            Path("ready").touch()
            # not join(): Python 3.11 takes a thread whose join() was interrupted for ended
            sleep_a_minute()
        finally:
            stopped.set()
            time.sleep(end)

    @command()
    def late_already(self) -> None:
        self.late(end=1)

    @command()
    def cleans_up(self) -> None:
        try:
            Path("ready").touch()
            sleep_a_minute()
        finally:
            with ThreadPoolExecutor() as pool:
                pool.submit(self.ctx.run, "touch cleaned").result()

    @command()
    def cleans_up_on_main(self) -> None:
        try:
            self.ctx.run("echo $$ > command; touch ready; exec sleep 300")
        finally:
            self.ctx.run("touch cleaned")

    @command()
    def stubborn(self) -> None:
        cmd = "trap '' INT TERM; echo $$ > command; touch ready; while :; do sleep 0.1; done"
        with ThreadPoolExecutor() as pool:
            pool.submit(self.ctx.run, cmd).result()

    @command()
    def calls_stubborn(self) -> None:
        self.stubborn()

bakebook = Book()
"""


def _stop_bake(here: Path, number: int, *args: str) -> int:
    (here / "bakefile.py").write_text(STOPPED_IN_BAKE, encoding="utf-8")
    process = subprocess.Popen([BAKE, "-C", here, *args])
    try:
        assert wait_until((here / "ready").exists)
        process.send_signal(number)
        # the command itself takes 300 seconds
        return process.wait(20)
    finally:
        process.kill()
        process.wait()


@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    "args",
    [
        ("late", "--start", "1"),
        ("late", "--start", "1", "--nested"),
        ("late-already",),
        ("--chain", "late-already"),
    ],
    ids=["after the end", "in a new thread after the end", "before the end", "in a chain"],
)
def test_a_command_that_a_thread_starts_after_the_ctrl_c_is_not_left(
    args: tuple[str, ...], tmp_path: Path
) -> None:
    assert _stop_bake(tmp_path, signal.SIGINT, *args) == 130

    if (tmp_path / "command").exists():
        assert not _is_running(int((tmp_path / "command").read_text()))


def test_a_cleanup_after_a_sigterm_may_run_a_command_in_a_new_thread(tmp_path: Path) -> None:
    assert _stop_bake(tmp_path, signal.SIGTERM, "cleans-up") == 143

    assert (tmp_path / "cleaned").exists()


@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(("number", "code"), [(signal.SIGINT, 130), (signal.SIGTERM, 143)])
def test_a_cleanup_on_the_main_thread_runs_and_the_stop_goes_on(
    number: int, code: int, tmp_path: Path
) -> None:
    assert _stop_bake(tmp_path, number, "cleans-up-on-main") == code

    assert (tmp_path / "cleaned").exists()
    assert not _is_running(int((tmp_path / "command").read_text()))


# started by run("bake stubborn"), the command would be left
def test_a_stop_reaches_the_command_of_a_bake_command_called_as_a_method(tmp_path: Path) -> None:
    assert _stop_bake(tmp_path, signal.SIGTERM, "calls-stubborn") == 143

    assert not _is_running(int((tmp_path / "command").read_text()))


def test_a_daemon_threads_command_is_stopped_when_the_program_ends(tmp_path: Path) -> None:
    program = play(tmp_path, Way("daemon"), {"stop": (GROUP, {})})

    assert _are_gone(program, "helper", "command")


KILLED = ("plain", "captured", "collapsed", "step")


@ways(KILLED)
def test_a_command_ended_by_a_signal_exits_bake_with_128_plus_its_number(
    way: str, tmp_path: Path
) -> None:
    calls: dict[str, Call] = {"dies": ("kill -KILL $$", {})}

    with playing(tmp_path, way, calls, in_bake=True, env={"WAYS_RAISE": "1"}) as program:
        assert program.process.wait(20) == 137
