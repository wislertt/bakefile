import _thread
import atexit
import math
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from types import FrameType
from typing import Any
from weakref import ref

SLICE = 0.1
JOIN_LIMIT = 1.0
# only the main thread notes a signal: by its second look it has noted all from before the first
NOTE_LOOKS = 2
# a main thread that waits elsewhere never looks
NOTE_LIMIT = 5.0
# with an alarm each millisecond on a busy computer, two were too few
LEVELS = 8
# a group kill and a launcher that forwards the signal deliver two for one wish
ONE_ASK = 0.25
# `stop` takes at most 6 s, its readers and the display 1 s each
LEAVE_AFTER = 10.0
EXIT_LIMIT = 7.0

TERM_AT = 3.5
# an outer program's SIGTERM at 3.5 s kills this one when it cannot record it
UNSEEN_TERM_AT = 2.5
TERM_AGAIN_AT = 4.5
KILL_AT = 5.0
STEPS_APART = 0.5
KILL_LIMIT = 1.0

# an ask that is no signal: another handler's exception, a failed neighbour
NO_SIGNAL = 0
# the program's end: a wish to stop, but not one to hurry
ENDING = -1

Note = tuple[float, int]
HeardSigterm = bool


# a KeyboardInterrupt so that every Ctrl-C cleanup also runs on SIGTERM
class SigtermInterrupt(KeyboardInterrupt):  # NOSONAR
    pass


# bake's own SIGTERM handler: the recorder may stand in for it, and calls it at the end
class RaisesSigterm:
    seen = False

    def __call__(self, signum: int, frame: FrameType | None) -> None:
        raise NotImplementedError  # pragma: no cover


class Flag:
    # an exception from a signal handler can leave a threading.Event locked for ever
    def __init__(self) -> None:
        self._set = False
        self._lock = threading.Lock()
        self._lock.acquire()

    def set(self) -> None:
        if not self._set:
            self._set = True
            self._lock.release()

    def wait(self, seconds: float) -> bool:
        if not self._set and self._lock.acquire(timeout=max(0.0, seconds)):
            self._lock.release()
        return self._set

    def __bool__(self) -> bool:
        return self._set


# a program ended by a signal runs no `finally`, so the files to delete are known here
class TempFiles:
    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        # a signal handler that calls run() may come while its own thread holds it
        self._lock = threading.RLock()
        self._paths: set[str] = set()

    def create(self, suffix: str) -> tuple[int, str]:
        import tempfile  # pre-3.15-lazy

        with self._lock:
            fd, path = tempfile.mkstemp(suffix=suffix)
            self._paths.add(path)
        return fd, path

    def delete(self, path: str) -> None:
        with suppress(FileNotFoundError):
            os.unlink(path)
        self._paths.discard(path)

    def delete_all(self) -> None:
        for path in list(self._paths):  # NOSONAR
            with suppress(OSError):
                self.delete(path)

    # no thread creates another one inside
    @contextmanager
    def all_deleted(self) -> Generator[None]:
        with self._lock:
            self.delete_all()
            yield


temp_files = TempFiles()


