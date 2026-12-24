import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, ClassVar

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource
from rich.text import Text

from bake import command
from bake._params import fast_option
from bake.ui import console
from bake.utils.exceptions import BakebookError
from bakelib._settings_sources import ExcludeFieldSource
from bakelib.bakebooks.secret import SecretUtils
from bakelib.bakebooks.secret.secret import removed_type_parameter_error
from bakelib.refreshable_cache import utils as cache_utils
from bakelib.refreshable_cache.cache import EntryStatus, MemoryCache
from bakelib.refreshable_cache.fnox import (
    DEFAULT_AGE_KEY_FILE,
    FETCH_CHECKS,
    FNOX_ENV_FALLBACKS,
    DeclaredFnoxFetchFn,
    FnoxCache,
    ProviderRejectedError,
    SeedSecretFetchFn,
    SeedSource,
    check_fnox_runs,
    expand_home,
    fetch_from_fnox,
    has_age_key,
    seed_secret_env_var,
    seed_secret_in_env,
)
from bakelib.refreshable_cache.registry import RefreshableCacheRegistry
from bakelib.refreshable_cache.utils import (
    FetchDeclinedError,
    FetchFn,
    NullFetchFn,
    SecretError,
    UserInputFetchFn,
    exported_value,
)
from bakelib.spaces.base import BaseSpace, OptIn, SetupDevStep, SetupDevSteps
from bakelib.spaces.base.steps import FNOX_MACHINE_LOCK

SEED_SECRETS_STEP = "fnox-seed-secrets"
AGE_KEY_FILE_FIELD = "fnox_age_key_file"


@dataclass(frozen=True)
class _Candidate:
    value: str
    source: SeedSource


@dataclass(frozen=True)
class _SeedSecretsOptIn(OptIn):
    why_unreadable: Callable[[], str | None]

    def status(self) -> str:
        reason = self.why_unreadable()
        return f"not ready: {reason}" if reason else super().status()


