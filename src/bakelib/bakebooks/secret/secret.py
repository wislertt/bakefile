from collections.abc import Iterable
from itertools import takewhile
from typing import Annotated, Any

import typer
from pydantic import PrivateAttr

from bake import Bakebook, GroupKwargs, command, console
from bake._typer_compat import Abort
from bake.utils.exceptions import BakebookError
from bakelib.refreshable_cache import (
    FetchDeclinedError,
    FetchFn,
    KeyringCache,
    MemoryCache,
    RefreshableCache,
    RefreshableCacheRegistry,
    SecretError,
)
from bakelib.refreshable_cache.cache import EntryStatus
from bakelib.refreshable_cache.registry import KeysFailedError

SECRET_GROUP = "secret"
REMOVED_REGISTRY_ATTRIBUTE = "_cache_registry_cls"


def _error_without_text(action: str, key: str, error: Exception) -> SecretError:
    # the text of a foreign error may hold a secret value
    return SecretError(f"Could not {action} '{key}': {type(error).__name__}")


def _echo_line(text: str) -> None:
    console.echo(text, soft_wrap=True, **console.VERBATIM)


def _name_shared_place_once(causes: list[str]) -> list[str]:
    places = zip(*(cause.split(": ")[:-1] for cause in causes), strict=False)
    shared = "".join(f"{place[0]}: " for place in takewhile(lambda p: len(set(p)) == 1, places))
    if len(causes) < 2 or not shared:
        return causes
    return [shared.rstrip(), *(f"  {cause.removeprefix(shared)}" for cause in causes)]