class _Recorder:
    def __init__(self) -> None:
        self.live: set[Flag] = set()
        self.ending_at: float | None = None
        # None: the runs of all threads
        self._ending: set[threading.Thread] | None = None
        # when a stopped bake command was over, and the threads it left
        self._ended: tuple[float, set[threading.Thread]] | None = None
        self._shutdown_at: float | None = None
        self.spares_interactive = False
        self._notes: list[Note] = []
        self._users: set[Asks] = set()
        # no WeakSet: Python drops a Ctrl-C that lands in its callback
        self.known: set[ref[Asks]] = set()
        self._before: dict[int, Any] = {}
        self._opened_at = 0.0
        self._pid = os.getpid()
        self.starts: set[Asks] = set()

    def know(self, user: "Asks") -> None:
        for known in list(self.known):  # NOSONAR
            if known() is None:
                self.known.discard(known)
        self.known.add(ref(user))

    def open(self, user: "Asks") -> bool:
        if threading.current_thread() is not threading.main_thread():
            return False
        if not self._users:
            # any other may be a run in a thread, which has yet to see an old note
            if sum(known() is not None for known in list(self.known)) == 1:  # NOSONAR
                self._notes.clear()
            self._opened_at = time.monotonic()
        self._users.add(user)
        for number in signal.SIGINT, signal.SIGTERM:
            old = signal.getsignal(number)
            if number in self._before or not _may_take(number, old):
                continue
            # noted first: an exception right after signal.signal still finds it
            self._before[number] = old
            try:
                signal.signal(number, self._note)
            except ValueError:
                # a sub-interpreter calls its thread the main one, but may set no handler
                if signal.getsignal(number) != self._note:
                    self._before.clear()
                    self._users.discard(user)
                    return False
                raise
        return True

    def close(self, user: "Asks") -> None:
        if user in self._users and len(self._users) == 1:
            self._put_back()
        self._users.discard(user)

    def is_open(self) -> bool:
        return bool(self._users)

    def look(self) -> None:
        if threading.current_thread() is threading.main_thread():
            for start in list(self.starts):  # NOSONAR
                start.note_look()

    def _put_back(self) -> None:
        for number, old in list(self._before.items()):  # NOSONAR
            if signal.getsignal(number) == self._note:
                signal.signal(number, old)
            del self._before[number]

    def _note(self, number: int, frame: FrameType | None) -> None:
        _ = frame
        if os.getpid() != self._pid:
            # a forked child got the signal before its fork hook ran
            self.forget_parent()
            signal.raise_signal(number)
            return
        old = self._before.get(number)
        # bake is already on its way out: a second SIGTERM must not cut a cleanup's run()
        if isinstance(old, RaisesSigterm) and old.seen:
            return
        self._notes.append((time.monotonic(), number))

    def heard_since(self, since: float) -> list[Note]:
        # nothing starts any more in a program that a SIGTERM is about to end
        term_since = min(since, self._opened_at) if self._users else since
        return [n for n in self._notes if n[0] >= (term_since if n[1] == signal.SIGTERM else since)]

    def forget_parent(self) -> None:
        self._put_back()
        self._pid = os.getpid()
        self._users.clear()
        self._notes.clear()
        self.starts.clear()
        self.live.clear()
        self.go_on()
        temp_files.forget()

    def go_on(self) -> None:
        self.ending_at = self._ending = self._ended = None

    # not a thread that a cleanup starts from here on
    def end_threads(self) -> None:
        self.spares_interactive = False
        self._ended = None
        self._ending = set(threading.enumerate())
        self.ending_at = time.monotonic()

    def ending_of(self, thread: threading.Thread, since: float) -> float | None:
        ended = self._ended
        if ended is None:
            return self.ending_at if self._ending is None or thread in self._ending else None
        ended_at, left = ended
        if thread in left or since < ended_at:
            return self.ending_at
        # a thread that is left can start another one, whose command must not outlive the program
        if self._shutdown_at is None and _is_shutting_down():
            self._shutdown_at = time.monotonic()
        return self._shutdown_at

    def wait_for_all(self) -> None:
        limit = time.monotonic() + EXIT_LIMIT
        while time.monotonic() < limit and not all(list(self.live)):
            time.sleep(0.01)

    # Python 3.12 and older end without a thread whose `join` a Ctrl-C cut short
    def wait_for_interactive(self) -> None:
        while any((user := known()) and user.keeps_program() for known in list(self.known)):
            try:
                time.sleep(0.01)
            except SigtermInterrupt:
                return
            except KeyboardInterrupt:  # NOSONAR
                pass  # each Ctrl-C belongs to the command

    # the program that called the command may go on: only what the command left stays ended
    def end_command(
        self, older: set[threading.Thread], *, spares_interactive: bool
    ) -> HeardSigterm:
        heard_sigterm = self.end_all(spares_interactive=spares_interactive)
        left = set(threading.enumerate()) - older
        if not left and all(list(self.live)):
            self.go_on()
        else:
            self._ended = time.monotonic(), left
        return heard_sigterm

    def end_runs(self) -> None:
        self._ending = self._ended = None
        self.ending_at = time.monotonic()

    def end_all(self, *, spares_interactive: bool = False) -> HeardSigterm:
        self.spares_interactive = spares_interactive
        self.end_runs()
        if all(list(self.live)):
            return False
        asks = Asks()
        try:
            asks.open()
            self.wait_for_all()
        finally:
            asks.close()
        heard_sigterm = asks.heard(signal.SIGTERM)
        if heard_sigterm:
            self.spares_interactive = False
        return heard_sigterm


