import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from bake.utils.settings import bake_settings
from bakelib.refreshable_cache import FnoxFetchFn
from tests.unit.bakelib.bakebooks.secret.test_secret_refresh import VALUE, _book, _refresh
from tests.utils.fake_fnox import FakeFnox

KEYS = tuple(f"KEY_{number}" for number in range(8))


@pytest.fixture(autouse=True)
def not_in_github_actions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setattr(bake_settings, "bake_nested", False)


class _MeetingFnox(FakeFnox):
    def __init__(self, together: int) -> None:
        super().__init__(remote=dict.fromkeys(KEYS, VALUE))
        self.barrier = threading.Barrier(together)
        self.lock = threading.Lock()
        self.running = 0
        self.most_running = 0

    def __call__(
        self,
        argv: list[str],
        *,
        input: str | None = None,
        env: Mapping[str, str | None] | None = None,
        **kwargs: Any,
    ) -> Any:
        if "get" not in argv:
            return super().__call__(argv, input=input, env=env, **kwargs)
        with self.lock:
            self.running += 1
            self.most_running = max(self.most_running, self.running)
        try:
            # breaks, and fails the fetch, unless this many fetches run at once
            self.barrier.wait(timeout=20)
            return super().__call__(argv, input=input, env=env, **kwargs)
        finally:
            with self.lock:
                self.running -= 1


def test_a_bare_refresh_fetches_four_keys_at_once_and_never_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fnox = _MeetingFnox(together=4)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fnox)

    result = _refresh(_book(*map(FnoxFetchFn, KEYS)))

    assert result.exit_code == 0
    assert "8 refreshed" in result.stderr
    assert fnox.most_running == 4