class SecretUtils(Bakebook):
    _vault: RefreshableCacheRegistry[str | None] | None = PrivateAttr(default=None)

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        # pydantic's metaclass answers hasattr for private attributes too
        if hasattr(cls, REMOVED_REGISTRY_ATTRIBUTE):
            raise BakebookError(
                f"{cls.__qualname__} sets `{REMOVED_REGISTRY_ATTRIBUTE}`, which was removed. "
                "To store secrets with fnox, mix in `FnoxSpace`. To keep tests off the keyring, "
                "set PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring."
            )

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return ()

    def get_secret_namespace(self) -> str:
        return "bakebook"

    def vault(self) -> RefreshableCacheRegistry[str | None]:
        if self._vault is None:
            vault = self._build_registry()
            for fetch_fn in self.get_secret_fetch_fns():
                vault.insert_cache(fetch_fn.key, fetch_fn=fetch_fn)
            self._vault = vault
        return self._vault

    def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
        return RefreshableCacheRegistry(
            namespace=self.get_secret_namespace(), backends=[MemoryCache, KeyringCache]
        )

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        group_kwargs = super().get_group_kwargs()
        group_kwargs[SECRET_GROUP] = GroupKwargs(help="Manage cached secrets")
        return group_kwargs

    @command(
        name="list",
        group_name=SECRET_GROUP,
        help="List each tracked secret and what the store holds for it",
    )
    def secret_list(self) -> None:
        vault = self.vault()
        keys = sorted(vault.list_cache_keys())
        if not keys:
            console.echo("No tracked secrets.")
            return

        _echo_line(f"Secrets (namespace: {vault.namespace}):")
        causes: dict[str, None] = {}
        for key in keys:
            status = vault.get_cache(key).status()
            source = "typed" if status.typed else "fetched"
            _echo_line(f"  {key} ({source}): {self._secret_state(key, status)}")
            causes |= dict.fromkeys(status.unreadable_causes)
        if causes:
            lines = _name_shared_place_once(list(causes))
            raise SecretError("\n".join(["The store cannot be read.", *lines]))

    def _secret_state(self, key: str, status: EntryStatus) -> str:
        _ = key
        if not status.stored and status.unreadable_causes:
            return "cannot be read"
        if status.typed:
            return "stored" if status.stored else "not set"
        return "cached" if status.stored else "not cached"

    def get_secret(self, key: str) -> str | None:
        self._require_tracked_key(key)
        needed = (key, *self._keys_a_fetch_needs())
        try:
            value = self.vault().get(key)
        except SecretError as e:
            error = self._with_store_cause(e, needed)
            if error is e:
                raise
            raise error from e
        if value is None and self.vault().get_cache(key).status().typed:
            causes = self._unreadable_store_causes(needed)
            if causes:
                raise SecretError("; ".join(causes), store_causes=causes)
        return value

    def _keys_a_fetch_needs(self) -> tuple[str, ...]:
        return ()

    def _unreadable_store_causes(self, keys: Iterable[str]) -> list[str]:
        vault = self.vault()
        causes = [
            cause
            for key in dict.fromkeys(keys)
            if key in vault
            for cause in vault.get_cache(key).status().unreadable_causes
        ]
        return list(dict.fromkeys(causes))

    def _with_store_cause(self, error: SecretError, keys: Iterable[str]) -> SecretError:
        causes = self._unreadable_store_causes(keys)
        if not causes:
            return error
        if self._unreadable_store_causes(self._keys_a_fetch_needs()):
            error = error.without_hint()
        unnamed = [cause for cause in causes if cause not in error.store_causes]
        if not unnamed:
            return error
        reason = "; ".join(unnamed)
        message = (
            reason
            if isinstance(error, FetchDeclinedError)
            else f"{error.message}\nThe store also failed: {reason}"
        )
        return SecretError(message, store_causes=[*error.store_causes, *unnamed])

    def _require_tracked_key(self, key: str) -> None:
        if key not in self.vault():
            msg = f"Secret key '{key}' not tracked. Run `bake secret list` to see tracked keys."
            raise SecretError(msg)

    @command(name="get", group_name=SECRET_GROUP, help="Get a cached secret value")
    def secret_get(
        self,
        key: Annotated[str, typer.Argument(help="Secret key")],
    ) -> None:
        self._require_tracked_key(key)
        value = None
        error = None
        try:
            value = self.get_secret(key)
        except (SecretError, Abort):
            raise
        except Exception as e:
            error = _error_without_text("get", key, e)
        if not value:
            if error is None:
                seen = RefreshableCache._warned_causes
                error = SecretError(f"Secret '{key}' not found.", store_causes=seen)
            raise self._with_store_cause(error, (key, *self._keys_a_fetch_needs()))
        console.echo(value)

    @command(name="set", group_name=SECRET_GROUP, help="Set a secret value in cache")
    def secret_set(
        self,
        key: Annotated[str, typer.Argument(help="Secret key")],
        value: Annotated[str, typer.Argument(help="Secret value")],
    ) -> None:
        self._require_tracked_key(key)
        self.vault().set(key, value)
        console.success(f"Secret '{key}' set.")

    @command(name="del", group_name=SECRET_GROUP, help="Delete secret(s) from cache")
    def secret_del(
        self,
        key: Annotated[str | None, typer.Argument(help="Secret key")] = None,
    ) -> None:
        if key is None:
            self.vault().delete_all()
            console.success("All tracked secrets deleted.")
            return

        self._require_tracked_key(key)
        self.vault().delete(key)
        console.success(f"Secret '{key}' deleted.")

    @command(
        name="refresh", group_name=SECRET_GROUP, help="Refresh secret(s) by fetching fresh value(s)"
    )
    def secret_refresh(
        self,
        key: Annotated[str | None, typer.Argument(help="Secret key")] = None,
    ) -> None:
        if key is None:
            try:
                refreshed = self.vault().refresh_all()
            except KeysFailedError as e:
                raise self._with_store_cause(e, self._keys_a_fetch_needs()) from None
            if len(refreshed) == len(self.vault().list_cache_keys()):
                console.success("All tracked secrets refreshed.")
            elif refreshed:
                console.success(f"Refreshed: {', '.join(refreshed)}.")
            return

        self._require_tracked_key(key)
        try:
            self.vault().refresh(key)
        except (FetchDeclinedError, Abort):
            raise
        except SecretError as e:
            raise self._with_store_cause(e, self._keys_a_fetch_needs()) from None
        except Exception as e:
            raise _error_without_text("refresh", key, e) from None
        console.success(f"Secret '{key}' refreshed.")