def _is_shutting_down() -> bool:
    # Python joins the threads of a pool before it marks the main thread as ended
    is_joining_pools = getattr(threading, "_SHUTTING_DOWN", False)
    return is_joining_pools or not threading.main_thread().is_alive()


def _may_take(number: int, old: object) -> bool:
    if number == signal.SIGINT:
        # None: a handler set in C, which signal.signal cannot put back
        return old is not None and old is not signal.SIG_IGN
    return old is signal.SIG_DFL or isinstance(old, RaisesSigterm)


shared_asks: ContextVar["Asks | None"] = ContextVar("shared_asks", default=None)


class Asks:
    def __init__(self, *, sigint_stops: bool = True) -> None:
        self._sigint_stops = sigint_stops
        self._given_from = math.inf
        self._repeat_until: float | None = None
        self._looks_left = NOTE_LOOKS
        self.cause: BaseException | None = None
        self._own: list[Note] = []
        self._pid = os.getpid()
        self._is_open = False
        self._records = False
        self._watcher: subprocess.Popen[bytes] | None = None
        self._watched_at: float | None = None
        shared = shared_asks.get()
        self._parent = shared if shared is not None and shared._is_usable() else None
        self._since = time.monotonic()
        self._thread = threading.current_thread()
        recorder.know(self)

    def _is_usable(self) -> bool:
        # a job that outlived a stopped batch still hears its asks, and may start nothing
        return self._pid == os.getpid() and (self._is_open or self.count() > 0)

    def open(self) -> None:
        self._is_open = True
        if self._parent is None:
            self._records = recorder.open(self)
            if not self._records:
                self._watcher = _start_watcher()

    def close(self) -> None:
        recorder.close(self)
        recorder.starts.discard(self)
        self._is_open = False
        watcher = self._watcher
        if watcher is not None and watcher.stdin is not None:
            watcher.kill()
            self._note_watcher(watcher.wait())
            watcher.stdin.close()
            self._watcher = None

    # Python itself waits for no daemon thread
    def keeps_program(self) -> bool:
        is_running = self._is_open and self._pid == os.getpid()
        return is_running and not self._sigint_stops and not self._thread.daemon

    @property
    def records_signals(self) -> bool:
        return self._records if self._parent is None else self._parent.records_signals

    # from here on, a Ctrl-C belongs to an interactive command
    def give_ctrl_c(self) -> None:
        self._given_from = time.monotonic()

    # one that came while the command started may have missed it: a second does less harm than none
    def repeat_ctrl_c(self, pid: int) -> None:
        if self._repeat_until is None:
            # in a worker thread a watcher sees it at once, and the main thread may never look
            limit = NOTE_LIMIT if self.records_signals else 2 * SLICE
            self._repeat_until = time.monotonic() + limit
            recorder.starts.add(self)
        if any(
            n == signal.SIGINT and self._given_from < at < self._repeat_until
            for at, n in self._notes()
        ):
            self._repeat_until = -math.inf
            # a command of another user, such as sudo, takes no signal from here
            with suppress(OSError):
                os.kill(pid, signal.SIGINT)

    def note_look(self) -> None:
        self._looks_left -= 1
        if self._looks_left == 0:
            self._repeat_until = min(self._repeat_until or math.inf, time.monotonic())
            recorder.starts.discard(self)

    def add(self, number: int = NO_SIGNAL) -> None:
        self._own.append((time.monotonic(), number))

    def blame(self, error: BaseException) -> None:
        self.cause = self.cause or error
        self.add()

    def _notes(self) -> list[Note]:
        if self._parent is not None:
            return [*self._parent._notes(), *self._own]
        notes = [*self._own, *recorder.heard_since(self._since)]
        if (watcher := self._watcher) is not None:
            self._note_watcher(watcher.poll())
        if self._watched_at is not None:
            notes.append((self._watched_at, signal.SIGINT))
        ending_at = recorder.ending_of(self._thread, self._since)
        is_spared = recorder.spares_interactive and not self._sigint_stops
        if ending_at is not None and not self._records and not is_spared:
            notes.append((ending_at, ENDING))
        return notes

    def _note_watcher(self, code: int | None) -> None:
        if code == -signal.SIGINT and self._watched_at is None:
            self._watched_at = time.monotonic()

    def _all(self) -> list[tuple[float, set[int]]]:
        asks: list[tuple[float, set[int]]] = []
        for at, number in sorted(self._notes()):
            # one from before the start never reached the command
            if number == signal.SIGINT and not self._sigint_stops and at > self._given_from:
                continue
            if not asks or at - asks[-1][0] >= ONE_ASK:
                asks.append((at, set()))
            asks[-1][1].add(number)
        return asks

    def count(self) -> int:
        return len(self._all())

    def steps_on(self, known: int, last: int) -> int:
        asks = [numbers for _, numbers in self._all()[known:] if numbers != {ENDING}]
        # at the second SIGTERM, an outer program's stop is about to kill this one
        is_last = sum(signal.SIGTERM in numbers for numbers in asks) > 1
        return last if is_last else min(len(asks), last)

    def first_at(self) -> float | None:
        return next((at for at, _ in self._all()), None)

    def heard(self, number: int) -> bool:
        return any(n == number for _, n in self._notes())

    def error(self) -> BaseException | None:
        if self.heard(signal.SIGTERM):
            return SigtermInterrupt()
        if self.cause is not None:
            return self.cause
        return KeyboardInterrupt() if self._notes() else None


