from pathlib import Path

import pytest

from bakelib.refreshable_cache import FnoxCache, MemoryCache, RefreshableCache
from bakelib.refreshable_cache.fnox import check_fnox_runs
from tests.utils.fake_fnox import FAKE_RECIPIENT, write_empty_store


@pytest.fixture(autouse=True)
def fresh_secret_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BAKE_SECRET_CACHE_MODE", raising=False)
    monkeypatch.setattr(MemoryCache, "_storage", {})
    monkeypatch.setattr(RefreshableCache, "_warned_causes", set())
    check_fnox_runs.cache_clear()


@pytest.fixture
def scratch_machine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cache_file = tmp_path / "fnox.local.toml"
    write_empty_store(cache_file, tmp_path / "age.txt")
    monkeypatch.setattr("bakelib.refreshable_cache.fnox._age_pubkey", lambda _: FAKE_RECIPIENT)
    monkeypatch.setattr(FnoxCache, "age_key_file", tmp_path / "age.txt")
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(cache_file))
