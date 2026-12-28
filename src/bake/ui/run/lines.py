import signal
from collections.abc import Callable

from bake.ui.run.core import Command, End, execute
from bake.ui.run.stopping import Asks, SigtermInterrupt, pass_on_sigterm, shared_asks


def line_text(raw: bytes) -> str:
    return raw.decode("utf-8", "replace").removesuffix("\r")


# `run_lines`: the caller shows the lines, and what it raises stops the command
class Lines:
    wants_lines = True

    def __init__(self, asks: Asks, on_line: Callable[[str], None]) -> None:
        self._asks = asks
        self._on_line = on_line

    def starting(self) -> None:  # NOSONAR
        pass

    def started(self, pid: int) -> None:  # NOSONAR
        pass

    def line(self, raw: bytes) -> None:
        if self._asks.cause is not None:
            return
        try:
            self._on_line(line_text(raw))
        except BaseException as error:  # NOSONAR
            self._asks.blame(error)

    def ended(self, end: End) -> None:  # NOSONAR
        pass

    # nothing calls it
    def close(self) -> None:  # NOSONAR
        pass  # pragma: no cover


def execute_lines(command: Command, on_line: Callable[[str], None]) -> int:
    try:
        return _execute_lines(command, on_line)
    except SigtermInterrupt as error:
        # `execute` could not: the asks around it were still open
        pass_on_sigterm(error)
        raise


def _execute_lines(command: Command, on_line: Callable[[str], None]) -> int:
    asks = Asks()
    outer = shared_asks.get()
    try:
        asks.open()
        shared_asks.set(asks)
        code = execute(command, Lines(asks, on_line)).code
    except KeyboardInterrupt:
        if asks.cause is None or asks.heard(signal.SIGTERM):
            raise
    finally:
        shared_asks.set(outer)
        asks.close()
    if asks.cause is not None:
        raise asks.cause
    return code or 0
