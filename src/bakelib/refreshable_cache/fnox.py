import errno
import hashlib
import logging
import os
import re
import shutil
import stat
import subprocess
import tomllib
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from rich.text import Text

from bake.steps import machine_lock
from bake.ui.run import SubprocessEnv, run
from bakelib.refreshable_cache.cache import CachedT, CacheEntry, RefreshableCache
from bakelib.refreshable_cache.utils import FetchFn, SecretError, UserInputFetchFn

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
# fnox's bitwarden-sm provider reads FNOX_BWS_ACCESS_TOKEN, then BWS_ACCESS_TOKEN
FNOX_ENV_FALLBACKS: dict[str, tuple[str, ...]] = {"FNOX_BWS_ACCESS_TOKEN": ("BWS_ACCESS_TOKEN",)}

FNOX_ERROR_CODE = re.compile(r"fnox(?:::\w+)+")
FNOX_MISSING_ENTRY_CODES = frozenset(
    {"fnox::secret::not_found", "fnox::config::not_found", "fnox::profile::not_found"}
)


def run_fnox(
    cmd: list[str] | tuple[str, ...], env: SubprocessEnv | None = None
) -> subprocess.CompletedProcess[str]:
    """Spawn ``fnox`` through the universal runner, secret-safe and colorless.

    Values are secrets: argv (``set``) and stdout (``get``) must never be
    echoed, streamed, or logged — ``redact=True`` keeps them out of bake's
    DEBUG entries and failure dumps, ``echo=False`` off the console.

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
        )
    except FileNotFoundError as e:
        msg = _fnox_missing_error()
        raise SecretError(msg) from e


@dataclass(frozen=True)
class SeedSecretFetchFn(UserInputFetchFn):
    """Chicken-and-egg provider credential: the provider needs this very
    credential, so the user is the ONLY source."""

    label: str | None = "seed secret"

    def _no_terminal_hint(self) -> str:
        return "run `bake setup-fnox` interactively to set it"


def _auth_failed_hint(stderr: str) -> str | None:
    if "auth_failed" not in stderr:
        return None
    return (
        "Provider auth failed: its seed secret is missing or rejected. "
        "Run `bake setup-fnox` to store it again. If the provider's env var "
        "(such as FNOX_BWS_ACCESS_TOKEN or BWS_ACCESS_TOKEN) is exported in your shell, "
        "it may be stale: env wins over the store."
    )


def seed_secret_env_var(name: str) -> str | None:
    names = (name, *FNOX_ENV_FALLBACKS.get(name, ()))
    return next((each for each in names if os.environ.get(each)), None)


def seed_secret_in_env(name: str) -> bool:
    return seed_secret_env_var(name) is not None


def _missing_seed_secrets_hint(names: list[str]) -> str:
    one = len(names) == 1
    noun, verb, it = ("Seed secret", "is", "it") if one else ("Seed secrets", "are", "them")
    return (
        f"{noun} {', '.join(names)} {verb} not set, so fnox's provider cannot authenticate. "
        f"Run `bake setup-fnox` to store {it}, or export {it} in your shell."
    )


def _failure_summary(stderr: str | None) -> str:
    lines = Text.from_ansi(stderr or "").plain.strip().splitlines()
    # one line only: debug lines come before it, and the lines below it may quote the config file
    return next(
        (line for line in lines if line.startswith("Error: ")), next(iter(lines), "unknown error")
    )


def _failure_cause(stderr: str | None) -> str:
    summary = _failure_summary(stderr).removeprefix("Error: ")
    code = FNOX_ERROR_CODE.match(summary)
    return code.group() if code else summary


def _is_missing_entry(cause: str) -> bool:
    return cause in FNOX_MISSING_ENTRY_CODES


def _failure_message(command: str, stderr: str | None, hint: str | None = None) -> str:
    message = f"{command} failed: {_failure_summary(stderr)}"
    return f"{message}\n{hint}" if hint else message


def fetch_from_fnox(key: str, seed_secrets: Iterable[str] = ()) -> str:
    # bypass a user-enabled fnox daemon so our TTL stays the only invalidation layer
    result = run_fnox(["--no-daemon", "get", key])
    if result.returncode != 0:
        auth_failed = _auth_failed_hint(result.stderr or "")
        missing = [name for name in seed_secrets if not seed_secret_in_env(name)]
        hint = _missing_seed_secrets_hint(missing) if auth_failed and missing else None
        msg = _failure_message(f"fnox get {key}", result.stderr, None if hint else auth_failed)
        # bake drops the hint when the store cannot be read, since the seed may be in it
        raise SecretError(msg, hint=hint)
    return (result.stdout or "").strip()


@dataclass(frozen=True)
class FnoxFetchFn(FetchFn[str]):
    """FetchFn that shells out to ``fnox get`` (see ``run_fnox`` for the
    leak-safety constraints)."""

    def __call__(self) -> str:
        return fetch_from_fnox(self.key)


@dataclass(frozen=True)
class DeclaredFnoxFetchFn(FetchFn[str]):
    seed_secrets: tuple[str, ...]

    def __call__(self) -> str:
        return fetch_from_fnox(self.key, self.seed_secrets)


class FnoxCache(RefreshableCache[CachedT]):
    """Cache backend storing values age-encrypted in a local fnox-managed file.

    Spawns via ``run_fnox`` (see its docstring for the leak-safety constraints).
    Every operation uses only the active fnox profile's table.
    """

    age_key_file: ClassVar[Path | None] = None
    cache_file: ClassVar[Path | None] = None

    def _cache_file(self) -> Path:
        if self.cache_file is not None:
            return self.cache_file
        if env := os.environ.get(FNOX_CACHE_FILE_ENV):
            return Path(env)
        return _project_root() / FNOX_LOCAL_FILE

    def _age_key_file(self) -> Path:
        return self.age_key_file or DEFAULT_AGE_KEY_FILE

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
            self._swap_in_a_copy_with(data)
        logger.debug(
            f"FnoxCache: successfully set entry for "
            f"namespace='{self._namespace}', key='{self._key}'"
        )

    def _swap_in_a_copy_with(self, data: str) -> None:
        store = self._cache_file()
        # beside the path as given: fnox resolves a relative key_file from there, links unfollowed
        copy = store.with_name(FNOX_COPY_NAME.format(store=store.name))
        args = ["set", self._get_full_key(), data, "--provider", FNOX_CACHE_PROVIDER]
        try:
            # a killed bake may have left a read-only one
            copy.unlink(missing_ok=True)
            self._write_copy(copy)
            result = self._fnox("write", args, copy)
            if result.returncode != 0:
                raise self._store_error("write", _failure_cause(result.stderr))
            # fnox encrypts to the recipients in the file, so it exits 0 without a working age key
            if self._read(copy) != data:
                raise self._store_error("write", "the saved entry did not read back")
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
            copy.unlink(missing_ok=True)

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
        if self._has_cache_file("write"):
            with self._write_lock():
                result = self._fnox("write", ["remove", self._get_full_key()])
            if result.returncode == 0:
                return
            cause = _failure_cause(result.stderr)
            if not _is_missing_entry(cause):
                raise self._store_error("write", cause)
        logger.debug(
            "FnoxCache: entry not found for deletion "
            f"(namespace='{self._namespace}', key='{self._key}')"
        )

    def _has_cache_file(self, action: str) -> bool:
        try:
            self._cache_file().stat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        except OSError as e:
            raise self._store_error(action, str(e)) from e
        return True

    def _read(self, copy: Path | None = None) -> str | None:
        # fnox reports a missing file as `read_failed`, the same as one it may not read
        if copy is None and not self._has_cache_file("read"):
            return None
        # without --no-defaults fnox answers with the default profile's entry
        result = self._fnox("read", ["get", self._get_full_key(), "--no-defaults"], copy)
        if result.returncode == 0:
            return (result.stdout or "").strip()
        cause = _failure_cause(result.stderr)
        if _is_missing_entry(cause):
            return None
        raise self._store_error("read", cause)

    def _fnox(
        self, action: str, args: list[str], copy: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        cache_file = str(copy or self._cache_file())
        env = {
            # fnox prefers this key to the store's own key_file
            "FNOX_AGE_KEY": None,
            # fnox adds its global config.toml to any -c file, and none can exist under a file
            "FNOX_CONFIG_DIR": cache_file,
        }
        try:
            return run_fnox(["--no-daemon", "-c", cache_file, *args], env=env)
        except SecretError as e:
            raise self._store_error(action, e.message) from e

    def _store_error(self, action: str, cause: str) -> SecretError:
        message = f"cannot {action} {self._cache_file()}: {cause}"
        if "fnox::encryption::age::" in cause:
            message += (
                ". If the age key was replaced, restore the old age key, or delete "
                f"{self._cache_file()} and run `bake setup-fnox`"
            )
        if "decrypt_failed" in cause:
            message += (
                ". If only one entry is damaged, replace it with `bake secret set KEY` or "
                "`bake secret refresh KEY`, or delete it with `bake secret del KEY`"
            )
        return SecretError(message)

    def _write_copy(self, copy: Path) -> None:
        cache_file = self._cache_file()
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        _ensure_gitignored(cache_file)
        key_file = self._age_key_file()
        if cache_file.exists() and cache_file.stat().st_size > 0:
            self._check_age_key_file(key_file)
            shutil.copy(cache_file, copy)
            return
        if not key_file.exists():
            msg = f"age key not found: {key_file} — run `bake setup-fnox`"
            raise SecretError(msg)
        pubkey = _age_pubkey(key_file)
        logger.debug(f"FnoxCache: bootstrapping cache file '{cache_file}'")
        copy.write_text(
            f'[providers.{FNOX_CACHE_PROVIDER}]\ntype = "age"\n'
            # as_posix: backslashes would be invalid TOML basic-string escapes
            f'key_file = "{key_file.as_posix()}"\nrecipients = ["{pubkey}"]\n',
            encoding="utf-8",
        )
        copy.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def _check_age_key_file(self, key_file: Path) -> None:
        cache_file = self._cache_file()
        try:
            config = tomllib.loads(cache_file.read_text(encoding="utf-8"))
            used = config["providers"][FNOX_CACHE_PROVIDER]["key_file"]
        except (ValueError, KeyError, TypeError):
            return
        if not isinstance(used, str) or Path(used).resolve() == key_file.resolve():
            return
        cause = (
            f"it is encrypted with the age key {used}, but the age key is now {key_file}. "
            f"Set `fnox_age_key_file` back to {used}, or delete {cache_file} "
            "and run `bake setup-fnox`"
        )
        raise self._store_error("write", cause)


def _project_root() -> Path:
    root_markers = (".git", "fnox.toml", "bakefile.py")
    for candidate in [Path.cwd(), *Path.cwd().parents]:
        if any((candidate / marker).exists() for marker in root_markers):
            return candidate
    return Path.cwd()


def _ensure_gitignored(cache_file: Path) -> Path:
    gitignore = cache_file.parent / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(f"{FNOX_GITIGNORE_LINE}\n", encoding="utf-8")
        return gitignore
    content = gitignore.read_text(encoding="utf-8")
    lines = [line.strip() for line in content.splitlines()]
    if FNOX_GITIGNORE_LINE in lines:
        return gitignore
    with gitignore.open("a", encoding="utf-8") as file:
        separator = "" if not content or content.endswith("\n") else "\n"
        file.write(f"{separator}{FNOX_GITIGNORE_LINE}\n")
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
        msg = _failure_message(f"age-keygen -y {key_file}", result.stderr)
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
