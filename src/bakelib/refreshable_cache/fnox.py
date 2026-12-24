import errno
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, ClassVar, Literal

from rich.text import Text

from bake.steps import machine_lock
from bake.ui.run import SubprocessEnv, run
from bakelib.refreshable_cache.cache import (
    CachedT,
    CacheEntry,
    RefreshableCache,
    StoreAction,
)
from bakelib.refreshable_cache.utils import (
    FetchDeclinedError,
    FetchFn,
    NullFetchFn,
    SecretError,
    exported_value,
)

logger = logging.getLogger(__name__)

#: SSOT for the age identity path; lives in this leaf module because both
#: the space and cache layers need it and the cache layer must not import spaces.
DEFAULT_AGE_KEY_FILE = Path.home() / ".config" / "fnox" / "age.txt"
#: Per-project cache file: lives next to ``fnox.toml``, gitignored — committed
#: config holds references only.
FNOX_LOCAL_FILE = "fnox.local.toml"
#: Gitignore pattern; covers the cache file and the copy a save writes beside it.
FNOX_GITIGNORE_LINE = "*.local.toml"
# fnox finds no provider in a file named `fnox.<anything>.toml`, `fnox.local.toml` aside
FNOX_COPY_NAME = "new-{store}.local.toml"
#: Provider name inside the cache file. MUST differ from any committed project
#: provider: fnox replaces same-named providers as a unit (no deep-merge), so
#: ``[providers.age]`` here would clobber the project's for every fnox read.
FNOX_CACHE_PROVIDER = "bake-cache-age"
#: Env override for the cache store; read at call time, not import.
FNOX_CACHE_FILE_ENV = "BAKE_FNOX_CACHE_FILE"
#: Files fnox merges into every plain `fnox get`, which git leaves out of a review.
FNOX_LOCAL_FILES = (FNOX_LOCAL_FILE, f".{FNOX_LOCAL_FILE}")
ON_WINDOWS = sys.platform == "win32"
# Windows has no path that names a process's stdin
STORE_ON_STDIN = not ON_WINDOWS
LOST_KEY_ADVICE = (
    ". If the age key was moved or replaced, restore the old age key, or delete {} and run "
    "`bake setup-fnox`"
)
FNOX_PROFILE_FILE_NAME = re.compile(r"\.?fnox\.(?!local\.toml$).+\.toml")
# fnox's bitwarden-sm provider reads FNOX_BWS_ACCESS_TOKEN, then BWS_ACCESS_TOKEN
FNOX_ENV_FALLBACKS: dict[str, tuple[str, ...]] = {"FNOX_BWS_ACCESS_TOKEN": ("BWS_ACCESS_TOKEN",)}

SeedSource = Literal["exported", "pasted", "stored"]
SEED_SOURCE_ADVICE: dict[SeedSource, str] = {
    "exported": "{} came from the environment, which wins over the store. Unset or update it.",
    "pasted": "{} is the value you pasted.",
    "stored": "{} came from the store. Run `bake setup-fnox` in a terminal to replace it.",
}

