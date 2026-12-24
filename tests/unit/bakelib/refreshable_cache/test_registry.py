import functools
import inspect
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pytest
from tenacity import stop_after_attempt, wait_fixed

from bake._typer_compat import Abort
from bakelib.refreshable_cache import (
    CacheKwargs,
    CallableFetchFn,
    ChainedCache,
    ChainedCacheKwargs,
    FetchFn,
    FnoxCache,
    KeyringCache,
    MemoryCache,
    NullFetchFn,
    RefreshableCache,
    RefreshableCacheRegistry,
    SecretError,
)
from bakelib.refreshable_cache.cache import CacheEntry, EntryStatus, StoreAction
from bakelib.refreshable_cache.registry import KeysFailedError


def key_fetch(key: str) -> str:
    return f"val-{key}"


class _KeyRegistry(RefreshableCacheRegistry[str]):
    def insert_cache(self, key: str, **kw):
        kw.setdefault("fetch_fn", lambda k=key: key_fetch(k))
        return super().insert_cache(key, **kw)


def make_registry(
    namespace: str,
    *,
    backends: list[type[RefreshableCache]] | None = None,
    **kwargs,
) -> _KeyRegistry:
    if backends is None:
        backends = [MemoryCache]
    defaults: dict = {"cached_type": str}
    defaults.update(kwargs)
    return _KeyRegistry(
        namespace=namespace,
        backends=backends,
        **defaults,
    )


class TestRegistryBuild:
    def test_single_backend_builds_direct_backend(self):
        registry = make_registry("reg-build-single", backends=[MemoryCache])
        cache = registry.insert_cache("k")
        assert isinstance(cache, MemoryCache)
        assert not isinstance(cache, ChainedCache)

    def test_multiple_backends_build_chained_cache(self):
        registry = make_registry("reg-build-chained", backends=[MemoryCache, KeyringCache])
        cache = registry.insert_cache("k")
        assert isinstance(cache, ChainedCache)
        assert [type(b) for b in cache._backends] == [MemoryCache, KeyringCache]

    def test_fnox_backends_build_chained_cache(self):
        registry = make_registry("reg-build-fnox", backends=[MemoryCache, FnoxCache])
        cache = registry.insert_cache("k")
        assert isinstance(cache, ChainedCache)
        assert [type(b) for b in cache._backends] == [MemoryCache, FnoxCache]

    def test_default_backends_is_memory(self):
        registry = RefreshableCacheRegistry(namespace="reg-build-default", cached_type=str)
        cache = registry.insert_cache("k", fetch_fn=lambda: "v")
        assert isinstance(cache, MemoryCache)

    def test_namespace_threaded_to_backend(self):
        registry = make_registry("reg-ns")
        cache = registry.insert_cache("k")
        assert cache._namespace == "reg-ns"


class TestRegistryRegister:
    def test_register_returns_cache_and_keys(self):
        registry = make_registry("reg-keys")
        registry.insert_cache("a")
        registry.insert_cache("b")
        assert set(registry.list_cache_keys()) == {"a", "b"}

    def test_duplicate_register_raises(self):
        registry = make_registry("reg-dup")
        registry.insert_cache("a")
        with pytest.raises(ValueError, match="already registered"):
            registry.insert_cache("a")

    def test_cache_returns_underlying_handle(self):
        registry = make_registry("reg-handle")
        registered = registry.insert_cache("a")
        assert registry.get_cache("a") is registered

    def test_cache_missing_raises(self):
        registry = make_registry("reg-missing")
        with pytest.raises(KeyError, match="not registered"):
            registry.get_cache("nope")

    def test_register_rejects_fetch_fn_with_mismatched_key(self):
        @dataclass(frozen=True)
        class KeyedFetch(FetchFn[str]):
            def __call__(self) -> str:
                return f"v-{self.key}"

        registry = make_registry("reg-key-mismatch")
        with pytest.raises(ValueError, match="does not match key"):
            registry.insert_cache("slot-a", fetch_fn=KeyedFetch(key="slot-b"))


