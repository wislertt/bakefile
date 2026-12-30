import functools
import inspect
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, ParamSpec, TypeVar

from pydantic import BaseModel, TypeAdapter
from typing_extensions import TypedDict

from bake._typer_compat import Exit
from bake.ui import console
from bake.ui.run.result import RunError
from bakelib.refreshable_cache.utils import (
    FetchDeclinedError,
    FetchFn,
    NoValueError,
    NullFetchFn,
    RefreshNeededError,
    SecretError,
    UserInputFetchFn,
    empty_in_remote_error,
    empty_value_error,
)

if TYPE_CHECKING:
    from tenacity.stop import StopBaseT
    from tenacity.wait import WaitBaseT


logger = logging.getLogger(__name__)

P = ParamSpec("P")
F = TypeVar("F", bound=Callable[..., Any])
T = TypeVar("T")
CachedT = TypeVar("CachedT")


StoreAction = Literal["save", "delete"]


class CacheEntry(BaseModel, Generic[CachedT]):
    """Cache entry containing the cached value and timestamp."""

    value: CachedT
    timestamp: float


@dataclass(frozen=True)
class EntryStatus:
    stored: bool
    typed: bool
    unreadable_causes: tuple[str, ...]
    expired: bool = False


class _BackendsFailedError(SecretError):
    def __init__(self, action: str, key: str, causes: list[str]) -> None:
        super().__init__(f"Could not {action} '{key}'. {'; '.join(causes)}", store_causes=causes)


def _safe_reason(error: Exception) -> str:
    # pre-3.15-lazy
    from keyring.errors import KeyringError

    # any other exception's text may hold a secret value
    text = str(error) if isinstance(error, SecretError | KeyringError | OSError) else ""
    return text if text.strip() else type(error).__name__


def _is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value)


def _is_null_entry(data: bytes) -> bool:
    try:
        return CacheEntry[Any].model_validate_json(data).value is None
    except ValueError:
        return False


DEFAULT_NAMESPACE = "bakelib.refreshable_cache"


class CacheKwargs(TypedDict):
    # RefreshableCache.__init__ params forwarded by registry._build_cache();
    # drift-guarded by tests/unit/bakelib/refreshable_cache/test_registry.py.
    key: str
    fetch_fn: Callable[[], Any] | FetchFn[Any]
    ttl: float | None
    namespace: str | None
    stop: "StopBaseT | None"
    wait: "WaitBaseT | None"
    cached_type: Any


class ChainedCacheKwargs(CacheKwargs):
    # ChainedCache.__init__ adds backends; same drift test as CacheKwargs.
    backends: "list[type[RefreshableCache[Any]]]"


