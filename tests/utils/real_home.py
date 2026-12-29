"""Autouse guards that keep a test off the real fnox, age and keychain files."""

import os
import subprocess
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import keyring
import keyring.backend
import pytest

from bakelib.refreshable_cache import fnox as fnox_module

REAL_HOME = Path.home()
CHECKOUT = Path(__file__).parents[2]
SECRET_ENV_PREFIXES = ("FNOX_", "BWS_", "BAKE_FNOX_")
# each changes how fnox prints an error; some terminals set FORCE_HYPERLINK
FNOX_OUTPUT_ENVS = ("FORCE_HYPERLINK", "NO_GRAPHICS", "RUST_LOG")
# caches and toolchains, no secrets: without them each test downloads its own
_TOOL_FOLDERS = {
    "UV_CACHE_DIR": ".cache/uv",
    "UV_PYTHON_INSTALL_DIR": ".local/share/uv/python",
    "MISE_DATA_DIR": ".local/share/mise",
    "MISE_CACHE_DIR": ".cache/mise",
    "MISE_STATE_DIR": ".local/state/mise",  # which configs are trusted
    "RUSTUP_HOME": ".rustup",
    "CARGO_HOME": ".cargo",
}
_REAL_TOOL_FOLDERS = {
    name: str(REAL_HOME / folder)
    for name, folder in _TOOL_FOLDERS.items()
    if (REAL_HOME / folder).is_dir()
}


class InMemoryKeyring(keyring.backend.KeyringBackend):
    priority = 99

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        self._store.pop((service, username), None)


@pytest.fixture(autouse=True)
def isolate_keyring_backend() -> Generator[None]:
    # tests must not touch the OS keychain: xdist workers race on shared entries
    original = keyring.get_keyring()
    keyring.set_keyring(InMemoryKeyring())
    yield
    keyring.set_keyring(original)


@pytest.fixture(autouse=True)
def isolate_home(monkeypatch: pytest.MonkeyPatch, new_folder: Callable[[str], Path]) -> Path:
    home = new_folder("home")
    key_file = home / ".config" / "fnox" / "age.txt"
    # both modules read the real home at import
    for module in ("bakelib.refreshable_cache.fnox", "bakelib.spaces.misc.fnox"):
        monkeypatch.setattr(f"{module}.DEFAULT_AGE_KEY_FILE", key_file)
    for name in list(os.environ):
        if name.startswith(SECRET_ENV_PREFIXES) or name in FNOX_OUTPUT_ENVS:
            monkeypatch.delenv(name)
    for name, folder in _REAL_TOOL_FOLDERS.items():
        if name not in os.environ:
            monkeypatch.setenv(name, folder)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    # the checkout a test runs in may hold a real fnox.local.toml
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(home / "fnox.local.toml"))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.fail.Keyring")
    return home


@pytest.fixture(autouse=True)
def no_fnox_in_the_checkout(monkeypatch: pytest.MonkeyPatch) -> Generator[list[str]]:
    # without -c, fnox reads the checkout's fnox.local.toml, whose key file is in the real home
    reached: list[str] = []
    real_run = fnox_module.run

    def guarded(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "-c" not in cmd and Path.cwd().is_relative_to(CHECKOUT):
            # the verb and key only: a later argument may be a value
            reached.append(" ".join(cmd[:4]))
            raise AssertionError("a test ran fnox in this checkout: change to tmp_path, or fake it")
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(fnox_module, "run", guarded)
    yield reached
    # code under test may swallow the refusal, so it is raised again here
    assert not reached, f"ran fnox in this checkout: {', '.join(reached)}"