class TestRegistryGetOrRegister:
    def test_registers_when_absent(self):
        registry = make_registry("reg-gor-absent")
        cache = registry.ensure_cache("k", fetch_fn=lambda: "v-k")
        assert "k" in registry
        assert registry.get("k") == "v-k"
        assert registry.get_cache("k") is cache

    def test_returns_existing_when_present(self):
        registry = make_registry("reg-gor-existing")
        first = registry.insert_cache("k", fetch_fn=lambda: "first")
        again = registry.ensure_cache("k", fetch_fn=lambda: "second")
        assert again is first

    def test_idempotent_returns_same_instance(self):
        registry = make_registry("reg-gor-idempotent")
        a = registry.ensure_cache("k", fetch_fn=lambda: "v")
        b = registry.ensure_cache("k", fetch_fn=lambda: "v")
        assert a is b

    def test_existing_fetch_fn_preserved(self):
        registry = make_registry("reg-gor-preserve")
        registry.insert_cache("k", fetch_fn=lambda: "first")
        registry.ensure_cache("k", fetch_fn=lambda: "second")
        assert registry.get("k") == "first"

    def test_preserves_subclass_fetch_fn_default(self):
        # _KeyRegistry injects a key-derived fetch_fn inside register();
        # ensure_cache must forward absent kwargs as absent (not fetch_fn=None),
        # else the subclass default is shadowed.
        registry = make_registry("reg-gor-subclass")
        registry.ensure_cache("k")
        assert registry.get("k") == "val-k"

    def test_signature_matches_insert_cache(self):
        assert inspect.signature(RefreshableCacheRegistry.ensure_cache) == inspect.signature(
            RefreshableCacheRegistry.insert_cache
        )


class TestCacheKwargs:
    """CacheKwargs/ChainedCacheKwargs should stay in sync with cache __init__ signatures."""

    def test_cache_kwargs_matches_refreshable_cache_params(self):
        init_params = set(inspect.signature(RefreshableCache.__init__).parameters)
        kwargs_keys = set(CacheKwargs.__annotations__)

        unexpected = kwargs_keys - init_params
        assert not unexpected, (
            f"CacheKwargs has params RefreshableCache doesn't accept: {sorted(unexpected)}"
        )

        missing = init_params - kwargs_keys - {"self"}
        assert not missing, (
            f"RefreshableCache.__init__ has params missing from CacheKwargs: {sorted(missing)}"
        )

    def test_chained_cache_kwargs_matches_chained_cache_params(self):
        init_params = set(inspect.signature(ChainedCache.__init__).parameters)
        kwargs_keys = set(ChainedCacheKwargs.__annotations__)

        unexpected = kwargs_keys - init_params
        assert not unexpected, (
            f"ChainedCacheKwargs has params ChainedCache doesn't accept: {sorted(unexpected)}"
        )

        missing = init_params - kwargs_keys - {"self"}
        assert not missing, (
            f"ChainedCache.__init__ has params missing from ChainedCacheKwargs: {sorted(missing)}"
        )


class TestRegistryListEntries:
    def test_sorted_key_bool_pairs(self):
        registry = RefreshableCacheRegistry(cached_type=str, namespace="ns")
        registry.insert_cache("b", fetch_fn=lambda: "v")
        registry.insert_cache("a", fetch_fn=lambda: "v")
        assert registry.list_entries() == [("a", False), ("b", False)]

    def test_tracked_status_after_set(self):
        registry = RefreshableCacheRegistry(cached_type=str, namespace="ns")
        registry.insert_cache("k", fetch_fn=lambda: "v")
        registry.set("k", "val")
        assert registry.list_entries() == [("k", True)]


