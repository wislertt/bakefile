"""Miscellaneous test utilities - context, logger, flaky, paths, string helpers."""

import contextlib
import sys
import warnings
from collections.abc import Generator
from functools import wraps
from pathlib import Path

import keyring
import loguru
import pytest
from keyring.errors import KeyringError

from bake import context
from bake.ui.logger.utils import reset_all_logging_states
from bake.utils.settings import bake_settings


@pytest.fixture(scope="function", autouse=True)
def auto_cleanup_keyring(monkeypatch: pytest.MonkeyPatch):
    """Automatically track and cleanup all keyring entries created during test.

    Monkey patches keyring.set_password to track all (service, username) pairs,
    then deletes them after the test completes.
    """
    registered_keys: list[tuple[str, str]] = []
    keyring_set_password = keyring.set_password

    def tracked_set_password(service: str, username: str, password: str) -> None:
        registered_keys.append((service, username))
        return keyring_set_password(service, username, password)

    monkeypatch.setattr(keyring, "set_password", tracked_set_password)

    yield

    for service, username in registered_keys:
        with contextlib.suppress(KeyringError):
            keyring.delete_password(service, username)


@pytest.fixture
def mock_ctx(tmp_path: Path):
    return context(chdir=tmp_path, dry_run=True)


@pytest.fixture(scope="function", autouse=True)
def reset_all_logger_state():
    bake_settings._reset_logging()
    yield
    bake_settings._reset_logging()
    loguru.logger.remove()
    reset_all_logging_states()


def _flaky_on_ci(platform: str, max_retries: int = 5):
    """Internal decorator for flaky tests on specific platform CI."""

    on_ci = bake_settings.ci

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            is_target_platform = sys.platform == platform

            if not (is_target_platform and on_ci):
                return func(*args, **kwargs)

            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except AssertionError:
                    if attempt == max_retries - 1:
                        raise
            return None

        return wrapper

    return decorator


def flaky_on_macos_ci(max_retries: int = 5):
    """Decorator for flaky tests on macOS CI."""
    return _flaky_on_ci("darwin", max_retries)


def flaky_on_windows_ci(max_retries: int = 5):
    """Decorator for flaky tests on Windows CI."""
    return _flaky_on_ci("win32", max_retries)


def retry_on(error: type[BaseException], attempts: int = 3):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(1, attempts):
                try:
                    return func(*args, **kwargs)
                except error as raised:
                    warnings.warn(
                        f"{func.__name__}: attempt {attempt} of {attempts} failed: {raised!r}",
                        stacklevel=2,
                    )
            return func(*args, **kwargs)

        return wrapper

    return decorator


@contextlib.contextmanager
def xfail_on_local_failure(warning: str | None = None) -> Generator[None, None, None]:
    """xfail if a wrapped assertion fails locally; enforce in CI."""
    try:
        yield
    except AssertionError:
        if bake_settings.github_actions:
            raise
        if warning is not None:
            warnings.warn(warning, stacklevel=2)
        pytest.xfail("local-only failure; enforced in CI")


@pytest.fixture(scope="session")
def examples_simple_dir() -> Path:
    return Path(__file__).parent.parent.parent / "examples" / "simple"


@pytest.fixture(scope="session")
def examples_python_package_dir() -> Path:
    return Path(__file__).parent.parent.parent / "examples" / "python-package"


def remove_whitespace(s: str) -> str:
    return "".join(s.split())


def _has_keyring_backend() -> bool:
    """Check if a working keyring backend is available."""
    try:
        # Try to access the keyring - will raise NoKeyringError if no backend
        return keyring.get_keyring() is not None
    except Exception:
        return False


def skip_if_no_keyring(func):
    """Decorator to skip test if no keyring backend is available."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        if not _has_keyring_backend():
            pytest.skip("No keyring backend available")
        return func(*args, **kwargs)

    return wrapper


def write_pyproject(folder: Path) -> None:
    # PythonSpace refuses to load in a folder without one
    pyproject = folder / "pyproject.toml"
    folder.mkdir(parents=True, exist_ok=True)
    if not pyproject.exists():
        pyproject.write_text('[project]\nname = "project"\nversion = "0.1.0"\n')