class RefreshableCache(ABC, Generic[CachedT]):
    """Cache that can be refreshed when values expire or become invalid."""

    RefreshNeededError: type[RefreshNeededError] = RefreshNeededError
    persistent: ClassVar[bool] = True
    _warned_causes: ClassVar[set[str]] = set()

    def __init__(
        self,
        key: str,
        fetch_fn: "Callable[[], CachedT] | FetchFn[CachedT]",
        ttl: float | None = None,
        namespace: str | None = None,
        stop: "StopBaseT | None" = None,
        wait: "WaitBaseT | None" = None,
        cached_type: Any = None,
    ) -> None:
        # pre-3.15-lazy
        from tenacity import stop_after_attempt, wait_none

        if isinstance(fetch_fn, FetchFn) and fetch_fn.key != key:
            raise ValueError(f"fetch_fn.key '{fetch_fn.key}' does not match key '{key}'")
        self._key = key
        self._fetch_fn = fetch_fn
        self._ttl = ttl
        self._namespace = namespace if namespace is not None else DEFAULT_NAMESPACE
        self._stop = stop if stop is not None else stop_after_attempt(2)
        self._wait = wait if wait is not None else wait_none()

        # Determine cached type: explicit cached_type or infer from fetch_fn
        if cached_type is not None:
            return_type = cached_type
        else:
            return_type = inspect.signature(fetch_fn).return_annotation
            if return_type is inspect.Parameter.empty:
                msg = "fetch_fn must have a return type annotation or cached_type must be provided"
                raise TypeError(msg)

        self._adapter = TypeAdapter(CacheEntry[return_type])
        self.on_value: Callable[[CachedT], None] | None = None
        self._while_fetching: Callable[[], AbstractContextManager[object]] = nullcontext
        self._while_saving: Callable[[], AbstractContextManager[object]] = nullcontext

    def _report_value(self, value: CachedT) -> None:
        if self.on_value is not None and not _is_empty(value):
            self.on_value(value)

    def store_name(self) -> str:
        return type(self).__name__

    def _get_full_key(self) -> str:
        return f"{self._namespace}:{self._key}"

    def _refuse_empty(self, value: CachedT) -> None:
        if _is_empty(value):
            raise empty_value_error(self._key)

    def _serialize_entry(self, value: CachedT) -> bytes:
        self._refuse_empty(value)
        entry = CacheEntry(value=value, timestamp=time.time())
        try:
            # pydantic's warnings quote the value
            data = self._adapter.dump_json(entry, warnings=False)
            self._adapter.validate_json(data)
        except Exception as e:
            msg = f"the value for '{self._key}' does not fit its cached type ({_safe_reason(e)})"
            raise SecretError(msg) from None
        return data

    def _deserialize_entry(self, data: bytes) -> CacheEntry[CachedT]:
        try:
            return self._adapter.validate_json(data)
        except Exception as e:
            if _is_null_entry(data):
                return CacheEntry[Any](value=None, timestamp=0)
            msg = (
                f"the saved entry for '{self._key}' is not in bake's format ({_safe_reason(e)}). "
                f"Delete it with `bake secret del {self._key}`"
            )
            raise SecretError(msg) from None

    def _is_expired(self, timestamp: float) -> bool:
        if self._ttl is None:
            return False
        return time.time() - timestamp > self._ttl

    def get(self) -> CachedT:
        cached, unreadable_causes = self._read_with_causes()
        if cached is None:
            logger.debug(f"Cache miss for key '{self._key}', fetching value")
            return self._fetch(unreadable_causes)
        self._report_value(cached.value)
        if self._is_expired(cached.timestamp):
            logger.debug(f"Cache expired for key '{self._key}', fetching fresh value")
            return self._fetch(unreadable_causes)
        value = cached.value
        type_name = type(value).__name__
        detail = f", len={len(value)}" if isinstance(value, str) else ""
        logger.debug(f"Cache hit for key '{self._key}' (type={type_name}{detail})")
        return value

    def has_value(self) -> bool:
        return self._read_entry() is not None

    def status(self) -> EntryStatus:
        entry, status = self._read_status()
        if entry is not None:
            self._report_value(entry.value)
        return status

    def presence(self) -> EntryStatus:
        # in GitHub Actions, reporting a value prints it in a mask command
        return self._read_status()[1]

    def _read_status(self) -> tuple[CacheEntry[CachedT] | None, EntryStatus]:
        try:
            entry, causes = self._read_with_causes()
        except Exception as e:
            entry, causes = None, [self._name_failure(e)]
        status = EntryStatus(
            stored=entry is not None,
            typed=self._is_typed(),
            unreadable_causes=tuple(causes),
            expired=entry is not None and self._is_expired(entry.timestamp),
        )
        return entry, status

    def can_fetch(self) -> bool:
        fetch_fn = self._fetch_fn
        can_ask = isinstance(fetch_fn, UserInputFetchFn) and fetch_fn.can_answer()
        return can_ask or not self._is_typed()

    def _is_typed(self) -> bool:
        return isinstance(self._fetch_fn, NullFetchFn | UserInputFetchFn)

    def _read_with_causes(self) -> tuple[CacheEntry[CachedT] | None, list[str]]:
        return self._read_entry(), []

    def _read_entry(self) -> CacheEntry[CachedT] | None:
        entry = self._get_entry()
        # an older bake stored empty values
        return None if entry is None or _is_empty(entry.value) else entry

    def _only_fetch(self, fetch: Callable[[], T]) -> T:
        try:
            with self._while_fetching():
                return fetch()
        except (SystemExit, Exit, RunError) as e:  # NOSONAR
            # sys.exit(0) would pass for success, and an exit message may hold a value
            stop = type(e).__name__
            msg = f"Could not fetch '{self._key}': its fetch function raised {stop}"
            raise SecretError(msg) from None

    def _call_fetch_fn(self, fetched: Callable[[], CachedT] | None = None) -> CachedT:
        value = fetched() if fetched else self._only_fetch(self._fetch_fn)
        self._report_value(value)
        return value

    def _fetch(self, unreadable_causes: list[str]) -> CachedT:
        """Fetch value from source and cache it."""
        logger.debug(f"Fetching value for key '{self._key}'")
        value = self._call_fetch_fn()
        if _is_empty(value):
            logger.debug(f"Fetched no value for key '{self._key}', storing nothing")
            if not self._is_typed():
                self._warn_once("Saved value not read, nothing fetched.", unreadable_causes)
            return value
        try:
            self._save(value)
        except Exception as e:
            self._warn_not_saved(e)
        else:
            self._warn_once("Saved value not read, so it was fetched again.", unreadable_causes)
        return value

    def _save(self, value: CachedT) -> None:
        self.set(value)

    def _name_failure(self, error: Exception) -> str:
        return f"{type(self).__name__}: {_safe_reason(error)}"

    def _warn_not_saved(self, error: Exception) -> None:
        if isinstance(error, _BackendsFailedError):
            causes = error.store_causes
        else:
            causes = (self._name_failure(error),)
        self._warn_once("Fetched value not saved.", causes)

    def _warn_once(self, what: str, causes: Iterable[str]) -> None:
        for cause in causes:
            if cause not in self._warned_causes:
                self._warned_causes.add(cause)
                console.warning(f"{what} {cause}", **console.VERBATIM)

    def _delete_before_retry(self) -> None:
        try:
            self.delete()
        except Exception as e:
            logger.debug(f"Delete failed for key '{self._key}', retrying: {_safe_reason(e)}")

    def refresh(self) -> CachedT:
        """Force refresh: fetch fresh value, then replace the cached one."""
        self.check_refresh()
        return self._finish_refresh()

    def _finish_refresh(self, fetched: Callable[[], CachedT] | None = None) -> CachedT:
        value = self._fetch_for_refresh(fetched)
        with self._while_saving():
            self.set(value)
        return value

    def check_refresh(self) -> None:
        if not self.can_fetch():
            # fetches nothing, so it raises just as refresh() would
            self._fetch_for_refresh()
        self.check_usable("save")
        self.check_fetch()

    def check_fetch(self) -> None:
        if isinstance(self._fetch_fn, FetchFn):
            self._fetch_fn.check_fetch()

    def check_usable(self, action: StoreAction) -> None:
        # a damaged entry must pass, since a save or a delete repairs it
        pass

    def check_can_write(self, action: StoreAction) -> None:
        # for a dry run only: the system can refuse this check and still take the real write
        pass

    def _fetch_for_refresh(self, fetched: Callable[[], CachedT] | None = None) -> CachedT:
        advice = hint = hint_when_stored = None
        try:
            value = self._call_fetch_fn(fetched)
        except NoValueError as e:
            if e.key != self._key:
                raise
            value, advice = None, e.reason
        except FetchDeclinedError as e:
            value = None
            hint, hint_when_stored = e.hint, e.hint_when_stored
        if value is not None and not _is_empty(value):
            return value
        if value is not None:
            advice = empty_in_remote_error(self._key).reason
            lifetime = "" if self._ttl is None else " until it expires"
            hint_when_stored = (
                f"The saved copy stays in use{lifetime}. "
                f"To drop it now, run `bake secret del {self._key}`."
            )
        raise self._declined_refresh(advice, hint, hint_when_stored)

    def _declined_refresh(
        self, advice: str | None, hint: str | None, hint_when_stored: str | None
    ) -> FetchDeclinedError:
        status = self.status()
        if status.expired:
            expired = f"The saved copy of '{self._key}' has expired and is no longer used."
            hint = f"{expired}\n{hint}" if hint else expired
        elif status.stored and hint_when_stored:
            hint = hint_when_stored
        if hint is None and not status.stored and not self.can_fetch():
            hint = f"Run `bake secret set {self._key}` to save a value."
        causes = status.unreadable_causes
        if causes:
            outcome = f", and the store cannot be read. {'; '.join(causes)}"
        else:
            in_use = status.stored and not status.expired
            outcome = ", so any saved copy is kept." if in_use else "."
        return FetchDeclinedError(
            self._key,
            f"Secret '{self._key}' not refreshed: nothing was fetched{outcome}",
            advice=advice,
            hint=None if causes else hint,
            store_causes=causes,
            stored=status.stored,
            expired=status.expired,
        )

    def catch_refresh(self, func: Callable[P, T]) -> Callable[P, T]:
        # pre-3.15-lazy
        from tenacity import retry, retry_if_exception_type

        @functools.wraps(func)
        @retry(
            stop=self._stop,
            wait=self._wait,
            retry=retry_if_exception_type(self.RefreshNeededError),
            reraise=True,
        )
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            try:
                return func(*args, **kwargs)
            except self.RefreshNeededError:
                self._delete_before_retry()
                raise

        return wrapper

    def acatch_refresh(
        self, func: Callable[P, Awaitable[T]]
    ) -> Callable[P, Coroutine[Any, Any, T]]:
        # pre-3.15-lazy
        from tenacity import retry, retry_if_exception_type

        @functools.wraps(func)
        @retry(
            stop=self._stop,
            wait=self._wait,
            retry=retry_if_exception_type(self.RefreshNeededError),
            reraise=True,
        )
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            try:
                return await func(*args, **kwargs)
            except self.RefreshNeededError:
                self._delete_before_retry()
                raise

        return wrapper

    @abstractmethod
    def _get_entry(self) -> CacheEntry[CachedT] | None: ...

    @abstractmethod
    def set(self, value: CachedT) -> None: ...

    @abstractmethod
    def delete(self) -> None: ...


