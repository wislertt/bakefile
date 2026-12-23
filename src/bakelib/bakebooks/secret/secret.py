from typing import Annotated, Any

import typer
from pydantic import PrivateAttr

from bake import Bakebook, GroupKwargs, command, console
from bake.utils.exceptions import BakebookError
from bakelib.refreshable_cache import (
    FetchFn,
    KeyringCache,
    MemoryCache,
    RefreshableCacheRegistry,
    SecretError,
)

SECRET_GROUP = "secret"
REMOVED_REGISTRY_ATTRIBUTE = "_cache_registry_cls"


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
        help="List all tracked secret keys with cache status",
    )
    def secret_list(self) -> None:
        entries = self.vault().list_entries()
        if not entries:
            console.echo("No tracked secrets.")
            return

        console.echo(f"Tracked secrets (namespace: {self.vault().namespace}):")
        for key, cached in entries:
            status = "[green]cached[/green]" if cached else "[dim]not cached[/dim]"
            console.echo(f"  {key}: {status}")

    def get_secret(self, key: str) -> str | None:
        self._require_tracked_key(key)
        return self.vault().get(key)

    def _require_tracked_key(self, key: str) -> None:
        if key not in self.vault():
            msg = f"Secret key '{key}' not tracked. Run `bake secret list` to see tracked keys."
            raise SecretError(msg)

    @command(name="get", group_name=SECRET_GROUP, help="Get a cached secret value")
    def secret_get(
        self,
        key: Annotated[str, typer.Argument(help="Secret key")],
    ) -> None:
        value = self.get_secret(key)
        if value is None:
            msg = f"Secret '{key}' not found."
            raise SecretError(msg)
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
            self.vault().refresh_all()
            console.success("All tracked secrets refreshed.")
            return

        self._require_tracked_key(key)
        self.vault().refresh(key)
        console.success(f"Secret '{key}' refreshed.")