# fnox prints the code on its first line, or on a line of its own with NO_GRAPHICS set
FNOX_ERROR_CODE = re.compile(r"^(?:Error|diagnostic code): (fnox(?:::\w+)+)", re.MULTILINE)
FNOX_CONFIG_NOT_FOUND = "fnox::config::not_found"
FNOX_SECRET_NOT_FOUND = "fnox::secret::not_found"
PROVIDER_CLI_FAILED = "fnox::provider::cli_failed"
PROVIDER_SECRET_NOT_FOUND = "fnox::provider::secret_not_found"
# the codes fnox 1.54.0 has: text shaped like any other code may come from a config
FNOX_ERROR_CODES = frozenset(
    {
        "fnox::command::execution_failed",
        "fnox::command::not_specified",
        "fnox::command::replace_signal_setup",
        "fnox::command::replace_with_file_secrets",
        "fnox::command::replace_with_leases",
        "fnox::command::replace_with_redact",
        "fnox::config::default_provider_not_found",
        "fnox::config::error",
        "fnox::config::invalid_toml",
        FNOX_CONFIG_NOT_FOUND,
        "fnox::config::read_failed",
        "fnox::config::remote_write_not_recorded",
        "fnox::config::serialize_failed",
        "fnox::config::source_not_restored",
        "fnox::config::validation_failed",
        "fnox::config::validation_issue",
        "fnox::config::write_failed",
        "fnox::daemon::error",
        "fnox::editor::exit_failed",
        "fnox::editor::launch_failed",
        "fnox::encryption::age::decrypt_failed",
        "fnox::encryption::age::encrypt_failed",
        "fnox::encryption::age::identity_not_found",
        "fnox::encryption::age::identity_parse_failed",
        "fnox::encryption::age::identity_read_failed",
        "fnox::encryption::age::not_configured",
        "fnox::env::keys_rejected",
        "fnox::export::write_failed",
        "fnox::filter::invalid_regex",
        "fnox::import::encryption_failed",
        "fnox::import::parse_failed",
        "fnox::import::provider_unsupported",
        "fnox::import::read_failed",
        "fnox::import::read_only",
        "fnox::import::stdin_requires_force",
        "fnox::io::create_dir_failed",
        "fnox::io::error",
        "fnox::io::secret_file_read_failed",
        "fnox::io::stdin_read_failed",
        "fnox::json::error",
        "fnox::lease::contract_violation",
        "fnox::not_in_build",
        "fnox::plugin::error",
        "fnox::profile::inheritance_cycle",
        "fnox::profile::not_found",
        "fnox::provider::api_error",
        "fnox::provider::auth_failed",
        PROVIDER_CLI_FAILED,
        "fnox::provider::cli_not_found",
        "fnox::provider::config_cycle",
        "fnox::provider::config_resolution_failed",
        "fnox::provider::error",
        "fnox::provider::invalid_response",
        "fnox::provider::not_configured",
        PROVIDER_SECRET_NOT_FOUND,
        "fnox::provider::timed_out",
        "fnox::reencrypt::decrypt_failed",
        "fnox::reencrypt::encryption_failed",
        "fnox::scan::secrets_found",
        "fnox::secret::decode_failed",
        FNOX_SECRET_NOT_FOUND,
        "fnox::secret::read_only",
        "fnox::sync::encryption_failed",
        "fnox::sync::target_unsupported",
        "fnox::toml::error",
        "fnox::yaml::error",
    }
)
# the one error of fnox's own that has no code
FNOX_NO_CONFIG = re.compile(r"^Error:\W+No configuration file found in ", re.MULTILINE)
# Bitwarden answers a bad token with a 400, which fnox reports as `cli_failed`
BWS_REJECTION = r"\"error\":\s*\"invalid_client\""
FNOX_FALLBACK_REJECTION = re.compile(
    r"provider resolution failed: [^:]+: "
    rf"(authentication failed: |command failed: .*{BWS_REJECTION})",
    re.DOTALL,
)
FNOX_MISSING_ENTRY_CODES = frozenset(
    {FNOX_SECRET_NOT_FOUND, FNOX_CONFIG_NOT_FOUND, "fnox::profile::not_found"}
)
NO_CONFIG_REASON = "fnox found no config file"
# fnox's own text may quote its config or a provider's answer, so bake never shows it
FNOX_REASONS = {
    "fnox::config::invalid_toml": (
        "a fnox config file is not valid TOML, or holds a value fnox does not accept"
    ),
    FNOX_CONFIG_NOT_FOUND: NO_CONFIG_REASON,
    "fnox::config::read_failed": "fnox cannot read one of its config files",
    "fnox::config::validation_failed": "fnox refuses its config as not valid",
    "fnox::encryption::age::identity_not_found": "the age key is missing",
    "fnox::encryption::age::identity_read_failed": "the age key file is missing or cannot be read",
    "fnox::not_in_build": "this build of fnox leaves out a feature its config needs",
    PROVIDER_CLI_FAILED: "the provider's command failed",
    "fnox::provider::cli_not_found": "the provider's command-line tool is not installed",
    PROVIDER_SECRET_NOT_FOUND: (
        "the provider has no secret with the name the fnox config gives this key"
    ),
    FNOX_SECRET_NOT_FOUND: "the active fnox profile does not declare the key",
}
# every reason above, except the one that leaves the cause open
FNOX_NEXT_STEPS = {
    "fnox::config::invalid_toml": "Fix the fnox config file.",
    FNOX_CONFIG_NOT_FOUND: "Add a `fnox.toml` to the project, or run bake inside the project.",
    "fnox::config::read_failed": "Check that you may read the fnox config files.",
    "fnox::config::validation_failed": "Fix the fnox config file.",
    "fnox::encryption::age::identity_not_found": (
        "Restore the age key that the fnox config names for this key's provider."
    ),
    "fnox::encryption::age::identity_read_failed": (
        "Restore the age key file that the fnox config names, or check that you may read it."
    ),
    "fnox::not_in_build": "Install a fnox build that has the feature.",
    "fnox::provider::cli_not_found": "Install the tool, and check that it is on your `PATH`.",
    PROVIDER_SECRET_NOT_FOUND: (
        "Check the key's `value` in `fnox.toml` and the provider's project ID, if it has one, "
        "or add the secret to the provider."
    ),
    FNOX_SECRET_NOT_FOUND: (
        "Add the key to `fnox.toml`, or set `FNOX_PROFILE` to the profile that declares it."
    ),
}
UNKNOWN_FETCH_CAUSE_ADVICE = (
    "Check that this machine is online, that `fnox.toml` is right for this key, that the "
    "provider's project ID is set, if it has one, and that its command starts. After a rate "
    "limit, wait and try again."
)
UNKNOWN_CONFIG_CAUSE_ADVICE = "Check the fnox config files of this project."
CREDENTIAL_ADVICE: dict[SeedSource, str] = {
    "exported": (
        "Check also that {0} is complete, since a cut or mistyped credential can fail like this. "
        "It came from the environment: update it there, and `bake setup-fnox` tests it."
    ),
    "stored": (
        "Check also that {0} is complete, since a cut or mistyped credential can fail like this. "
        "`bake secret set {0}` replaces the stored one, and `bake setup-fnox` tests it."
    ),
}
FNOX_ADVICE = (
    "Run `fnox --version` in a terminal to see why, or reinstall fnox (`mise install --force fnox`)"
)
FNOX_DOES_NOT_RUN = f"`fnox --version` failed, so bake cannot use fnox here. {FNOX_ADVICE}"