class TestRegistryPolicy:
    def test_ttl_default_inherited_from_registry(self):
        registry = make_registry("reg-ttl-default", ttl=42)
        cache = registry.insert_cache("k")
        assert cache._ttl == 42

    def test_ttl_override_wins(self):
        registry = make_registry("reg-ttl-override", ttl=42)
        cache = registry.insert_cache("k", ttl=7)
        assert cache._ttl == 7
        assert registry.insert_cache("k2")._ttl == 42

    def test_stop_default_inherited_from_registry(self):
        my_stop = stop_after_attempt(5)
        registry = make_registry("reg-stop-default", stop=my_stop)
        cache = registry.insert_cache("k")
        assert cache._stop is my_stop

    def test_stop_override_wins(self):
        registry_stop = stop_after_attempt(5)
        override_stop = stop_after_attempt(9)
        registry = make_registry("reg-stop-override", stop=registry_stop)
        cache = registry.insert_cache("k", stop=override_stop)
        assert cache._stop is override_stop
        assert cache._stop is not registry_stop

    def test_wait_default_inherited_from_registry(self):
        my_wait = wait_fixed(2)
        registry = make_registry("reg-wait-default", wait=my_wait)
        cache = registry.insert_cache("k")
        assert cache._wait is my_wait

    def test_cached_type_override_wins(self):
        registry = make_registry("reg-type", cached_type=str)
        registry.insert_cache("k", cached_type=int, fetch_fn=lambda: 5)
        value = registry.get("k")
        assert value == 5
        assert isinstance(value, int)


class TestRegistryFetchSpec:
    def test_fetch_fn_builds_value(self):
        registry = make_registry("reg-spec-fn")
        registry.insert_cache("alpha", fetch_fn=lambda: "fetched-alpha")
        assert registry.get("alpha") == "fetched-alpha"

    def test_get_returns_cached_without_refetch(self):
        calls = 0

        def fetch() -> str:
            nonlocal calls
            calls += 1
            return "v-k"

        registry = make_registry("reg-spec-cached")
        registry.insert_cache("k", fetch_fn=fetch)
        assert registry.get("k") == "v-k"
        assert registry.get("k") == "v-k"
        assert calls == 1

    def test_register_without_fetch_fn_defaults_to_null(self):
        registry = RefreshableCacheRegistry(
            namespace="reg-spec-none", backends=[MemoryCache], cached_type=str
        )
        cache = registry.insert_cache("k")
        assert cache.get() is None

    def test_subclass_with_fetch_spec_cls_builds_from_key(self):
        built: list[str] = []

        @dataclass(frozen=True)
        class RecordingKeyFetch(FetchFn[str]):
            def __post_init__(self):
                built.append(self.key)

            def __call__(self) -> str:
                return f"fetched-{self.key}"

        class KeyRegistry(RefreshableCacheRegistry[str]):
            def insert_cache(self, key: str, **kw):
                kw.setdefault("fetch_fn", RecordingKeyFetch(key))
                return super().insert_cache(key, **kw)

        registry = KeyRegistry(
            namespace="reg-spec-subclass", backends=[MemoryCache], cached_type=str
        )
        registry.insert_cache("alpha")
        assert built == ["alpha"]
        assert registry.get("alpha") == "fetched-alpha"


class TestRegistryHasValue:
    def test_not_cached_before_get(self):
        registry = make_registry("reg-status-before")
        registry.insert_cache("k")
        assert registry.has_value("k") is False

    def test_cached_after_get(self):
        registry = make_registry("reg-status-after")
        registry.insert_cache("k")
        registry.get("k")
        assert registry.has_value("k") is True

    def test_not_cached_after_delete(self):
        registry = make_registry("reg-status-del")
        registry.insert_cache("k")
        registry.get("k")
        registry.delete("k")
        assert registry.has_value("k") is False

    def test_unregistered_key_raises(self):
        registry = make_registry("reg-status-missing")
        with pytest.raises(KeyError, match="Key 'nope' not registered"):
            registry.has_value("nope")


class TestRegistrySet:
    def test_set_stores_value_visible_to_get(self):
        registry = make_registry("reg-set-value")
        registry.insert_cache("k", fetch_fn=lambda: "fetched")
        registry.set("k", "manual")
        assert registry.get("k") == "manual"

    def test_set_marks_has_value_true(self):
        registry = make_registry("reg-set-has-value")
        registry.insert_cache("k")
        assert registry.has_value("k") is False
        registry.set("k", "manual")
        assert registry.has_value("k") is True

    def test_set_missing_key_raises(self):
        registry = make_registry("reg-set-missing")
        with pytest.raises(KeyError, match="not registered"):
            registry.set("nope", "manual")