class KeyringCache(RefreshableCache[CachedT]):
    """Cache using system keyring for persistent storage."""

    def store_name(self) -> str:
        return "the system keyring"

    def _get_entry(self) -> CacheEntry[CachedT] | None:
        logger.debug(
            f"KeyringCache: getting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        # pre-3.15-lazy
        import keyring as kr

        data = kr.get_password(self._namespace, self._key)
        if data is None:
            logger.debug(
                f"KeyringCache: cache miss for namespace='{self._namespace}', key='{self._key}'"
            )
            return None
        logger.debug(
            f"KeyringCache: cache hit for namespace='{self._namespace}', key='{self._key}'"
        )
        return self._deserialize_entry(data.encode())

    def set(self, value: CachedT) -> None:
        logger.debug(
            f"KeyringCache: setting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        # pre-3.15-lazy
        import keyring as kr

        data = self._serialize_entry(value).decode()
        kr.set_password(self._namespace, self._key, data)
        logger.debug(
            f"KeyringCache: successfully set entry for "
            f"namespace='{self._namespace}', key='{self._key}'"
        )

    def delete(self) -> None:
        logger.debug(
            f"KeyringCache: deleting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        # pre-3.15-lazy
        import keyring as kr
        from keyring.errors import PasswordDeleteError

        try:
            kr.delete_password(self._namespace, self._key)
            logger.debug(
                "KeyringCache: successfully deleted entry for "
                f"namespace='{self._namespace}', key='{self._key}'"
            )
        except PasswordDeleteError:
            # keyring raises the same error for a missing entry and a refused delete
            if self._may_have_entry():
                raise
            logger.debug(
                "KeyringCache: entry not found for deletion "
                f"(namespace='{self._namespace}', key='{self._key}')"
            )

    def check_usable(self, action: StoreAction) -> None:
        _ = action
        # pre-3.15-lazy
        import keyring as kr

        kr.get_password(self._namespace, self._key)

    def _may_have_entry(self) -> bool:
        # pre-3.15-lazy
        import keyring as kr

        try:
            return kr.get_password(self._namespace, self._key) is not None
        except Exception:
            return True


class MemoryCache(RefreshableCache[CachedT]):
    """In-memory cache for ephemeral storage."""

    persistent: ClassVar[bool] = False
    _storage: ClassVar[dict[str, CacheEntry[Any]]] = {}

    def _get_entry(self) -> CacheEntry[CachedT] | None:
        logger.debug(
            f"MemoryCache: getting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        entry = self._storage.get(self._get_full_key())
        if entry is None:
            logger.debug(
                f"MemoryCache: cache miss for namespace='{self._namespace}', key='{self._key}'"
            )
            return None
        logger.debug(f"MemoryCache: cache hit for namespace='{self._namespace}', key='{self._key}'")
        return entry

    def set(self, value: CachedT) -> None:
        logger.debug(
            f"MemoryCache: setting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        self._refuse_empty(value)
        self._storage[self._get_full_key()] = CacheEntry(value=value, timestamp=time.time())
        logger.debug(
            f"MemoryCache: successfully set entry for "
            f"namespace='{self._namespace}', key='{self._key}'"
        )

    def delete(self) -> None:
        logger.debug(
            f"MemoryCache: deleting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        self._storage.pop(self._get_full_key(), None)
        logger.debug(
            f"MemoryCache: successfully deleted entry for namespace='"
            f"{self._namespace}', key='{self._key}'"
        )

    def _restore(self, entry: CacheEntry[CachedT] | None) -> None:
        if entry is None:
            self.delete()
        else:
            self._storage[self._get_full_key()] = entry


class ChainedCache(RefreshableCache[CachedT]):
    """Tries multiple backends in order.

    Reads from the first backend that has data.
    Writes to all backends, then raises one ``SecretError`` naming those that failed.
    """

    _backends: list[RefreshableCache[CachedT]]

    def __init__(
        self,
        backends: list[type[RefreshableCache[CachedT]]],
        key: str,
        fetch_fn: "Callable[[], CachedT] | FetchFn[CachedT]",
        ttl: float | None = None,
        namespace: str | None = None,
        stop: "StopBaseT | None" = None,
        wait: "WaitBaseT | None" = None,
        cached_type: Any = None,
    ) -> None:
        super().__init__(
            key=key,
            fetch_fn=fetch_fn,
            ttl=ttl,
            namespace=namespace,
            stop=stop,
            wait=wait,
            cached_type=cached_type,
        )
        logger.debug(f"ChainedCache: initializing with {len(backends)} backends for key='{key}'")
        self._backends = [
            backend(
                key=key,
                fetch_fn=fetch_fn,
                ttl=ttl,
                namespace=namespace,
                stop=stop,
                wait=wait,
                cached_type=cached_type,
            )
            for backend in backends
        ]

    def store_name(self) -> str:
        lasting = [b for b in self._backends if b.persistent]
        return " and ".join(b.store_name() for b in lasting or self._backends)

    def _get_entry(self) -> CacheEntry[CachedT] | None:
        return self._read_with_causes()[0]

    def _read_with_causes(self) -> tuple[CacheEntry[CachedT] | None, list[str]]:
        causes: list[str] = []
        logger.debug(
            f"ChainedCache: trying {len(self._backends)} backends for namespace='"
            f"{self._namespace}', key='{self._key}'"
        )
        for i, backend in enumerate(self._backends):
            try:
                entry = backend._read_entry()
                if entry is not None:
                    logger.debug(
                        f"ChainedCache: cache hit from backend {i} for namespace='"
                        f"{self._namespace}', key='{self._key}'"
                    )
                    return entry, causes
            except Exception as e:
                cause = backend._name_failure(e)
                logger.debug(
                    f"ChainedCache: backend {i} failed for namespace='"
                    f"{self._namespace}', key='{self._key}': {cause}"
                )
                causes.append(cause)
        logger.debug(
            f"ChainedCache: cache miss across all backends for namespace='"
            f"{self._namespace}', key='{self._key}'"
        )
        return None, causes

    def set(self, value: CachedT) -> None:
        in_memory = [(b, b._get_entry()) for b in self._backends if isinstance(b, MemoryCache)]
        try:
            self._save(value)
        except SecretError:
            for backend, old_entry in in_memory:
                backend._restore(old_entry)
            raise

    def _save(self, value: CachedT) -> None:
        logger.debug(
            f"ChainedCache: setting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        self._refuse_empty(value)
        self._on_every_backend("save", lambda backend: backend.set(value))

    def delete(self) -> None:
        logger.debug(
            f"ChainedCache: deleting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        self._on_every_backend("delete", lambda backend: backend.delete())

    def check_usable(self, action: StoreAction) -> None:
        self._on_every_backend(action, lambda backend: backend.check_usable(action))

    def check_can_write(self, action: StoreAction) -> None:
        self._on_every_backend(action, lambda backend: backend.check_can_write(action))

    def _on_every_backend(
        self, action: StoreAction, act: Callable[[RefreshableCache[CachedT]], None]
    ) -> None:
        causes: list[str] = []
        for i, backend in enumerate(self._backends):
            try:
                act(backend)
            except Exception as e:
                cause = backend._name_failure(e)
                logger.debug(
                    f"ChainedCache: {action} failed on backend {i} for "
                    f"namespace='{self._namespace}', key='{self._key}': {cause}"
                )
                causes.append(cause)
        if causes:
            raise _BackendsFailedError(action, self._key, causes)
