import signal
import sys
import threading
import types
from collections.abc import Generator
from contextlib import contextmanager

SIGTERM_EXIT_CODE = 128 + signal.SIGTERM


class SigtermInterrupt(KeyboardInterrupt):
    pass


@contextmanager
def sigterm_interrupts() -> Generator[None]:
    if sys.platform == "win32" or threading.current_thread() is not threading.main_thread():
        yield
        return
    seen = False

    def _on_sigterm(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        nonlocal seen
        # a group kill and the launcher's forwarding deliver two; the second must not cut cleanup
        if not seen:
            seen = True
            raise SigtermInterrupt

    old_handler = signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, old_handler)
        if seen:
            raise SystemExit(SIGTERM_EXIT_CODE) from None
