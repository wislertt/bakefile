import os
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bakelib import FnoxSpace
from bakelib.refreshable_cache import MemoryCache, NullFetchFn
from bakelib.refreshable_cache.fnox import FnoxCache, run_fnox
from tests.utils.fake_fnox import FakeFnox
from tests.utils.real_home import FNOX_OUTPUT_ENVS, REAL_HOME


def test_the_default_key_path_is_in_a_scratch_home(
    isolate_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", FakeFnox())
    monkeypatch.setattr(MemoryCache, "_storage", {})
    space = FnoxSpace()
    cache = FnoxCache(key="K", fetch_fn=NullFetchFn[str]("K"), cached_type=str)
    key_file = isolate_home / ".config" / "fnox" / "age.txt"
    # checked before anything reads or writes the path
    assert isolate_home != REAL_HOME
    assert Path.home() == isolate_home
    assert space._age_key_file() == cache._age_key_file() == key_file
    assert cache._cache_file().parent == isolate_home

    with context(chdir=isolate_home, dry_run=False):
        space._ensure_age_key()
    cache.set("fake-value")

    assert key_file.exists()
    assert f'key_file = "{key_file.as_posix()}"' in cache._cache_file().read_text(encoding="utf-8")


def test_the_developers_terminal_does_not_change_how_fnox_prints() -> None:
    assert not os.environ.keys() & set(FNOX_OUTPUT_ENVS)


def test_fnox_is_refused_in_the_checkout(no_fnox_in_the_checkout: list[str]) -> None:
    with pytest.raises(AssertionError, match="ran fnox in this checkout"):
        run_fnox(["get", "K"])
    assert no_fnox_in_the_checkout == ["fnox get K"]
    no_fnox_in_the_checkout.clear()