def run_fnox(
    cmd: list[str] | tuple[str, ...],
    env: SubprocessEnv | None = None,
    input: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Spawn ``fnox`` through the universal runner, secret-safe and colorless.

    Values are secrets: pass one as ``input`` (``set`` reads stdin), never in
    ``cmd``, which any process list shows. stdout (``get``) must never be
    echoed, streamed, or logged — ``redact=True`` keeps it out of bake's
    DEBUG entries and failure dumps, ``echo=False`` off the console.

    Without ``input``, fnox gets an empty stdin: bake's own may hold the value
    that ``bake secret set`` has yet to read.

    ``color=False`` keeps the chain colorless: bake's runner force-sets
    ``FORCE_COLOR``/``CLICOLOR_FORCE`` for captured children, and CLIs in
    fnox's own child chain like ``bws`` then emit ANSI-colored JSON that
    fnox's parser rejects. (For anything ``color=False`` can't tame, the
    ``env`` override — ``None`` = remove a var entirely — is the escape
    hatch.)
    """
    try:
        return run(
            ["fnox", *cmd],
            stream=False,
            capture_output=True,
            check=False,
            echo=False,
            redact=True,
            color=False,
            # with NO_GRAPHICS set, fnox leaves the error code out of its first line
            env={"NO_GRAPHICS": None, **(env or {})},
            input=input or "",
        )
    except FileNotFoundError as e:
        msg = _fnox_missing_error()
        raise SecretError(msg) from e
    except OSError as e:
        msg = f"cannot start fnox: {e.strerror}. {FNOX_ADVICE}"
        raise SecretError(msg) from e


@cache
def check_fnox_runs() -> None:
    # a mise shim is on PATH even where it finds no fnox to run
    if run_fnox(["--version"]).returncode != 0:
        raise SecretError(FNOX_DOES_NOT_RUN)


@dataclass(frozen=True)
class SeedSecretFetchFn(NullFetchFn[str]):
    """Chicken-and-egg provider credential: the provider needs this very
    credential, so there is nowhere to fetch it from."""

    def __call__(self) -> str:
        hint = "Run `bake setup-fnox`, which asks for a seed secret, tests it and stores it."
        raise FetchDeclinedError(
            self.key,
            hint=hint,
            hint_when_stored="To test or replace it, run `bake setup-fnox`.",
        )


class ProviderRejectedError(SecretError):
    pass


def expand_home(path: Path) -> Path:
    # Path.expanduser raises for a user this machine does not have
    return Path(os.path.expanduser(path))


def has_age_key(key_file: Path) -> bool:
    try:
        key_file.stat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as e:
        msg = f"cannot read the age key {key_file}: {e.strerror}"
        raise SecretError(msg) from e
    return True


def seed_source_advice(sources: Mapping[str, SeedSource]) -> list[str]:
    return [SEED_SOURCE_ADVICE[source].format(name) for name, source in sources.items()]


def _seed_sources(seeds: Mapping[str, str | None]) -> dict[str, SeedSource]:
    variables = {name: _variable_holding(name, value) for name, value in seeds.items() if value}
    return {
        variable or name: "exported" if variable else "stored"
        for name, variable in variables.items()
    }


NO_CREDENTIAL = "has no credential, or rejected it"
NO_SEEDS_PASSED_HINT = (
    "bake passes a stored seed secret only when it is listed in `fnox_seed_secrets`, and only to "
    "fetch a key listed in `fnox_secrets`. "
    "If the provider's variable is set in the environment, unset or update it."
)


def _exported_variables(name: str) -> list[str]:
    names = (name, *FNOX_ENV_FALLBACKS.get(name, ()))
    return [each for each in names if exported_value(each)]


def seed_secret_env_var(name: str) -> str | None:
    return next(iter(_exported_variables(name)), None)


def _variable_holding(name: str, seed: str) -> str | None:
    variable = seed_secret_env_var(name)
    return variable if variable and os.environ[variable] == seed else None


def seed_secret_in_env(name: str) -> bool:
    return seed_secret_env_var(name) is not None


def _missing_seed_secrets_hint(names: list[str]) -> str:
    one = len(names) == 1
    noun, verb, it = ("Seed secret", "is", "it") if one else ("Seed secrets", "are", "them")
    return (
        f"{noun} {', '.join(names)} {verb} not set, so fnox's provider cannot authenticate. "
        f"Run `bake setup-fnox` to store {it}, or export {it} in your shell."
    )


def _plain(stderr: str | None) -> str:
    # rich drops the text before a lone \r, such as a provider's progress line
    return Text.from_ansi(re.sub(r"\r\n?", "\n", stderr or "")).plain


def _error_code(stderr: str | None) -> str | None:
    codes = FNOX_ERROR_CODE.findall(_plain(stderr))
    return next((code for code in codes if code in FNOX_ERROR_CODES), None)


def _why_no_output() -> tuple[str, str | None]:
    try:
        check_fnox_runs()
    except SecretError as e:
        # its message ends with the next step
        return e.message, ""
    return "fnox exited without printing an error", None


def _cause(stderr: str | None) -> tuple[str, str | None]:
    """Return the reason and its next step, which is None when bake cannot tell the cause."""
    code = _error_code(stderr)
    if code is not None:
        reason = FNOX_REASONS.get(code)
        return f"{reason} ({code})" if reason else code, FNOX_NEXT_STEPS.get(code)
    text = _plain(stderr)
    if FNOX_NO_CONFIG.search(text):
        return NO_CONFIG_REASON, FNOX_NEXT_STEPS[FNOX_CONFIG_NOT_FOUND]
    if not text.strip():
        return _why_no_output()
    unknown = FNOX_ERROR_CODE.search(text)
    return "an unknown fnox error" if unknown else "fnox gave no error code", None


def _failure_reason(stderr: str | None) -> str:
    return _cause(stderr)[0]


def _is_missing_entry(stderr: str | None) -> bool:
    return _error_code(stderr) in FNOX_MISSING_ENTRY_CODES


def _how_to_see_why(command: str, seeds: Mapping[str, str | None]) -> str:
    assignments = "".join(
        f'{name}="$({_command_that_reads(name)})" '
        for name, value in seeds.items()
        if value and not _variable_holding(name, value)
    )
    return (
        f"To see why, run `{assignments}{command}` in a terminal. "
        "bake leaves out fnox's message, since it can hold a secret."
    )


def _command_that_reads(name: str) -> str:
    # `bake secret get` prints an exported seed before the stored one
    unset = "".join(f"-u {variable} " for variable in _exported_variables(name))
    return f"{f'env {unset}' if unset else ''}bake secret get {name}"


def _is_rejection(code: str | None, stderr: str | None) -> bool:
    if code == PROVIDER_CLI_FAILED:
        return re.search(BWS_REJECTION, stderr or "") is not None
    return code == "fnox::provider::auth_failed"


def _failed_call(
    command: str, reason: str, next_steps: Iterable[str], how_to_see_why: str
) -> SecretError:
    lines = [f"{command} failed: {reason}", *next_steps]
    return SecretError("\n".join(line for line in lines if line), how_to_see_why=how_to_see_why)


def _config_files() -> list[Path]:
    listed = run_fnox(["config-files"])
    if listed.returncode != 0:
        command = "fnox config-files"
        reason, next_step = _cause(listed.stderr)
        steps = [UNKNOWN_CONFIG_CAUSE_ADVICE if next_step is None else next_step]
        raise _failed_call(command, reason, steps, _how_to_see_why(command, {}))
    return [Path(line) for line in (listed.stdout or "").splitlines()]


def _check_local_files(config_files: Iterable[Path]) -> None:
    for file in config_files:
        if file.name not in FNOX_LOCAL_FILES:
            continue
        try:
            if content := file.read_bytes():
                _check_store(file, content)
        except (OSError, _ForeignStoreError) as e:
            msg = f"cannot read {file}: {e}"
            raise SecretError(msg) from None


def checked_config_files() -> list[Path]:
    config_files = _config_files()
    _check_local_files(config_files)
    return config_files


def _may_have_a_default(key: str, config_files: Iterable[Path]) -> bool:
    defaults: set[str | None] = set()
    try:
        for path in config_files:
            config = tomllib.loads(path.read_text(encoding="utf-8-sig"))
            for table in (config, *config.get("profiles", {}).values()):
                # fnox does not list the file of a profile that another one inherits
                if "inherits" in table:
                    return True
                if key in table.get("secrets", {}):
                    defaults.add(table["secrets"][key].get("default"))
    except (OSError, ValueError, AttributeError, TypeError):
        return True
    return defaults != {None}


def _fetch_failure(
    key: str,
    result: subprocess.CompletedProcess[str],
    may_have_a_default: bool,
    seeds: Mapping[str, str | None],
) -> SecretError | None:
    command = f"fnox get {key}"
    # a plain `fnox get` says nothing about a key with `if_missing = "ignore"`
    option = "--if-missing error " if may_have_a_default else ""
    see_why = _how_to_see_why(f"fnox {option}get {key}", seeds)
    if result.returncode != 0:
        code = _error_code(result.stderr)
        if _is_rejection(code, result.stderr):
            return _rejection(command, f" ({code})", seeds, see_why)
        reason, next_step = _cause(result.stderr)
        steps = _unknown_cause_advice(seeds) if next_step is None else [next_step]
        if may_have_a_default and code == "fnox::config::error":
            optional = (
                "bake ran fnox with `--if-missing error`, so an optional key with no value "
                f"fails here though plain `{command}` works."
            )
            steps = [optional, *steps]
        return _failed_call(command, reason, steps, see_why)
    stderr = Text.from_ansi(result.stderr or "").plain
    # fnox exits 0 when it prints a `default`, and only its warning tells, in words that may change
    if not may_have_a_default or not stderr.strip():
        return None
    _, _, cause = stderr.partition(f"'{key}'")
    if FNOX_FALLBACK_REJECTION.search(cause):
        return _rejection(command, "", seeds, see_why)
    reason = "fnox warned, so bake cannot tell the value from a `default`"
    return _failed_call(command, reason, _unknown_cause_advice(seeds), see_why)


def _unknown_cause_advice(seeds: Mapping[str, str | None]) -> list[str]:
    credentials = _seed_sources(seeds).items()
    return [
        UNKNOWN_FETCH_CAUSE_ADVICE,
        *(CREDENTIAL_ADVICE[source].format(name) for name, source in credentials),
    ]


def _rejection(
    command: str, code: str, seeds: Mapping[str, str | None], see_why: str
) -> SecretError:
    missing = [name for name, value in seeds.items() if not value]
    advice = seed_source_advice(_seed_sources(seeds)) if seeds else [NO_SEEDS_PASSED_HINT]
    rejected = "rejected its credential" if seeds and not missing else NO_CREDENTIAL
    message = "\n".join([f"{command} failed: fnox's provider {rejected}{code}", *advice])
    if missing:
        # bake drops the hint when the store cannot be read, since the seed may be in it
        hint = _missing_seed_secrets_hint(missing)
        return SecretError(message, hint=hint, how_to_see_why=see_why)
    return ProviderRejectedError(message, how_to_see_why=see_why)


def fetch_from_fnox(key: str, seeds: Mapping[str, str | None] | None = None) -> str:
    # fnox hides its warning about a `default` at a lower RUST_LOG, or with `if_missing = "ignore"`
    env = {**(seeds or {}), "RUST_LOG": "warn", "NO_GRAPHICS": "1"}
    config_files = checked_config_files()
    may_have_a_default = _may_have_a_default(key, config_files)
    if may_have_a_default:
        env["FNOX_IF_MISSING"] = "error"
    # bypass a user-enabled fnox daemon so our TTL stays the only invalidation layer
    result = run_fnox(["--no-daemon", "get", key], env=env)
    failure = _fetch_failure(key, result, may_have_a_default, seeds or {})
    if failure is not None:
        raise failure
    # fnox ends the value with one newline of its own
    return (result.stdout or "").removesuffix("\n")


@dataclass(frozen=True)
class FnoxFetchFn(FetchFn[str]):
    """FetchFn that shells out to ``fnox get`` (see ``run_fnox`` for the
    leak-safety constraints)."""

    def check_fetch(self) -> None:
        checked_config_files()

    def __call__(self) -> str:
        return fetch_from_fnox(self.key)


@dataclass(frozen=True)
class DeclaredFnoxFetchFn(FetchFn[str]):
    read_seeds: Callable[[], Mapping[str, str | None]]

    def check_fetch(self) -> None:
        checked_config_files()

    def __call__(self) -> str:
        return fetch_from_fnox(self.key, self.read_seeds())


class FnoxCache(RefreshableCache[CachedT]):
    """Cache backend storing values age-encrypted in a local fnox-managed file.

    Spawns via ``run_fnox`` (see its docstring for the leak-safety constraints).
    Every operation uses only the active fnox profile's table.
    """

    age_key_file: ClassVar[Path | None] = None
    cache_file: ClassVar[Path | None] = None

    def _cache_file(self) -> Path:
        env = os.environ.get(FNOX_CACHE_FILE_ENV)
        path = self.cache_file or (Path(env) if env else _project_root() / FNOX_LOCAL_FILE)
        if FNOX_PROFILE_FILE_NAME.fullmatch(path.name):
            msg = (
                f"cannot use {path} as the store: fnox takes a file named `{path.name}` for a "
                f"profile's config and finds no secret in it. Set `{FNOX_CACHE_FILE_ENV}` or "
                f"`FnoxCache.cache_file` to another name, such as `{FNOX_LOCAL_FILE}`"
            )
            raise SecretError(msg)
        return path

    def store_name(self) -> str:
        return self._cache_file().name

    def _age_key_file(self) -> Path:
        return expand_home(self.age_key_file or DEFAULT_AGE_KEY_FILE)

    def _get_full_key(self) -> str:
        # fnox secret names must be valid env-var names (letters/digits/
        # underscores) — "namespace:key" from the base class is rejected.
        # re.ASCII keeps \W identical to the spelled-out [^A-Za-z0-9_]
        # (without it \W would spare non-ascii word chars like é)
        return re.sub(r"\W", "_", f"{self._namespace}__{self._key}", flags=re.ASCII)

    def _get_entry(self) -> CacheEntry[CachedT] | None:
        logger.debug(
            f"FnoxCache: getting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        data = self._read()
        if data is None:
            logger.debug(
                f"FnoxCache: cache miss for namespace='{self._namespace}', key='{self._key}'"
            )
            return None
        logger.debug(f"FnoxCache: cache hit for namespace='{self._namespace}', key='{self._key}'")
        try:
            return self._deserialize_entry(data.encode())
        except SecretError as e:
            raise self._store_error("read", e.message) from None

    def set(self, value: CachedT) -> None:
        logger.debug(
            f"FnoxCache: setting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        data = self._serialize_entry(value).decode()
        with self._write_lock():
            self._save_entry(data)
        logger.debug(
            f"FnoxCache: successfully set entry for "
            f"namespace='{self._namespace}', key='{self._key}'"
        )

    def store_again(self) -> None:
        with self._write_lock():
            data = self._read()
            if data is not None:
                self._save_entry(data)

    def _save_entry(self, data: str) -> None:
        text = self._text_to_write()
        # fnox trims stdin, which is safe for `data`: it is JSON, so a value's own spaces are quoted
        args = ["set", self._get_full_key(), "--provider", FNOX_CACHE_PROVIDER, "--env", "false"]
        with self._copy_to_swap_in(text) as copy:
            result = self._fnox("write", args, copy, input=data)
            if result.returncode != 0:
                raise self._store_error("write", _failure_reason(result.stderr))
            saved = self._checked_text("write", copy)
            # fnox encrypts to the recipients in the file, so it exits 0 without a working age key
            if saved is None or self._read_from(copy, saved) != data:
                raise self._store_error("write", "the saved entry did not read back")

    def _text_to_write(self) -> str:
        return self._checked_text("write", self._cache_file()) or self._new_store_text()

    def check_usable(self, action: StoreAction) -> None:
        if action == "delete" and not self._has_cache_file():
            return
        self._text_to_write()
        self._refuse_links_out(self._cache_file())
        try:
            check_fnox_runs()
        except SecretError as e:
            raise self._store_error("write", e.message) from e

    @contextmanager
    def _copy_to_swap_in(self, text: str) -> Generator[Path]:
        store = self._cache_file()
        self._refuse_links_out(store)
        store.parent.mkdir(parents=True, exist_ok=True)
        _ensure_gitignored(store)
        copy = store.with_name(FNOX_COPY_NAME.format(store=store.name))
        try:
            # a killed bake may have left one
            _delete_copy(copy)
            copy.touch(mode=0o600, exist_ok=False)
            copy.write_text(text, encoding="utf-8")
            if store.exists():
                shutil.copymode(store, copy)
            yield copy
            copy.replace(store.resolve())
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            cause = (
                "it links to another filesystem, where bake cannot swap in the new file. Set "
                f"`{FNOX_CACHE_FILE_ENV}` to {store.resolve()}, or replace the link with the file"
            )
            raise self._store_error("write", cause) from e
        finally:
            _delete_copy(copy)

    def _refuse_links_out(self, store: Path) -> None:
        root, gitignore = _project_root().resolve(), store.with_name(".gitignore")
        # the user's own environment or bakefile may keep the store outside the project
        if not store.parent.resolve().is_relative_to(root):
            return
        if not (target := store.resolve()).is_relative_to(root):
            cause = (
                f"it is a link that leaves the project, to {target}. Delete the link or, if you "
                f"made it, set `{FNOX_CACHE_FILE_ENV}` to {target}"
            )
            raise self._store_error("write", cause)
        if not (target := gitignore.resolve()).is_relative_to(root):
            cause = (
                f"{gitignore}, which must list `{FNOX_GITIGNORE_LINE}`, is a link that leaves the "
                f"project, to {target}. Replace the link with a file"
            )
            raise self._store_error("write", cause)

    @contextmanager
    def _write_lock(self) -> Generator[None]:
        # pre-3.15-lazy
        from filelock import FileLock

        store = str(self._cache_file().resolve())
        name = f"fnox-store-{hashlib.sha256(store.encode()).hexdigest()[:16]}.lock"
        locks_dir = machine_lock.machine_locks_dir()
        try:
            locks_dir.mkdir(parents=True, exist_ok=True)
            # machine_lock() would write this command line, and so the value, to its holder file
            with FileLock(locks_dir / name, preserve_lock_file=True, fallback_to_soft=False):
                yield
        except OSError as e:
            raise self._store_error("write", str(e)) from e

    def delete(self) -> None:
        logger.debug(
            f"FnoxCache: deleting entry for namespace='{self._namespace}', key='{self._key}'"
        )
        if self._has_cache_file():
            with self._write_lock():
                self._remove_entry()

    def _has_cache_file(self) -> bool:
        try:
            self._cache_file().stat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        except OSError as e:
            raise self._store_error("write", str(e)) from e
        return True

    def _remove_entry(self) -> None:
        text = self._checked_text("write", self._cache_file())
        if text is None:
            return
        with self._copy_to_swap_in(text) as copy:
            result = self._fnox("write", ["remove", self._get_full_key()], copy)
            if result.returncode != 0 and not _is_missing_entry(result.stderr):
                raise self._store_error("write", _failure_reason(result.stderr))
            if self._checked_text("write", copy) is None:
                raise self._store_error("write", "fnox left the file empty")

    def _read(self) -> str | None:
        store = self._cache_file()
        text = self._checked_text("read", store)
        return None if text is None else self._read_from(store, text)

    def _read_from(self, file: Path, text: str) -> str | None:
        # without --no-defaults fnox answers with the default profile's entry
        args = ["get", self._get_full_key(), "--no-defaults"]
        if STORE_ON_STDIN:
            # fnox gets the text bake checked, whatever happens to the file meanwhile
            result = self._fnox("read", args, Path("/dev/stdin"), input=text)
        else:
            result = self._fnox("read", args, file)
        if result.returncode == 0:
            return (result.stdout or "").strip()
        if _is_missing_entry(result.stderr):
            return None
        raise self._store_error("read", _failure_reason(result.stderr))

    def _checked_text(self, action: str, file: Path) -> str | None:
        try:
            content = file.read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            content = b""
        except OSError as e:
            raise self._store_error(action, str(e)) from e
        if not content and action != "write":
            return None
        try:
            parsed = _check_store(file, content)
        except _ForeignStoreError as e:
            raise self._store_error(action, str(e)) from None
        if parsed is None:
            return None
        self._check_age_key(action, parsed)
        return _store_text(self._age_key_file(), parsed.recipient, parsed.tables)

    def _fnox(
        self,
        action: str,
        args: list[str],
        file: Path,
        input: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = {
            # fnox prefers this key to the store's own key_file
            "FNOX_AGE_KEY": None,
            # fnox adds its global config.toml to any -c file, and none can exist under a file
            "FNOX_CONFIG_DIR": str(self._cache_file()),
        }
        try:
            return run_fnox(["--no-daemon", "-c", str(file), *args], env=env, input=input)
        except SecretError as e:
            raise self._store_error(action, e.message) from e

    def _store_error(self, action: str, cause: str) -> SecretError:
        message = f"cannot {action} {self._cache_file()}: {cause}"
        if "fnox::encryption::age::" in cause:
            message += LOST_KEY_ADVICE.format(self._cache_file())
        if "decrypt_failed" in cause:
            message += (
                ". If only one entry is damaged, replace it with `bake secret set KEY` or "
                "`bake secret refresh KEY`, or delete it with `bake secret del KEY`"
            )
        return SecretError(message)

    def _new_store_text(self) -> str:
        key_file = self._age_key_file()
        if not has_age_key(key_file):
            msg = f"age key not found: {key_file} — run `bake setup-fnox`"
            raise SecretError(msg)
        logger.debug(f"FnoxCache: bootstrapping cache file '{self._cache_file()}'")
        return _store_text(key_file, _age_pubkey(key_file), {})

    def _check_age_key(self, action: str, store: "_ParsedStore") -> None:
        cache_file, key_file = self._cache_file(), self._age_key_file()
        if expand_home(Path(store.key_file)).resolve() != key_file.resolve():
            cause = (
                f"it is encrypted with the age key {store.key_file}, but the age key is now "
                f"{key_file}. Set `fnox_age_key_file` back to {store.key_file}, or delete "
                f"{cache_file} and run `bake setup-fnox`"
            )
            raise self._store_error(action, cause)
        try:
            cause = None if has_age_key(key_file) else f"cannot find the age key {key_file}"
            if cause is None and _age_pubkey(key_file) != store.recipient:
                cause = f"its values are encrypted for another age key than {key_file}"
        except SecretError as e:
            raise self._store_error(action, e.message) from e
        if cause is not None:
            raise self._store_error(action, cause + LOST_KEY_ADVICE.format(cache_file))


class _ForeignStoreError(Exception):
    pass


@dataclass(frozen=True)
class _ParsedStore:
    key_file: str
    recipient: str
    #: by the header of each table of entries
    tables: dict[str, dict[str, Any]]


def _check_store(file: Path, content: bytes) -> _ParsedStore | None:
    if _is_tracked(file) or _is_tracked(file.resolve()):
        msg = (
            "git tracks it, so the repo's content could choose what bake runs and stores. "
            f"The store is only a local copy: run `git rm --cached {file.name}` in its folder, "
            "delete it and run `bake setup-fnox`"
        )
        raise _ForeignStoreError(msg)
    if not content:
        return None
    try:
        return _parse_store(content)
    except _ForeignStoreError as e:
        msg = (
            f"bake did not write it like this: {e}. If you wrote it by hand, move its content to "
            "`fnox.toml`, then delete it. Otherwise it is only a local copy, so delete it and run "
            "`bake setup-fnox`"
        )
        raise _ForeignStoreError(msg) from None


def _table_of(value: object, fields: set[str], name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        msg = f"{name} is not a table"
        raise _ForeignStoreError(msg)
    for field in value:
        if field not in fields:
            msg = f"{name} holds {field!r}"
            raise _ForeignStoreError(msg)
    return value


def _parse_store(content: bytes) -> _ParsedStore:
    try:
        parsed = tomllib.loads(content.decode())
    except (ValueError, RecursionError):
        msg = "it is not valid TOML"
        raise _ForeignStoreError(msg) from None
    config = _table_of(parsed, {"providers", "secrets", "profiles"}, "the file")
    providers = _table_of(config.get("providers"), {FNOX_CACHE_PROVIDER}, "`providers`")
    fields = {"type", "key_file", "recipients"}
    provider = _table_of(providers.get(FNOX_CACHE_PROVIDER), fields, "its provider")
    match provider:
        case {"type": "age", "key_file": str(key_file), "recipients": [str(recipient)]}:
            return _ParsedStore(key_file, recipient, _entry_tables(config))
    msg = "its provider is not `age` with one key file and one recipient"
    raise _ForeignStoreError(msg)


def _entry_tables(config: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    tables = {"secrets": config.get("secrets", {})}
    profiles = config.get("profiles", {})
    for name, profile in _table_of(profiles, set(profiles), "`profiles`").items():
        entries = _table_of(profile, {"secrets"}, f"profile {name!r}").get("secrets", {})
        tables[f"profiles.{json.dumps(name, ensure_ascii=False)}.secrets"] = entries
    for header, entries in tables.items():
        for name, entry in _table_of(entries, set(entries), f"`{header}`").items():
            _check_entry(name, entry)
    return tables


def _is_entry_name(name: str) -> bool:
    # any name but bake's `<namespace>__<key>` would answer a fetch in the remote's place
    return re.fullmatch(r"\w+", name, re.ASCII) is not None and "__" in name[:-1]


def _check_entry(name: str, entry: object) -> None:
    fields = _table_of(entry, {"provider", "value", "env"}, f"entry {name!r}")
    match fields:
        case {"provider": provider, "value": str()} if provider == FNOX_CACHE_PROVIDER:
            if _is_entry_name(name) and fields.get("env", False) is False:
                return
    msg = f"entry {name!r} is not one bake writes"
    raise _ForeignStoreError(msg)


def _store_text(key_file: Path, recipient: str, tables: Mapping[str, dict[str, Any]]) -> str:
    # a JSON string is a valid TOML one; as_posix since the key file may be a Windows path
    def quoted(text: str) -> str:
        return json.dumps(text, ensure_ascii=False)

    text = (
        f'[providers.{FNOX_CACHE_PROVIDER}]\ntype = "age"\n'
        f"key_file = {quoted(key_file.absolute().as_posix())}\nrecipients = [{quoted(recipient)}]\n"
    )
    for header, entries in ({"secrets": {}} | dict(tables)).items():
        text += f"\n[{header}]\n"
        for name, entry in entries.items():
            env = ", env = false" if "env" in entry else ""
            value = quoted(entry["value"])
            text += f'{name} = {{ provider = "{FNOX_CACHE_PROVIDER}", value = {value}{env} }}\n'
    return text


def _is_tracked(file: Path) -> bool:
    git = shutil.which("git")
    if git is None or not file.parent.is_dir():
        return False
    # resolved, since git lists nothing beyond a linked folder
    folder = file.parent.resolve()
    work_tree = next((p for p in [folder, *folder.parents] if (p / ".git").exists()), None)
    if work_tree is None:
        return False
    path = (folder / file.name).relative_to(work_tree).as_posix()
    # a git hook's variables would point at another repo or index
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    # a committed folder can pass for a bare repo, whose config names commands git would run
    safe_config = ["-c", "safe.bareRepository=explicit", "-c", "core.fsmonitor=false"]
    listed = subprocess.run(
        # a filesystem that ignores case opens a tracked FNOX.local.toml as the store
        [git, *safe_config, "ls-files", "--", f":(icase,literal){path}"],
        cwd=work_tree,
        env=env,
        capture_output=True,
        check=False,
    )
    return listed.returncode == 0 and bool(listed.stdout)


def _project_root() -> Path:
    root_markers = (".git", "fnox.toml", "bakefile.py")
    for candidate in [Path.cwd(), *Path.cwd().parents]:
        if any((candidate / marker).exists() for marker in root_markers):
            return candidate
    return Path.cwd()


def _delete_copy(copy: Path) -> None:
    try:
        copy.unlink(missing_ok=True)
    except PermissionError:
        # Windows deletes no read-only file; a hard link shares that attribute with another file
        if not ON_WINDOWS or copy.lstat().st_nlink > 1:
            raise
        # on Windows os.chmod changes a link itself, while Path.chmod follows it
        os.chmod(copy, stat.S_IWRITE)
        copy.unlink(missing_ok=True)


def _ensure_gitignored(cache_file: Path) -> Path:
    gitignore = cache_file.parent / ".gitignore"
    rule = FNOX_GITIGNORE_LINE.encode()
    # bytes, since git takes a file in any encoding
    content = gitignore.read_bytes() if gitignore.exists() else b""
    if rule in [line.strip() for line in content.splitlines()]:
        return gitignore
    with gitignore.open("ab") as file:
        separator = b"" if not content or content.endswith(b"\n") else b"\n"
        file.write(separator + rule + b"\n")
    return gitignore


def _age_pubkey(key_file: Path) -> str:
    age_keygen = shutil.which("age-keygen")
    if age_keygen is None:
        msg = "age-keygen not found. Install it (`mise install age`) or run `bake setup-dev`."
        raise SecretError(msg)
    result = subprocess.run(
        [age_keygen, "-y", str(key_file)], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        detail = next(iter(result.stderr.strip().splitlines()), "unknown error")
        msg = f"age-keygen -y {key_file} failed: {detail}"
        raise SecretError(msg)
    pubkeys = result.stdout.split()
    if len(pubkeys) != 1:
        msg = (
            f"{key_file} holds {len(pubkeys)} identities, but bake needs exactly one. "
            "Keep one in the file, or set `fnox_age_key_file` to a file with one"
        )
        raise SecretError(msg)
    return pubkeys[0]


def _fnox_missing_error() -> str:
    found = shutil.which("fnox")
    if found is not None and "shims" in Path(found).parts:
        return (
            "fnox shim cannot resolve outside a mise-configured dir. "
            "Run from a project with fnox in .mise.toml, or `mise use -g fnox`."
        )
    return (
        "fnox not found. Install it (`mise install fnox`) or run `bake setup-dev` in your project."
    )
