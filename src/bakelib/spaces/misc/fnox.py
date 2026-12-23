import os
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, ClassVar

from pydantic import PrivateAttr

from bake import command
from bake._params import fast_option
from bake.ui import console
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import utils as cache_utils
from bakelib.refreshable_cache.cache import EntryStatus, MemoryCache
from bakelib.refreshable_cache.fnox import (
    DEFAULT_AGE_KEY_FILE,
    DeclaredFnoxFetchFn,
    FnoxCache,
    SeedSecretFetchFn,
    seed_secret_env_var,
    seed_secret_in_env,
)
from bakelib.refreshable_cache.registry import RefreshableCacheRegistry
from bakelib.refreshable_cache.utils import (
    FetchDeclinedError,
    FetchFn,
    NullFetchFn,
    SecretError,
)
from bakelib.spaces.base import BaseSpace, OptIn, SetupDevStep, SetupDevSteps
from bakelib.spaces.base.steps import FNOX_MACHINE_LOCK

SEED_SECRETS_STEP = "fnox-seed-secrets"


class FnoxSpace(SecretUtils, BaseSpace):
    fnox_age_key_file: Path | None = None

    #: fnox keys to track; a subclass's value replaces its parent's.
    fnox_secrets: ClassVar[tuple[str, ...]] = ()

    #: Chicken-and-egg credentials fnox's own providers need before any remote
    #: fetch works — fnox resolves provider credentials from ENV ONLY, so these
    #: are stored in the local vault (paste via ``bake setup-fnox``) and exported
    #: to env when the vault is built (env wins). ``FNOX_<PROVIDER>_*`` names;
    #: base is empty (having fnox says nothing about which provider).
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {}

    _exported_seeds: set[str] = PrivateAttr(default_factory=set)

    def _age_key_file(self) -> Path:
        return self.fnox_age_key_file or DEFAULT_AGE_KEY_FILE

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            *super().get_secret_fetch_fns(),
            *(
                DeclaredFnoxFetchFn(key, seed_secrets=tuple(self.fnox_seed_secrets))
                for key in self.fnox_secrets
            ),
            *(
                SeedSecretFetchFn(key=name, label=label)
                for name, label in self.fnox_seed_secrets.items()
            ),
        )

    def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
        return RefreshableCacheRegistry(
            namespace=self.get_secret_namespace(), backends=[MemoryCache, self._fnox_cache_cls()]
        )

    def _fnox_cache_cls(self) -> type[FnoxCache[str | None]]:
        if self.fnox_age_key_file is None:
            return FnoxCache
        return type(FnoxCache.__name__, (FnoxCache,), {"age_key_file": self.fnox_age_key_file})

    def _file_cache(self, key: str) -> FnoxCache[str | None]:
        return self._fnox_cache_cls()(
            key=key,
            fetch_fn=NullFetchFn[str | None](key),
            namespace=self.get_secret_namespace(),
            cached_type=str | None,
        )

    def _keys_a_fetch_needs(self) -> tuple[str, ...]:
        return tuple(name for name in self.fnox_seed_secrets if not seed_secret_in_env(name))

    def vault(self) -> RefreshableCacheRegistry[str | None]:
        first_build = self._vault is None
        vault = super().vault()
        if first_build:
            for name in self.fnox_seed_secrets:
                if vault.has_value(name):
                    self._export_seed_secret(name, vault.get(name))
        return vault

    def _export_seed_secret(self, name: str, value: str | None) -> None:
        if value and not seed_secret_in_env(name):
            os.environ[name] = value
            self._exported_seeds.add(name)

    def _secret_state(self, key: str, status: EntryStatus) -> str:
        if key in self.fnox_seed_secrets:
            # building the vault exports each stored seed
            variable = None if key in self._exported_seeds else seed_secret_env_var(key)
            if variable:
                return f"set in the environment by {variable}"
            if status.stored:
                return "stored, not tested"
        return super()._secret_state(key, status)

    def _get_mise_tools(self) -> set[str]:
        # mise's registry name for bws, the CLI fnox's bitwarden-sm provider runs
        return {*super()._get_mise_tools(), "age", "fnox", "bitwarden-secrets-manager"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["age"] = None
        tools["fnox"] = None
        tools["bws"] = None
        return tools

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return (
            super()
            ._get_setup_dev_steps(**options)
            .add(
                {
                    # check-then-keygen races when several fnox repos set up at once
                    "fnox-age-key": SetupDevStep(
                        self._ensure_age_key,
                        at="project",
                        machine_lock=FNOX_MACHINE_LOCK,
                        help="Create the age key fnox decrypts with",
                    ),
                    SEED_SECRETS_STEP: SetupDevStep(
                        OptIn(
                            check=self._has_seed_secrets,
                            action=self._ensure_seed_secrets,
                            command="setup-fnox",
                        ),
                        at="project",
                        help="Check each seed secret is in env or cached",
                    ),
                }
            )
        )

    def check_setup_dev(
        self,
        fast: Annotated[
            int,
            fast_option(help="Skip steps: -f skips tests, -ff skips tests and lint"),
        ] = 0,
    ) -> None:
        super().check_setup_dev(fast)
        self._assert_age_key()

    @command(help="Create the age key and ask for each seed secret not yet cached")
    def setup_fnox(self) -> None:
        self._ensure_age_key()
        steps = self._get_setup_dev_steps()
        if SEED_SECRETS_STEP in steps:
            run = steps[SEED_SECRETS_STEP].run
            (run.action if isinstance(run, OptIn) else run)()

    def _ensure_age_key(self) -> None:
        key_file = self._age_key_file()
        if key_file.exists():
            console.success(f"age key: {key_file}")
            return
        with self.ctx.step("Generating age key"):
            if not self.ctx.dry_run:
                key_file.parent.mkdir(parents=True, exist_ok=True)
            # TODO: drop -pq=false once fnox 1.52.0 ships post-quantum age keys: https://github.com/jdx/fnox/pull/1297
            self.ctx.run(["age-keygen", "-pq=false", "-o", str(key_file)])
        console.success(f"age key: {key_file}")

    def _assert_age_key(self) -> None:
        # read-only check, safe under dry-run
        key_file = self._age_key_file()
        console.cmd(f"test -f {key_file}")
        if not key_file.exists():
            msg = f"age key not found: {key_file} — run `bake setup-fnox`"
            raise SecretError(msg)
        console.success(f"age key: {key_file}")

    def _ensure_seed_secrets(self) -> None:
        # callers run _ensure_age_key() first — the store's provider needs it
        if not self.fnox_seed_secrets:
            return
        for name, label in self.fnox_seed_secrets.items():
            if self._file_cache(name).has_value():
                console.success(f"{name}: cached")
            elif self.ctx.dry_run:
                source = "store {} from env" if os.environ.get(name) else "prompt for {}"
                console.info(f"Would {source.format(name)} (dry run)")
            else:
                self._store_seed_secret(name, label)

    def _store_seed_secret(self, name: str, label: str) -> None:
        if not os.environ.get(name) and cache_utils.can_prompt():
            console.info(f"{label} will be stored age-encrypted as {name}")
        try:
            token = self.vault().refresh(name)
        except FetchDeclinedError:
            self._report_skipped_seed_secret(name)
            return
        in_file = self._file_cache(name)
        if not in_file.has_value():
            msg = f"{name} was not saved to {in_file._cache_file()}"
            raise SecretError(msg)
        # the vault exported only what was stored when it was built
        self._export_seed_secret(name, token)
        console.success(f"{name}: cached")

    def _has_seed_secrets(self) -> bool:
        if not self.fnox_seed_secrets:
            return True
        vault = self.vault()
        return all(
            seed_secret_in_env(name) or vault.has_value(name) for name in self.fnox_seed_secrets
        )

    def _report_skipped_seed_secret(self, name: str) -> None:
        console.info(
            f"Skipped {name} — provider-backed fetches will fail auth until it is set "
            "(rerun `bake setup-fnox`)"
        )