class TestRegistryMutation:
    def test_delete_clears_value(self):
        registry = make_registry("reg-delete")
        registry.insert_cache("k")
        registry.get("k")
        assert registry.has_value("k") is True
        registry.delete("k")
        assert registry.has_value("k") is False

    def test_delete_missing_key_raises(self):
        registry = make_registry("reg-delete-missing")
        with pytest.raises(KeyError, match="not registered"):
            registry.delete("nope")

    def test_delete_all_clears_all(self):
        registry = make_registry("reg-delete-all")
        registry.insert_cache("a")
        registry.insert_cache("b")
        registry.get("a")
        registry.get("b")
        registry.delete_all()
        assert registry.has_value("a") is False
        assert registry.has_value("b") is False
        assert set(registry.list_cache_keys()) == {"a", "b"}

    def test_refresh_forces_refetch(self):
        calls = 0

        def counting_fetch() -> str:
            nonlocal calls
            calls += 1
            return f"v{calls}-k"

        registry = make_registry("reg-refresh")
        registry.insert_cache("k", fetch_fn=counting_fetch)
        assert registry.get("k") == "v1-k"
        assert registry.refresh("k") == "v2-k"
        assert registry.get("k") == "v2-k"

    def test_refresh_all_refreshes_each(self):
        calls = 0

        def counting_fetch() -> str:
            nonlocal calls
            calls += 1
            return f"v{calls}"

        registry = make_registry("reg-refresh-all")
        registry.insert_cache("a", fetch_fn=counting_fetch)
        registry.insert_cache("b", fetch_fn=counting_fetch)
        registry.get("a")
        registry.get("b")
        assert calls == 2
        registry.refresh_all()
        assert calls == 4
        assert registry.has_value("a") is True
        assert registry.has_value("b") is True

    def test_refresh_all_warns_of_a_declined_key_and_raises_the_failures(
        self, capsys: pytest.CaptureFixture[str]
    ):
        class Offline(CallableFetchFn[str]):
            def check_fetch(self) -> None:
                raise SecretError("offline")

        registry = make_registry("reg-refresh-each")
        registry.insert_cache("typed", fetch_fn=NullFetchFn("typed"))
        assert registry.refresh_all() == []
        assert "'typed' not refreshed" in capsys.readouterr().err

        registry.insert_cache("bad", fetch_fn=Offline("bad", fetch=lambda: "fake"))
        with pytest.raises(KeysFailedError, match="Could not refresh 1 of 2 secrets"):
            registry.refresh_all()

    def test_refresh_all_stops_at_an_abort(self):
        fetched: list[str] = []

        def fetch(key: str) -> str:
            fetched.append(key)
            if key == "b":
                raise Abort()
            return key

        registry = make_registry("reg-refresh-abort")
        for key in ("a", "b", "c"):
            registry.insert_cache(
                key, fetch_fn=CallableFetchFn(key, fetch=functools.partial(fetch, key))
            )
        with pytest.raises(Abort):
            registry.refresh_all()
        assert fetched == ["a", "b"]

    def test_refresh_all_names_a_foreign_error_by_type_and_goes_on(self):
        fake_secret = "fake-value-7f3a"
        fetched: list[str] = []

        def fetch(key: str) -> str:
            fetched.append(key)
            if key == "b":
                raise RuntimeError(fake_secret)
            return "new"

        registry = make_registry("reg-refresh-foreign")
        for key in ("a", "b", "c"):
            registry.insert_cache(
                key, fetch_fn=CallableFetchFn(key, fetch=functools.partial(fetch, key))
            )
            registry.set(key, "old")
        with pytest.raises(KeysFailedError) as caught:
            registry.refresh_all()
        message = caught.value.format_message()
        assert message == "Could not refresh 1 of 3 secrets.\nb: RuntimeError"
        assert fake_secret not in "".join(traceback.format_exception(caught.value))
        assert fetched == ["a", "b", "c"]
        assert [registry.get(key) for key in "abc"] == ["new", "old", "new"]

    def test_refresh_all_gives_a_declined_key_its_own_reason_when_a_failed_key_shares_it(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ):
        cause = "store: locked"

        def fail() -> str:
            raise SecretError(cause, store_causes=[cause])

        registry = make_registry("reg-refresh-shared-cause")
        registry.insert_cache("a", fetch_fn=NullFetchFn("a"))
        registry.insert_cache("b", fetch_fn=fail)
        unreadable = EntryStatus(stored=False, typed=False, unreadable_causes=(cause,))
        monkeypatch.setattr(MemoryCache, "status", lambda _: unreadable)
        with pytest.raises(KeysFailedError, match=f"b: {cause}"):
            registry.refresh_all()
        assert f"the store cannot be read. {cause}\n" in capsys.readouterr().err

    def test_unregister_removes_handle_and_value(self):
        registry = make_registry("reg-unregister")
        registry.insert_cache("k")
        registry.get("k")
        registry.remove_cache("k")
        assert "k" not in registry
        with pytest.raises(KeyError, match="not registered"):
            registry.has_value("k")
        with pytest.raises(KeyError, match="not registered"):
            registry.get_cache("k")

    def test_unregister_clears_cached_value(self):
        registry = make_registry("reg-unregister-value")
        cache = registry.insert_cache("k")
        registry.get("k")
        assert cache.has_value() is True
        registry.remove_cache("k")
        assert cache.has_value() is False

    def test_unregister_missing_raises(self):
        registry = make_registry("reg-unregister-missing")
        with pytest.raises(KeyError, match="not registered"):
            registry.remove_cache("nope")


