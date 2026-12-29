import time
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from bake.ui.run import core

TIMEOUT = 20


# a short real timeout can pass before a busy computer lets the command print
def time_out_once(is_due: Callable[[], bool], monkeypatch: pytest.MonkeyPatch) -> float:
    now = time.monotonic

    def monotonic() -> float:
        return now() + (TIMEOUT if is_due() else 0)

    monkeypatch.setattr(core, "time", SimpleNamespace(monotonic=monotonic))
    return TIMEOUT
