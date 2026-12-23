import os
from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pytest

from bakelib.refreshable_cache import MemoryCache, RefreshableCache


@pytest.fixture(autouse=True)
def fresh_secret_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MemoryCache, "_storage", {})
    monkeypatch.setattr(RefreshableCache, "_warned_causes", set())


@pytest.fixture
def scratch_machine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[None]:
    cache_file = tmp_path / "fnox.local.toml"
    cache_file.write_text("# bootstrapped\n", encoding="utf-8")
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(cache_file))
    # building a FnoxSpace vault exports each stored seed
    with patch.dict(os.environ):
        yield