def _start_watcher() -> "subprocess.Popen[bytes] | None":
    # Python runs no handler off the main thread; a terminal's Ctrl-C ends this shell instead
    if sys.platform == "win32" or not _may_take(signal.SIGINT, signal.getsignal(signal.SIGINT)):
        return None
    try:
        return subprocess.Popen(
            ["/bin/sh", "-c", "read _"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd="/",
        )
    except OSError:
        return None


recorder = _Recorder()
# the last one registered runs first: a daemon thread may never come to its own cleanup
atexit.register(temp_files.delete_all)
atexit.register(recorder.end_all)
atexit.register(recorder.wait_for_interactive)
if sys.platform != "win32":
    # without the hook, a child busy in C code would not end until that code returns
    os.register_at_fork(after_in_child=recorder.forget_parent)


# an exception of the caller's own signal handler can land on any line here: it counts as an ask
def attend(
    asks: Asks,
    work: Callable[[], None],
    name: str,
    begun: Flag,
    done: Flag,
    must_leave: Callable[[], bool],
) -> BaseException | None:
    starter = _Starter(asks, work, name)

    def wait(caught: BaseException | None) -> BaseException | None:
        if caught is not None:
            starter.give_up()
            asks.blame(caught)
        starter.go()
        # the thread looks for asks after it sets `begun`, so one of the two sees the other
        while (begun or asks.cause is None) and not must_leave():
            if done.wait(SLICE):
                starter.join()
                break
            recorder.look()
        asks.close()
        return asks.error()

    try:
        return _insist(wait, None, LEVELS)
    # one more than the levels take: the thread stops the work without a waiter
    except BaseException:  # pragma: no cover
        asks.close()
        asks.add()
        raise


Wait = Callable[[BaseException | None], BaseException | None]


# an exception can land on the loop's jump back, outside its `try`: the level above takes it
def _insist(wait: Wait, caught: BaseException | None, levels: int) -> BaseException | None:
    while True:
        try:
            return _insist(wait, caught, levels - 1) if levels else wait(caught)
        # nothing but a store: a call here would let the next exception out
        except BaseException as error:  # NOSONAR
            caught = error


# one C call starts the thread: an exception inside Thread.start comes out as another error
class _Starter:
    def __init__(self, asks: Asks, work: Callable[[], None], name: str) -> None:
        self._asks = asks
        self._work = work
        self._name = name
        self._thread: threading.Thread | None = None
        self._left = [asks.open, self._begin]
        self._has_ended = Flag()
        self._native_id: int | None = None

    def go(self) -> None:
        while self._left:
            self._left[0]()
            self._left.pop(0)

    def give_up(self) -> None:
        self._left.clear()

    def join(self) -> None:
        self._has_ended.wait(JOIN_LIMIT)
        if self._thread is not None:
            self._thread.join(JOIN_LIMIT)
            wait_until_unlisted(self._native_id, self._thread.native_id)
            # Python drops a Ctrl-C that lands in its clean-up, unless the asks are still open
            self._thread = None

    def _begin(self) -> None:
        _thread.start_new_thread(self._start, ())

    def _start(self) -> None:
        self._native_id = threading.get_native_id()
        try:
            self._thread = threading.Thread(target=self._work, name=self._name, daemon=True)
            self._thread.start()
        except BaseException as error:  # NOSONAR
            self._asks.blame(error)
        finally:
            self._has_ended.set()


# Linux lists a joined thread for a moment more, and a fork right then warns about it
def wait_until_unlisted(*thread_ids: int | None) -> None:
    tasks = [f"/proc/self/task/{thread_id}" for thread_id in thread_ids]
    limit = time.monotonic() + JOIN_LIMIT
    while any(map(os.path.exists, tasks)) and time.monotonic() < limit:
        time.sleep(0.0001)


def pass_on_sigterm(asked: BaseException | None) -> None:
    if not isinstance(asked, SigtermInterrupt):
        return
    if threading.current_thread() is not threading.main_thread() or recorder.is_open():
        return
    handler = signal.getsignal(signal.SIGTERM)
    if isinstance(handler, RaisesSigterm):
        handler(signal.SIGTERM, None)
    elif handler is signal.SIG_DFL and _dies_of_sigterm():
        # runs in other threads end too, and start nothing new
        recorder.end_runs()
        recorder.wait_for_all()
        with temp_files.all_deleted():
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(1)
        recorder.go_on()


def _dies_of_sigterm() -> bool:
    if sys.platform == "win32":
        return True
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, [])
    return os.getpid() != 1 and signal.SIGTERM not in blocked


