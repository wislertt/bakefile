from collections.abc import Callable, KeysView
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, TypeVar, get_args

from bake._typer_compat import Abort
from bake.ui import console
from bakelib.refreshable_cache.cache import (
    DEFAULT_NAMESPACE,
    CacheKwargs,
    ChainedCache,
    ChainedCacheKwargs,
    MemoryCache,
    RefreshableCache,
    _safe_reason,
)
from bakelib.refreshable_cache.utils import FetchDeclinedError, FetchFn, NullFetchFn, SecretError

if TYPE_CHECKING:
    from tenacity.stop import StopBaseT
    from tenacity.wait import WaitBaseT

T = TypeVar("T")

CacheMode = Literal["persistent", "memory"]


def _drop_none(**kwargs: Any) -> dict[str, Any]:
    return {k: v for k, v in kwargs.items() if v is not None}


class KeysFailedError(SecretError):
    def __init__(self, summary: str, failures: dict[str, SecretError]) -> None:
        lines = [f"{key}: {error.format_message()}" for key, error in failures.items()]
        causes = [cause for error in failures.values() for cause in error.store_causes]
        super().__init__("\n".join([summary, *lines]), store_causes=causes)
        self.summary = summary
        self.failures = failures
        commands = [command for error in failures.values() for command in error.debug_commands]
        self.debug_commands = tuple(dict.fromkeys(commands))

    def without_hint(self) -> "KeysFailedError":
        failures = {key: error.without_hint() for key, error in self.failures.items()}
        return KeysFailedError(self.summary, failures)


