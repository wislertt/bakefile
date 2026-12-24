import _thread
import sys
import threading
from collections.abc import Callable

import pytest

from bake.ui.run.main import wait_interruptibly
from bake.ui.run.waiting import call_together


def interrupt_once_waiting(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    is_waiting = threading.Event()

    def wait(result: Callable[[float], object]) -> None:
        is_waiting.set()
        wait_interruptibly(result)

    def interrupt() -> None:
        assert is_waiting.wait(timeout=20)
        _thread.interrupt_main()

    # `bake.ui.run` is also a function, so a dotted path does not reach the module
    monkeypatch.setattr(sys.modules[call_together.__module__], "wait_interruptibly", wait)
    return interrupt
