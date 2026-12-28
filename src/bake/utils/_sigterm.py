import os
import signal
import sys
import threading
import types
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

from bake.ui.run.stopping import RaisesSigterm, SigtermInterrupt

SIGTERM_EXIT_CODE = 128 + signal.SIGTERM


class _SigtermHandler(RaisesSigterm):
    def __init__(self, before: Callable[[int, types.FrameType | None], Any] | int) -> None:
        self.before = before
        self.seen = False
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
            raise SigtermInterrupt


def current_sigterm_handler() -> _SigtermHandler | None:
    handler = signal.getsignal(signal.SIGTERM)
    return handler if isinstance(handler, _SigtermHandler) else None


def _restore_in_forked_child() -> None:
    handler = current_sigterm_handler()
    if handler is not None:
        signal.signal(signal.SIGTERM, handler.before)


if sys.platform != "win32":
    # without the hook, a child busy in C code would not end until that code returns
    os.register_at_fork(after_in_child=_restore_in_forked_child)


@contextmanager
def sigterm_interrupts() -> Generator[None]:
    if sys.platform == "win32" or threading.current_thread() is not threading.main_thread():
        yield
        return
    before = signal.getsignal(signal.SIGTERM)
    # an ignored signal (`trap '' TERM`) stays ignored, as in the launcher
    if before is None or before == signal.SIG_IGN:
        yield
        return
    handler = _SigtermHandler(before)
    signal.signal(signal.SIGTERM, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, before)
        if handler.seen:
            raise SystemExit(SIGTERM_EXIT_CODE) from None
