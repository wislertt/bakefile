import os
import shlex
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, ClassVar

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource
from rich.text import Text

from bake import command
from bake._params import fast_option
from bake.ui import console
from bake.ui.look import GutterLine, result_line
from bake.ui.run.waiting import waiting
from bake.utils.exceptions import BakebookError
from bakelib._settings_sources import ExcludeFieldSource
from bakelib.bakebooks.secret import SecretUtils
from bakelib.bakebooks.secret._output import (
    echo_commands,
    echo_failure,
    echo_warning,
    error_details,
)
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
    empty_in_remote_error,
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
class _SeedTest:
    error: SecretError | None = None
    seconds: float | None = None
    empty_key: str | None = None

    @property
    def rejection(self) -> ProviderRejectedError | None:
        return self.error if isinstance(self.error, ProviderRejectedError) else None


@dataclass(frozen=True)
class _KeptSeed:
    name: str
    state: str
    advice: str = ""

    def told(self) -> str:
        told = f"{self.name}: {self.state}"
        return f"{told}. {self.advice} Not tested" if self.advice else told


def _cause(error: SecretError) -> str:
    return error.message.splitlines()[0]


def _warn(rows: Iterable[Text], told: str, error: SecretError) -> None:
    details = error_details(error)
    annotation = f"{told}: " + "\n".join(details)
    echo_warning(rows, details, annotation=annotation, commands=error.debug_commands)


def _details_after(error: SecretError, told: str) -> list[str]:
    return [line for line in error_details(error) if line != told]


def _failed(
    name: str, state: str, error: SecretError, *, seconds: float | None = None, told: str = ""
) -> SecretError:
    details = _details_after(error, told)
    echo_failure(name, state, details, commands=error.debug_commands, seconds=seconds)
    error.already_shown = True
    return error