class TestRegistryHeterogeneousFetch:
    def test_entries_use_different_fetch_sources_and_arg_shapes(self):
        def two_arg_fetcher(project_id: str, secret_id: str) -> str:
            return f"{project_id}:{secret_id}"

        def one_arg_fetcher(name: str) -> str:
            return f"env-{name}"

        registry = make_registry("reg-hetero-src")
        registry.insert_cache("a")
        registry.insert_cache("b", fetch_fn=lambda: two_arg_fetcher("proj-1", "secret-b"))
        registry.insert_cache("c", fetch_fn=lambda: one_arg_fetcher("API_TOKEN"))

        assert registry.get("a") == "val-a"
        assert registry.get("b") == "proj-1:secret-b"
        assert registry.get("c") == "env-API_TOKEN"

    def test_fetch_fn_override_is_used(self):
        registry = make_registry("reg-hetero-ignore")
        registry.insert_cache("a", fetch_fn=lambda: "override-only")
        assert registry.get("a") == "override-only"

    def test_subclass_branches_on_key_for_different_sources(self):
        def branching_fetch(key: str) -> str:
            if key.startswith("sm/"):
                return f"secret-manager:{key}"
            if key.startswith("env/"):
                return f"env-var:{key}"
            return f"default:{key}"

        class BranchingRegistry(RefreshableCacheRegistry[str]):
            def insert_cache(self, key: str, **kw):
                kw.setdefault("fetch_fn", lambda k=key: branching_fetch(k))
                return super().insert_cache(key, **kw)

        registry = BranchingRegistry(
            namespace="reg-hetero-branch", backends=[MemoryCache], cached_type=str
        )
        registry.insert_cache("sm/db")
        registry.insert_cache("env/API")
        registry.insert_cache("plain")

        assert registry.get("sm/db") == "secret-manager:sm/db"
        assert registry.get("env/API") == "env-var:env/API"
        assert registry.get("plain") == "default:plain"

    def test_two_arg_fetcher_via_functools_partial(self):
        def get_secret(project_id: str, secret_id: str) -> str:
            return f"{project_id}/{secret_id}"

        registry = make_registry("reg-hetero-partial")
        registry.insert_cache(
            "db",
            fetch_fn=functools.partial(get_secret, project_id="proj-1", secret_id="db"),
        )
        assert registry.get("db") == "proj-1/db"


@pytest.mark.parametrize(
    ("backends", "name"),
    [
        ([KeyringCache], "the system keyring"),
        ([MemoryCache, KeyringCache], "the system keyring"),
        ([MemoryCache], "MemoryCache"),
    ],
)
def test_store_name_is_that_of_the_store_that_lasts(
    backends: list[type[RefreshableCache]], name: str
) -> None:
    cache = make_registry("reg-store-name", backends=backends).insert_cache("k")
    assert cache.store_name() == name