class Group:
    def __init__(self, proc: subprocess.Popen[bytes], *, own_session: bool) -> None:
        self._proc = proc
        self._own_session = own_session
        self._is_gone = False

    @property
    def code(self) -> int | None:
        return self._proc.returncode

    # once gone, the number can belong to another program: it is never signalled again
    def is_gone(self) -> bool:
        if not self._is_gone and self._proc.poll() is not None:
            self._is_gone = not self._own_session or not _has_members(self._proc.pid)
        return self._is_gone

    def send(self, number: int) -> None:
        if self.is_gone():
            return
        if sys.platform == "win32":
            _kill_tree(self._proc)
        elif self._own_session:
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(self._proc.pid, number)
        else:
            with suppress(PermissionError):
                self._proc.send_signal(number)

    def wait_until_gone(self, seconds: float) -> None:
        limit = time.monotonic() + seconds
        while time.monotonic() < limit and not self.is_gone():
            time.sleep(0.01)

    def steps(self) -> list[tuple[int, float]]:
        if sys.platform == "win32":
            return [(signal.SIGTERM, 0.0)]
        # the command ignores what its caller ignores
        is_ignored = signal.getsignal(signal.SIGINT) is signal.SIG_IGN
        first = signal.SIGTERM if is_ignored or not self._own_session else signal.SIGINT
        # a further SIGTERM tells a program in between to kill its own command before it dies
        return [
            (first, 0.0),
            (signal.SIGTERM, TERM_AT),
            (signal.SIGTERM, TERM_AGAIN_AT),
            (signal.SIGKILL, KILL_AT),
        ]


if sys.platform == "win32":

    def _has_members(pid: int) -> bool:
        _ = pid
        return False

    def _kill_tree(proc: "subprocess.Popen[bytes]") -> None:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError):
            proc.kill()

else:

    def _has_members(pid: int) -> bool:
        try:
            os.killpg(pid, 0)
        # macOS answers "not permitted" for a group of zombies
        except (ProcessLookupError, PermissionError):
            return False
        return True


# ends when nobody is left, or after 6 s
def stop(group: Group, asks: Asks) -> None:
    steps = group.steps()
    began = stepped_at = time.monotonic()
    known = min(asks.count(), 1)
    step = 0
    while step < len(steps) and not group.is_gone():
        # a floor, not one more step: an ask just after a timed step would count twice
        floor = asks.steps_on(known, len(steps) - 1)
        after = steps[step][1]
        if after == TERM_AT and not asks.records_signals:
            after = UNSEEN_TERM_AT
        due = min(began + after, stepped_at + STEPS_APART) if floor else began + after
        if step <= floor or time.monotonic() >= due:
            step = max(step, floor)
            group.send(steps[step][0])
            step, stepped_at = step + 1, time.monotonic()
        time.sleep(0.01)
    group.wait_until_gone(KILL_LIMIT)