def _echo_age_key(key_file: Path) -> None:
    console.row("age key", str(key_file))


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
        saves = self._saves_secrets()
        return (
            *super().get_secret_fetch_fns(),
            *(
                DeclaredFnoxFetchFn(key, read_seeds=self._read_seeds, saves=saves)
                for key in self.fnox_secrets
            ),
            *(SeedSecretFetchFn(name, saves=saves) for name in self.fnox_seed_secrets),
        )

    def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
        return RefreshableCacheRegistry(
            namespace=self.get_secret_namespace(),
            backends=[MemoryCache, self._fnox_cache_cls()],
            cache_mode=self.bake_secret_cache_mode,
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
            value = self._report(
                fetch_from_fnox(key, self._read_seeds(), saves=self._saves_secrets())
            )
            if not value:
                raise empty_in_remote_error(key)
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

    def _ready_state(self, key: str, status: EntryStatus) -> tuple[str, str] | None:
        if key in self.fnox_seed_secrets and (variable := seed_secret_env_var(key)):
            return f"set in the environment by {variable}", ""
        return super()._ready_state(key, status)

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
                        # the lock is a file under the home folder
                        machine_lock=FNOX_MACHINE_LOCK if self._saves_secrets() else None,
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
                        help="Check each seed secret is in env or saved",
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
        if self._saves_secrets():
            self._assert_age_key()

    @command(
        help="Create the age key, test each seed secret, ask for a missing or rejected one.\n\n"
        "With BAKE_SECRET_CACHE_MODE=memory, it only tests the exported seed secrets."
    )
    def setup_fnox(self) -> None:
        self._ensure_age_key()
        steps = self._get_setup_dev_steps()
        if SEED_SECRETS_STEP in steps:
            run = steps[SEED_SECRETS_STEP].run
            (run.action if isinstance(run, OptIn) else run)()

    def _ensure_age_key(self) -> None:
        if not self._saves_secrets():
            return
        key_file = self._age_key_file()
        if has_age_key(key_file):
            _echo_age_key(key_file)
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
            _echo_age_key(key_file)

    def _assert_age_key(self) -> None:
        # read-only check, safe under dry-run
        key_file = self._age_key_file()
        console.cmd(f"test -f {key_file}")
        if not has_age_key(key_file):
            msg = f"age key not found: {key_file} — run `bake setup-fnox`"
            raise SecretError(msg)
        _echo_age_key(key_file)

    def _ensure_seed_secrets(self) -> None:
        # callers run _ensure_age_key() first — the store's provider needs it
        check_fnox_runs()
        if not self._saves_secrets():
            self._check_exported_seeds()
            return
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
            test = _SeedTest(SecretError(f"{', '.join(missing)} is not set"))
        else:
            seeds, test = self._test_seed_secrets(seeds)
        self._keep_seed_secrets(seeds, test)
        if missing:
            names = ", ".join(missing)
            where = "again" if cache_utils.can_prompt() else "in a terminal"
            advice = f"Run `bake setup-fnox` {where} to paste it."
            self._echo_failed_rows(missing, "not set")
            console.details(advice)
            error = SecretError(f"Not set: {names}. {advice}")
            error.already_shown = True
            raise error

    def _check_exported_seeds(self) -> None:
        if missing := self._seeds_to_export():
            advice = f"Export {', '.join(missing)}."
            self._echo_failed_rows(missing, "not set")
            console.details(advice)
            error = SecretError(f"Not set: {', '.join(missing)}. {advice}")
            error.already_shown = True
            raise error
        if not self.fnox_seed_secrets:
            return
        if self.ctx.dry_run:
            for name in self.fnox_seed_secrets:
                self._echo_would(name, "test it from the environment")
            return
        exported = {
            name: _Candidate(value, "exported")
            for name, value in self._read_seeds().items()
            if value
        }
        seeds, test = self._test_seed_secrets(exported)
        for name in seeds:
            self._echo_kept(_KeptSeed(name, "not tested" if test.error else "tested"), test)
        self._echo_test_notes(test)

    def _seeds_to_export(self) -> list[str]:
        return [name for name in self.fnox_seed_secrets if not seed_secret_in_env(name)]

    def _seed_name_width(self) -> int:
        return max(map(len, self.fnox_seed_secrets))

    def _echo_failed_rows(self, names: Iterable[str], state: str) -> None:
        for name in names:
            echo_failure(name, state, name_width=self._seed_name_width())

    def _report_seed_secrets_dry_run(self) -> None:
        for name in self.fnox_seed_secrets:
            if exported_value(name):
                action = "test and save it from the environment"
            elif self._file_cache(name).has_value():
                action = "test it from the store"
            else:
                action = "ask for it"
            self._echo_would(name, action)

    def _echo_would(self, name: str, action: str) -> None:
        note = f"would {action} (dry run)"
        console.row(name, note, status="planned", name_width=self._seed_name_width())

    def _store_entries_again(self) -> None:
        # an entry saved without `--env false` is handed out by `fnox exec`
        stored: dict[str, FnoxCache[str | None]] = {}
        unreadable: dict[str, list[str]] = {}
        for key in self.vault().list_cache_keys():
            cache = self._file_cache(key)
            try:
                if cache.has_value():
                    stored[key] = cache
            except SecretError as e:
                if key not in self.fnox_seed_secrets:
                    unreadable.setdefault(e.message, []).append(key)
        for cause, keys in unreadable.items():
            names, state = ", ".join(keys), "not saved again"
            row = result_line(names, status="warned", state=state)
            _warn([row], f"{names}: {state}", SecretError(cause))
        for key, cache in stored.items():
            try:
                cache.store_again()
            except SecretError as e:
                _failed(key, "not saved again", e)
                raise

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
        if not cache_utils.can_prompt():
            return None
        label = self.fnox_seed_secrets[name]
        note = f"{label} will be saved age-encrypted"
        console.row(name, note, status="planned")
        try:
            ask = UserInputFetchFn(name, label=label, can_skip=len(self.fnox_seed_secrets) > 1)
            return _Candidate(self._report(ask()), "pasted")
        except FetchDeclinedError:
            return None

    def _test_seed_secrets(
        self, seeds: dict[str, _Candidate]
    ) -> tuple[dict[str, _Candidate], _SeedTest]:
        test = self._test_fetch(seeds)
        if not (rejection := test.rejection):
            return seeds, test
        names, cause = " or ".join(seeds), _cause(rejection)
        stored = [name for name, seed in seeds.items() if seed.source == "stored"]
        if not stored or not cache_utils.can_prompt():
            refused = self._refused_seeds_error(seeds, rejection)
            raise _failed(names, "rejected", refused, seconds=test.seconds)
        _failed(names, "rejected", SecretError(cause), seconds=test.seconds)
        answers = {name: self._ask_for_seed_secret(name) for name in stored}
        pasted = {name: seed for name, seed in answers.items() if seed}
        if not pasted:
            # a rejection does not say which of several seeds was refused
            value = "rejected value" if len(seeds) == 1 else "old value"
            self._echo_failed_rows(stored, f"not replaced, {value} still saved")
            refused = self._refused_seeds_error(seeds, rejection)
            console.details(_details_after(refused, cause))
            echo_commands(refused.debug_commands)
            refused.already_shown = True
            raise refused
        seeds = seeds | pasted
        test = self._test_fetch(seeds)
        if rejection := test.rejection:
            refused = self._refused_seeds_error(seeds, rejection)
            raise _failed(names, "rejected", refused, seconds=test.seconds, told=cause)
        return seeds, test

    def _test_fetch(self, seeds: Mapping[str, _Candidate]) -> _SeedTest:
        if not self.fnox_secrets:
            return _SeedTest(SecretError("`fnox_secrets` is empty, so there is no secret to fetch"))
        key = self.fnox_secrets[0]
        value, error = "", None
        with waiting(", ".join(seeds), f"fnox get {shlex.quote(key)}") as wait:
            wait.shows_row = False
            try:
                value = fetch_from_fnox(
                    key,
                    {name: seed.value for name, seed in seeds.items()},
                    {name: seed.source for name, seed in seeds.items()},
                )
            except SecretError as e:
                error = e
        self._report(value)
        return _SeedTest(error, wait.seconds, key if not (error or value) else None)

    def _refused_seeds_error(
        self, seeds: Mapping[str, _Candidate], error: ProviderRejectedError
    ) -> SecretError:
        outcome = "No new seed secret was saved." if self._saves_secrets() else ""
        told = "\n".join(part for part in (error.reason, error.advice, outcome) if part)
        sources = {seed.source for seed in seeds.values()}
        if "pasted" in sources:
            # the debug command reads the store, which does not hold a pasted seed
            again = "Run `bake setup-fnox` again to paste another one."
            return SecretError(f"{told} {again}\n{FETCH_CHECKS}")
        if "stored" in sources and not cache_utils.can_prompt():
            told += " Run `bake setup-fnox` in a terminal to paste a new one."
        return SecretError(told, how_to_see_why=error.how_to_see_why)

    def _keep_seed_secrets(self, seeds: Mapping[str, _Candidate], test: _SeedTest) -> None:
        any_kept = False
        for name, seed in seeds.items():
            try:
                kept = self._keep_seed_secret(name, seed, tested=test.error is None)
            except SecretError as e:
                if any_kept:
                    self._echo_test_notes(test)
                _failed(name, "not saved", e)
                raise
            self._echo_kept(kept, test)
            any_kept = True
        if any_kept:
            self._echo_test_notes(test)

    def _echo_kept(self, kept: _KeptSeed, test: _SeedTest) -> None:
        width = self._seed_name_width()
        if not test.error:
            console.row(kept.name, kept.state, seconds=test.seconds, name_width=width)
            return
        rows: list[Text] = [
            result_line(
                kept.name, 0, test.seconds, status="warned", state=kept.state, name_width=width
            )
        ]
        if kept.advice:
            rows.append(GutterLine(kept.advice, gutter=True))
        why = "\n".join(error_details(test.error.without_hint()))
        echo_warning(rows, annotation=f"{kept.told()}: {why}")

    def _echo_test_notes(self, test: _SeedTest) -> None:
        if test.empty_key:
            warning = (
                f"The test secret '{test.empty_key}' is empty in the remote "
                "or in its `default` in fnox.toml. Give it a value there."
            )
            console.warning(warning, **console.VERBATIM)
        if test.error:
            error = test.error.without_hint()
            # the annotation of each seed already says why
            echo_warning((), error_details(error), annotation="", commands=error.debug_commands)

    def _keep_seed_secret(self, name: str, seed: _Candidate, *, tested: bool) -> _KeptSeed:
        if not tested and seed.source == "exported":
            stored = self._stored_seed(name)
            if stored and stored != seed.value:
                advice = (
                    "The exported one differs, and was not tested and not saved. "
                    f"To replace the saved one, run `bake secret set {name}`."
                )
                return _KeptSeed(name, "kept the saved one", advice)
        verb = "kept" if seed.source == "stored" else "saved"
        if seed.source != "stored":
            self.vault().set(name, seed.value)
            in_file = self._file_cache(name)
            if in_file.get() != seed.value:
                msg = f"{name} was not saved to {in_file._cache_file()}"
                raise SecretError(msg)
        return _KeptSeed(name, f"tested, {verb}" if tested else f"{verb}, not tested")

    def _why_seeds_unreadable(self) -> str | None:
        if not self._saves_secrets():
            missing = self._seeds_to_export()
            return f"export {', '.join(missing)}" if missing else None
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
