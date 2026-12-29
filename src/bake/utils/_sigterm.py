import os
import signal
import sys
import threading
import types
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

from bake.ui.run.stopping import RaisesSigterm, SigtermInterrupt, recorder

SIGTERM_EXIT_CODE = 128 + signal.SIGTERM


class _SigtermHandler(RaisesSigterm):
    def __init__(self, before: Callable[[int, types.FrameType | None], Any] | int) -> None:
        self.before = before
        self.seen = False
        # the wait for a command that does not end takes seconds: not twice
        self.has_waited = False
        self._pid = os.getpid()

    def __call__(self, signum: int, frame: types.FrameType | None) -> None:
        _ = frame
        if os.getpid() != self._pid:
            # a forked child got the signal before its fork hook ran
            _restore_in_forked_child()
            signal.raise_signal(signum)
            return
        # a group kill and the launcher's forwarding deliver two; the second must not cut cleanup
        if not self.seen:
            self.seen = True
            recorder.end_threads()
            raise SigtermInterrupt

    def end_wait(self, *, heard_sigterm: bool) -> None:
        self.seen = self.seen or heard_sigterm
        self.has_waited = self.seen


def current_sigterm_handler() -> _SigtermHandler | None:
    handler = signal.getsignal(signal.SIGTERM)
    return handler if isinstance(handler, _SigtermHandler) else None


def has_seen_sigterm() -> bool:
    handler = current_sigterm_handler()
    return handler is not None and handler.seen


# a KeyboardInterrupt alone is no stop: run() also raises it for an interactive `exit 130`
def is_being_stopped() -> bool:
    return has_seen_sigterm() or recorder.ending_at is not None


def _restore_in_forked_child() -> None:
    handler = current_sigterm_handler()
    if handler is not None:
        signal.signal(signal.SIGTERM, handler.before)


if sys.platform != "win32":
    # without the hook, a child busy in C code would not end until that code returns
    os.register_at_fork(after_in_child=_restore_in_forked_child)


def comes_from_interrupt(error: BaseException | None) -> bool:
    # Typer turns it into a SystemExit
    while error is not None and not isinstance(error, KeyboardInterrupt):
        error = error.__context__
    return error is not None


# a thread that has only just started missed the Ctrl-C, and would run its command after it
@contextmanager
def _ctrl_c_ends_threads(older: set[threading.Thread]) -> Generator[None]:
    # an earlier command of this process may have set it
    recorder.go_on()
    try:
        yield
    except BaseException as error:
        if comes_from_interrupt(error):
            handler = current_sigterm_handler()
            # a Ctrl-C belongs to an interactive command, a SIGTERM does not
            spares_interactive = not has_seen_sigterm()
            heard_sigterm = recorder.end_command(older, spares_interactive=spares_interactive)
            if handler is not None:
                handler.end_wait(heard_sigterm=heard_sigterm)
        raise


@contextmanager
def sigterm_interrupts() -> Generator[None]:
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    older = set(threading.enumerate())
    before = signal.getsignal(signal.SIGTERM)
    # an ignored signal (`trap '' TERM`) stays ignored, as in the launcher
    if sys.platform == "win32" or before is None or before == signal.SIG_IGN:
        with _ctrl_c_ends_threads(older):
            yield
        return
    handler = _SigtermHandler(before)
    signal.signal(signal.SIGTERM, handler)
    try:
        with _ctrl_c_ends_threads(older):
            yield
    finally:
        if handler.seen and not handler.has_waited:
            recorder.end_command(older, spares_interactive=False)
        signal.signal(signal.SIGTERM, before)
        if handler.seen:
            raise SystemExit(SIGTERM_EXIT_CODE) from None