@pytest.fixture
def refused_fnox(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", pytest.fail)


@pytest.fixture
def file_backend(tmp_path: Path) -> tuple[type[RefreshableCache], Path, list[str]]:
    store = tmp_path / "store.json"
    calls: list[str] = []

    class FileCache(RefreshableCache[str]):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            calls.append("init")
            super().__init__(*args, **kwargs)

        def _get_entry(self) -> CacheEntry[str] | None:
            calls.append("get")
            return self._deserialize_entry(store.read_bytes()) if store.exists() else None

        def set(self, value: str) -> None:
            calls.append("set")
            store.write_bytes(self._serialize_entry(value))

        def delete(self) -> None:
            calls.append("delete")
            store.unlink(missing_ok=True)

        def check_usable(self, action: StoreAction) -> None:
            calls.append(f"check {action}")

    return FileCache, store, calls


def _use_every_action(registry: RefreshableCacheRegistry[str]) -> None:
    cache = registry.insert_cache("k", fetch_fn=lambda: "fake-fetched")
    assert registry.get("k") == "fake-fetched"
    registry.set("k", "fake-typed")
    assert registry.get("k") == "fake-typed"
    assert registry.refresh("k") == "fake-fetched"
    assert registry.refresh_all() == ["k"]
    assert registry.list_entries() == [("k", True)]
    assert cache.status().stored
    registry.check_delete_all()
    registry.delete("k")
    assert not registry.has_value("k")
    registry.remove_cache("k")


@pytest.mark.usefixtures("refused_fnox")
class TestRegistryCacheMode:
    @pytest.mark.parametrize("with_memory", [True, False])
    def test_memory_never_calls_a_custom_backend(
        self,
        file_backend: tuple[type[RefreshableCache], Path, list[str]],
        with_memory: bool,
    ) -> None:
        backend, store, calls = file_backend
        backends = [MemoryCache, backend] if with_memory else [backend]
        registry = RefreshableCacheRegistry[str](
            namespace="reg-mode-memory", backends=backends, cached_type=str, cache_mode="memory"
        )
        _use_every_action(registry)
        assert calls == []
        assert not store.exists()

    def test_persistent_is_the_default_and_calls_a_custom_backend(
        self, file_backend: tuple[type[RefreshableCache], Path, list[str]]
    ) -> None:
        backend, store, _ = file_backend
        registry = RefreshableCacheRegistry[str](
            namespace="reg-mode-default", backends=[backend], cached_type=str
        )
        registry.insert_cache("k", fetch_fn=lambda: "fake-fetched")
        assert registry.get("k") == "fake-fetched"
        assert "fake-fetched" in store.read_text()

    def test_memory_drops_the_built_in_stores_and_the_class_backends(self) -> None:
        class StoringRegistry(RefreshableCacheRegistry[str]):
            _backends: ClassVar = [MemoryCache, KeyringCache, FnoxCache]

        registry = StoringRegistry(cached_type=str, cache_mode="memory")
        assert registry.backends == [MemoryCache]
        assert StoringRegistry(cached_type=str).backends == [MemoryCache, KeyringCache, FnoxCache]

    def test_memory_keeps_a_custom_backend_that_says_it_is_not_persistent(
        self, file_backend: tuple[type[RefreshableCache], Path, list[str]]
    ) -> None:
        backend, _, _ = file_backend
        passing = type("PassingCache", (backend,), {"persistent": False})
        registry = RefreshableCacheRegistry[str](
            backends=[passing, KeyringCache], cached_type=str, cache_mode="memory"
        )
        assert registry.backends == [passing]

    @pytest.mark.parametrize("mode", ["", "Memory", "memory ", "disk", None])
    def test_an_invalid_mode_is_refused(self, mode: Any) -> None:
        with pytest.raises(ValueError, match="cache_mode must be 'persistent' or 'memory', not"):
            RefreshableCacheRegistry[str](cached_type=str, cache_mode=mode)

    def test_the_environment_does_not_change_the_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("BAKE_SECRET_CACHE_MODE", "memory")
        registry = RefreshableCacheRegistry[str](backends=[KeyringCache], cached_type=str)
        assert registry.backends == [KeyringCache]
