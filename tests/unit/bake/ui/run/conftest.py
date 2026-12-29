import sys

import pytest

from bake.ui.run import stopping
from tests.utils.interrupt import QUICK_STOPS

# test_run.py imports fcntl/pty/termios at module top, none exist on Windows
collect_ignore = ["test_run.py"] if sys.platform == "win32" else []


@pytest.fixture
def quick_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, seconds in QUICK_STOPS.items():
        monkeypatch.setattr(stopping, name, seconds)