class RefreshableCacheRegistry(Generic[T]):
    _backends: ClassVar[list[type[RefreshableCache[Any]]]] = [MemoryCache]
    namespace: str = DEFAULT_NAMESPACE
    ttl: float | None = None
    stop: "StopBaseT | None" = None
    wait: "WaitBaseT | None" = None
    cached_type: Any = None

    def __init__(
        self,
        *,
        namespace: str | None = None,
        backends: list[type[RefreshableCache[Any]]] | None = None,
        ttl: float | None = None,
        stop: "StopBaseT | None" = None,
        wait: "WaitBaseT | None" = None,
        cached_type: Any = None,
        cache_mode: CacheMode = "persistent",
    ) -> None:
        if cache_mode not in get_args(CacheMode):
            raise ValueError(f"cache_mode must be 'persistent' or 'memory', not {cache_mode!r}")
        if namespace is not None:
            self.namespace = namespace
        self.backends = backends if backends is not None else self.__class__._backends
        if cache_mode == "memory":
            self.backends = [b for b in self.backends if not b.persistent] or [MemoryCache]
        if ttl is not None:
            self.ttl = ttl
        if stop is not None:
            self.stop = stop
        if wait is not None:
            self.wait = wait
        if cached_type is not None:
            self.cached_type = cached_type
        self._caches: dict[str, RefreshableCache[T]] = {}
        #: Called with each value read or fetched, by the caches inserted after it is set.
        self.on_value: Callable[[T], None] | None = None
        #: Changes each fetched value before it is saved, in the caches inserted after it is set.
        self.clean_fetched: Callable[[T], T] | None = None

    # ── Handle (cache repo) ──

    def insert_cache(
        self,
        key: str,
        *,
        fetch_fn: Callable[[], T] | FetchFn[T] | None = None,
        ttl: float | None = None,
        stop: "StopBaseT | None" = None,
        wait: "WaitBaseT | None" = None,
        cached_type: Any = None,
    ) -> RefreshableCache[T]:
        if key in self._caches:
            msg = f"Key '{key}' already registered; call remove_cache() first"
            raise ValueError(msg)
        if fetch_fn is None:
            fetch_fn = NullFetchFn(key)
        cache = self._build_cache(
            key=key, fetch_fn=fetch_fn, ttl=ttl, stop=stop, wait=wait, cached_type=cached_type
        )
        cache.on_value = self.on_value
        cache.clean_fetched = self.clean_fetched
        self._caches[key] = cache
        return cache

    def ensure_cache(
        self,
        key: str,
        *,
        fetch_fn: Callable[[], T] | FetchFn[T] | None = None,
        ttl: float | None = None,
        stop: "StopBaseT | None" = None,
        wait: "WaitBaseT | None" = None,
        cached_type: Any = None,
    ) -> RefreshableCache[T]:
        existing = self._caches.get(key)
        if existing is not None:
            return existing
        return self.insert_cache(
            key,
            **_drop_none(fetch_fn=fetch_fn, ttl=ttl, stop=stop, wait=wait, cached_type=cached_type),
        )

    def remove_cache(self, key: str) -> None:
        try:
            cache = self._caches.pop(key)
        except KeyError:
            msg = f"Key '{key}' not registered"
            raise KeyError(msg) from None
        cache.delete()

    def get_cache(self, key: str) -> RefreshableCache[T]:
        try:
            return self._caches[key]
        except KeyError:
            msg = f"Key '{key}' not registered"
            raise KeyError(msg) from None

    def list_cache_keys(self) -> KeysView[str]:
        return self._caches.keys()

    def __contains__(self, key: object) -> bool:
        return key in self._caches

    # ── Value ──

    def get(self, key: str) -> T:
        return self.get_cache(key).get()

    def set(self, key: str, value: T) -> None:
        self.get_cache(key).set(value)

    def delete(self, key: str) -> None:
        self.get_cache(key).delete()

    def delete_all(self) -> None:
        self._delete_each(self.delete)

    def check_delete_all(self) -> None:
        self._delete_each(self._check_delete)

    def _check_delete(self, key: str) -> None:
        cache = self.get_cache(key)
        cache.check_usable("delete")
        cache.check_can_write("delete")

    def _delete_each(self, delete: Callable[[str], None]) -> None:
        failures: dict[str, SecretError] = {}
        for key in self._caches:
            try:
                delete(key)
            except Exception as e:
                failures[key] = SecretError(_safe_reason(e))
        self._raise_failures("delete", failures)

    def refresh(self, key: str) -> T:
        return self.get_cache(key).refresh()

    def check_refresh(self, key: str) -> None:
        self.get_cache(key).check_refresh()

    def refresh_all(self) -> list[str]:
        refreshed: list[str] = []
        declined: list[FetchDeclinedError] = []
        failures: dict[str, SecretError] = {}
        for key in self._caches:
            try:
                self.refresh(key)
            except FetchDeclinedError as e:
                declined.append(e)
            except SecretError as e:
                failures[key] = e
            except Abort:
                raise
            except Exception as e:
                failures[key] = SecretError(type(e).__name__)
            else:
                refreshed.append(key)
        for error in declined:
            console.warning(error.format_message(), **console.VERBATIM)
        self._raise_failures("refresh", failures)
        return refreshed

    def has_value(self, key: str) -> bool:
        return self.get_cache(key).has_value()

    def list_entries(self) -> list[tuple[str, bool]]:
        return sorted((key, self.has_value(key)) for key in self._caches)

    # ── Internal ──

    def _raise_failures(self, action: str, failures: dict[str, SecretError]) -> None:
        if not failures:
            return
        summary = f"Could not {action} {len(failures)} of {len(self._caches)} secrets."
        raise KeysFailedError(summary, failures)

    def _build_cache(
        self,
        key: str,
        fetch_fn: Callable[[], T] | FetchFn[T],
        ttl: float | None,
        stop: "StopBaseT | None",
        wait: "WaitBaseT | None",
        cached_type: Any,
    ) -> RefreshableCache[T]:
        kwargs: CacheKwargs = {
            "key": key,
            "fetch_fn": fetch_fn,
            "ttl": ttl if ttl is not None else self.ttl,
            "namespace": self.namespace,
            "stop": stop if stop is not None else self.stop,
            "wait": wait if wait is not None else self.wait,
            "cached_type": cached_type if cached_type is not None else self.cached_type,
        }
        if len(self.backends) == 1:
            return self.backends[0](**kwargs)
        chained_kwargs: ChainedCacheKwargs = {**kwargs, "backends": self.backends}
        return ChainedCache(**chained_kwargs)