class FnoxSpace(SecretUtils, BaseSpace):
    fnox_age_key_file: Path | None = None

    #: fnox keys to track; a subclass's value replaces its parent's.
    fnox_secrets: ClassVar[tuple[str, ...]] = ()

    #: Credentials fnox's providers read only from the environment: variable name to prompt label.
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {}

    def __class_getitem__(cls, typevar_values: Any) -> Any:
        if cls is FnoxSpace:
            raise removed_type_parameter_error(cls)
        return super().__class_getitem__(typevar_values)

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        for name, fallbacks in FNOX_ENV_FALLBACKS.items():
            for fallback in fallbacks:
                if fallback in cls.fnox_seed_secrets:
                    raise BakebookError(
                        f"{cls.__qualname__} lists `{fallback}` in `fnox_seed_secrets`, but fnox "
                        f"reads it only when `{name}` is not set. Declare `{name}` instead."
                    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return super().settings_customise_sources(
            settings_cls,
            init_settings,
            env_settings,
            # a repo's `.env` could name an age key of its author, who then reads each saved secret
            ExcludeFieldSource(dotenv_settings, AGE_KEY_FILE_FIELD),
            file_secret_settings,
        )

    def _age_key_file(self) -> Path:
        return expand_home(self.fnox_age_key_file or DEFAULT_AGE_KEY_FILE)

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            *super().get_secret_fetch_fns(),
            *(DeclaredFnoxFetchFn(key, read_seeds=self._read_seeds) for key in self.fnox_secrets),
            *(SeedSecretFetchFn(name) for name in self.fnox_seed_secrets),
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
        cache = self._fnox_cache_cls()(
            key=key,
            fetch_fn=NullFetchFn[str | None](key),
            namespace=self.get_secret_namespace(),
            cached_type=str | None,
        )
        cache.on_value = self.vault().on_value
        return cache

    def _report(self, value: str) -> str:
        if value and (on_value := self.vault().on_value):
            on_value(value)
        return value

    def _keys_a_fetch_needs(self) -> tuple[str, ...]:
        return tuple(name for name in self.fnox_seed_secrets if not seed_secret_in_env(name))

    def get_secret(self, key: str) -> str | None:
        if key in self.fnox_seed_secrets and seed_secret_in_env(key):
            return self._read_seed(key)
        return super().get_secret(key)

    def get_seed_secrets(self) -> dict[str, str]:
        seeds = self._read_seeds()
        causes = self._unreadable_store_causes(name for name, value in seeds.items() if not value)
        if causes:
            raise SecretError("; ".join(causes), store_causes=causes)
        return {name: value for name, value in seeds.items() if value}

    def resolve_secret(self, key: str) -> str:
        try:
            value = self._report(fetch_from_fnox(key, self._read_seeds()))
            if not value:
                raise SecretError(f"Secret '{key}' not found: fnox returned an empty value.")
            return value
        except SecretError as e:
            raise self._with_store_cause(e, self._keys_a_fetch_needs()) from None

    def _read_seeds(self) -> dict[str, str | None]:
        return {name: self._read_seed(name) for name in self.fnox_seed_secrets}

    def _read_seed(self, name: str) -> str | None:
        if variable := seed_secret_env_var(name):
            return self._report(os.environ[variable])
        vault = self.vault()
        return vault.get(name) if vault.has_value(name) else None

    def _secret_state(self, key: str, status: EntryStatus) -> Text:
        if key in self.fnox_seed_secrets and (variable := seed_secret_env_var(key)):
            return Text(f"set in the environment by {variable}")
        return super()._secret_state(key, status)

    def _what_get_would_do(self, key: str) -> str | None:
        if key in self.fnox_seed_secrets and (variable := seed_secret_env_var(key)):
            return f"Would print {key} from the environment variable {variable}"
        return super()._what_get_would_do(key)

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
                        _SeedSecretsOptIn(
                            check=self._has_seed_secrets,
                            action=self._ensure_seed_secrets,
                            command="setup-fnox",
                            why_unreadable=self._why_seeds_unreadable,
                        ),
                        at="project",
                        help="Check each seed secret is in env or stored",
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

    @command(help="Create the age key, test each seed secret, ask for a missing or rejected one")
    def setup_fnox(self) -> None:
        self._ensure_age_key()
        steps = self._get_setup_dev_steps()
        if SEED_SECRETS_STEP in steps:
            run = steps[SEED_SECRETS_STEP].run
            (run.action if isinstance(run, OptIn) else run)()

    def _ensure_age_key(self) -> None:
        key_file = self._age_key_file()
        if has_age_key(key_file):
            console.success(f"age key: {key_file}")
            return
        with self.ctx.step("Generating age key"):
            if not self.ctx.dry_run:
                try:
                    key_file.parent.mkdir(parents=True, exist_ok=True)
                except OSError as e:
                    msg = f"cannot create the folder of the age key {key_file}: {e.strerror}"
                    raise SecretError(msg) from e
            # TODO: drop -pq=false once fnox 1.52.0 ships post-quantum age keys: https://github.com/jdx/fnox/pull/1297
            try:
                self.ctx.run(["age-keygen", "-pq=false", "-o", str(key_file)])
            except FileNotFoundError as e:
                msg = (
                    "age-keygen not found. Install it (`mise install age`) or run `bake setup-dev`."
                )
                raise SecretError(msg) from e
        if not self.ctx.dry_run:
            console.success(f"age key: {key_file}")

    def _assert_age_key(self) -> None:
        # read-only check, safe under dry-run
        key_file = self._age_key_file()
        console.cmd(f"test -f {key_file}")
        if not has_age_key(key_file):
            msg = f"age key not found: {key_file} — run `bake setup-fnox`"
            raise SecretError(msg)
        console.success(f"age key: {key_file}")

    def _ensure_seed_secrets(self) -> None:
        # callers run _ensure_age_key() first — the store's provider needs it
        check_fnox_runs()
        if self.ctx.dry_run:
            self._report_seed_secrets_dry_run()
            return
        self._store_entries_again()
        found = {name: self._find_seed_secret(name) for name in self.fnox_seed_secrets}
        seeds = {name: seed for name, seed in found.items() if seed}
        missing = [name for name in found if name not in seeds]
        if not found:
            return
        if missing:
            untested = f"{', '.join(missing)} is not set"
        else:
            seeds, untested = self._test_seed_secrets(seeds)
        for name, seed in seeds.items():
            self._keep_seed_secret(name, seed, untested)
        if missing:
            msg = f"Not set: {', '.join(missing)}. Run `bake setup-fnox` in a terminal to paste it."
            raise SecretError(msg)

    def _report_seed_secrets_dry_run(self) -> None:
        for name in self.fnox_seed_secrets:
            if exported_value(name):
                action = f"test and store {name} from env"
            elif self._file_cache(name).has_value():
                action = f"test {name} from the store"
            else:
                action = f"prompt for {name}"
            console.info(f"Would {action} (dry run)")

    def _store_entries_again(self) -> None:
        # an entry saved without `--env false` is handed out by `fnox exec`
        stored: list[FnoxCache[str | None]] = []
        unreadable: dict[str, list[str]] = {}
        for key in self.vault().list_cache_keys():
            cache = self._file_cache(key)
            try:
                if cache.has_value():
                    stored.append(cache)
            except SecretError as e:
                if key not in self.fnox_seed_secrets:
                    unreadable.setdefault(e.message, []).append(key)
        for cause, keys in unreadable.items():
            console.warning(f"{', '.join(keys)}: not stored again: {cause}", **console.VERBATIM)
        for cache in stored:
            cache.store_again()

    def _find_seed_secret(self, name: str) -> _Candidate | None:
        if exported := exported_value(name):
            return _Candidate(self._report(exported), "exported")
        if stored := self._stored_seed(name):
            return _Candidate(stored, "stored")
        return self._ask_for_seed_secret(name)

    def _stored_seed(self, name: str) -> str | None:
        in_file = self._file_cache(name)
        return in_file.get() if in_file.has_value() else None

    def _ask_for_seed_secret(self, name: str) -> _Candidate | None:
        label = self.fnox_seed_secrets[name]
        if cache_utils.can_prompt():
            console.info(f"{label} will be stored age-encrypted as {name}")
        try:
            return _Candidate(self._report(UserInputFetchFn(name, label=label)()), "pasted")
        except FetchDeclinedError:
            return None

    def _test_seed_secrets(
        self, seeds: dict[str, _Candidate]
    ) -> tuple[dict[str, _Candidate], str | None]:
        try:
            return seeds, self._why_untested(seeds)
        except ProviderRejectedError as e:
            stored = [name for name, seed in seeds.items() if seed.source == "stored"]
            if not stored:
                raise self._refused_seeds_error(seeds, e) from None
            first = e
            console.warning(
                f"{' or '.join(seeds)}: {e.reason.splitlines()[0]}",
                **console.VERBATIM,
            )
        answers = {name: self._ask_for_seed_secret(name) for name in stored}
        pasted = {name: seed for name, seed in answers.items() if seed}
        if not pasted:
            raise self._refused_seeds_error(seeds, first)
        seeds = seeds | pasted
        try:
            return seeds, self._why_untested(seeds)
        except ProviderRejectedError as e:
            raise self._refused_seeds_error(seeds, e) from None

    def _why_untested(self, seeds: Mapping[str, _Candidate]) -> str | None:
        if not self.fnox_secrets:
            return "`fnox_secrets` is empty, so there is no secret to fetch"
        try:
            value = fetch_from_fnox(
                self.fnox_secrets[0],
                {name: seed.value for name, seed in seeds.items()},
                {name: seed.source for name, seed in seeds.items()},
            )
            self._report(value)
        except ProviderRejectedError:
            raise
        except SecretError as e:
            return e.without_hint().message
        return None

    def _refused_seeds_error(
        self, seeds: Mapping[str, _Candidate], error: ProviderRejectedError
    ) -> SecretError:
        told = f"{error.reason}\nNo new seed secret was stored."
        if any(seed.source == "pasted" for seed in seeds.values()):
            # the debug command reads the store, which does not hold a pasted seed
            again = "Run `bake setup-fnox` again to paste another one."
            return SecretError(f"{told}\n{again}\n{FETCH_CHECKS}")
        return SecretError(told, how_to_see_why=error.how_to_see_why)

    def _keep_seed_secret(self, name: str, seed: _Candidate, untested: str | None) -> None:
        if untested and seed.source == "exported":
            stored = self._stored_seed(name)
            if stored and stored != seed.value:
                console.warning(
                    f"{name}: kept the stored one. The exported one differs, and was not tested "
                    f"and not stored. To replace the stored one, run `bake secret set {name}`. "
                    f"Not tested: {untested}",
                    **console.VERBATIM,
                )
                return
        verb = "kept" if seed.source == "stored" else "stored"
        if seed.source != "stored":
            self.vault().set(name, seed.value)
            in_file = self._file_cache(name)
            if in_file.get() != seed.value:
                msg = f"{name} was not saved to {in_file._cache_file()}"
                raise SecretError(msg)
        if untested:
            console.warning(f"{name}: {verb}, not tested: {untested}", **console.VERBATIM)
        else:
            console.success(f"{name}: tested, {verb}")

    def _why_seeds_unreadable(self) -> str | None:
        causes = self._unreadable_store_causes(self._keys_a_fetch_needs())
        if not causes:
            return None
        try:
            # a mise shim without fnox fails each read, but with no reason
            check_fnox_runs()
        except SecretError as e:
            return e.message
        return "; ".join(causes)

    def _has_seed_secrets(self) -> bool:
        if not self.fnox_seed_secrets:
            return True
        vault = self.vault()
        return all(
            seed_secret_in_env(name) or vault.has_value(name) for name in self.fnox_seed_secrets
        )
