import io
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar

import keyring
import pytest
from keyring.backends.fail import Keyring as NoKeyring
from keyring.errors import KeyringLocked
from typer.testing import CliRunner

from bake.ui import console
from bake.ui.logger import strip_ansi
from bakelib import FnoxSpace
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    FetchFn,
    NullFetchFn,
    UserInputFetchFn,
)
from tests.utils.fake_fnox import LOST_KEY, FakeFnox

pytestmark = pytest.mark.usefixtures("scratch_machine")

SEED = "FNOX_BWS_ACCESS_TOKEN"
SEED_FALLBACK = "BWS_ACCESS_TOKEN"
LONG_KEY = "A_KEY_WITH_A_NAME_FAR_LONGER_THAN_THE_TERMINAL_IS_WIDE"


class RemoteFetchFn(FetchFn[str]):
    def __call__(self) -> str:
        pytest.fail("list started a fetch")


def _fetch_fns() -> tuple[FetchFn[str | None], ...]:
    return (
        RemoteFetchFn("API_KEY"),
        NullFetchFn[str | None]("TYPED"),
        UserInputFetchFn("ASKED"),
        RemoteFetchFn(LONG_KEY),
    )


class KeyringBook(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return _fetch_fns()


class FnoxBook(FnoxSpace):
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Tok"}

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (*_fetch_fns(), *super().get_secret_fetch_fns())


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch) -> FakeFnox:
    fake = FakeFnox()
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


@pytest.fixture
def fnox_book(tmp_path: Path) -> FnoxBook:
    return FnoxBook(fnox_age_key_file=tmp_path / "age.txt")


def _entry(value: str) -> str:
    return json.dumps({"value": value, "timestamp": 1.0})


def _list(book: SecretUtils) -> tuple[int, list[str], str]:
    result = CliRunner().invoke(book._app, ["secret", "list"])
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "fake-" not in result.output
    return result.exit_code, strip_ansi(result.stdout).splitlines(), strip_ansi(result.stderr)


def test_keyring_list_prints_one_unwrapped_line_per_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "20")
    for key in ("API_KEY", "TYPED"):
        keyring.set_password("bakebook", key, _entry("fake-value"))

    code, lines, _ = _list(KeyringBook())

    assert code == 0
    assert lines == [
        "Secrets (namespace: bakebook):",
        "  API_KEY (fetched): cached",
        "  ASKED (typed): not set",
        f"  {LONG_KEY} (fetched): not cached",
        "  TYPED (typed): stored",
    ]


@pytest.mark.parametrize("coloured", [True, False])
def test_only_the_state_of_a_secret_has_colour(
    monkeypatch: pytest.MonkeyPatch, coloured: bool
) -> None:
    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (*_fetch_fns(), RemoteFetchFn("KEY_[bold]:key:_1"))

    shown = io.StringIO()
    terminal = console.Console(
        file=shown,
        force_terminal=True,
        color_system="standard" if coloured else None,
        no_color=not coloured,
        width=20,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "out", terminal)
    for key in ("API_KEY", "TYPED"):
        keyring.set_password("bakebook", key, _entry("fake-value"))

    _list(Book())

    green, dim, reset = ("\x1b[32m", "\x1b[2m", "\x1b[0m") if coloured else ("", "", "")
    assert shown.getvalue().splitlines() == [
        "Secrets (namespace: bakebook):",
        f"  API_KEY (fetched): {green}cached{reset}",
        f"  ASKED (typed): {dim}not set{reset}",
        f"  {LONG_KEY} (fetched): {dim}not cached{reset}",
        f"  KEY_[bold]:key:_1 (fetched): {dim}not cached{reset}",
        f"  TYPED (typed): {green}stored{reset}",
    ]


def test_fnox_list_shows_a_stored_seed_as_stored(fnox: FakeFnox, fnox_book: FnoxBook) -> None:
    for key in ("API_KEY", "TYPED", SEED):
        fnox.entries[f"bakebook__{key}"] = _entry("fake-value")

    code, lines, _ = _list(fnox_book)

    assert code == 0
    assert lines == [
        "Secrets (namespace: bakebook):",
        "  API_KEY (fetched): cached",
        "  ASKED (typed): not set",
        f"  {LONG_KEY} (fetched): not cached",
        f"  {SEED} (typed): stored",
        "  TYPED (typed): stored",
    ]


@pytest.mark.parametrize("variable", [SEED, SEED_FALLBACK])
@pytest.mark.parametrize("stored", [False, True])
def test_fnox_list_names_the_variable_a_seed_comes_from(
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    fnox_book: FnoxBook,
    variable: str,
    stored: bool,
) -> None:
    monkeypatch.setenv(variable, "fake-from-env")
    if stored:
        fnox.entries[f"bakebook__{SEED}"] = _entry("fake-stored")

    code, lines, _ = _list(fnox_book)

    assert code == 0
    assert f"  {SEED} (typed): set in the environment by {variable}" in lines


@pytest.mark.usefixtures("fnox")
def test_fnox_list_of_a_missing_cache_file_is_not_a_failure(
    fnox_book: FnoxBook, tmp_path: Path
) -> None:
    (tmp_path / "fnox.local.toml").unlink()

    code, lines, _ = _list(fnox_book)

    assert code == 0
    assert "  API_KEY (fetched): not cached" in lines
    assert f"  {SEED} (typed): not set" in lines


def _assert_unreadable(book: SecretUtils, cause: str) -> str:
    code, lines, stderr = _list(book)
    flat = "".join(stderr.replace("│", "").split())
    assert code == 1
    assert len(lines) == 1 + len(book.vault().list_cache_keys())
    assert all(line.endswith("): cannot be read") for line in lines[1:])
    assert flat.count("".join(cause.split())) == 1
    return flat


def test_keyring_list_gives_the_cause_of_an_unreadable_store_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locked(*_: str) -> None:
        raise KeyringLocked("keychain is locked")

    monkeypatch.setattr(keyring.get_keyring(), "get_password", locked)
    _assert_unreadable(KeyringBook(), "keychain is locked")


def test_list_without_a_keyring_says_so_once() -> None:
    keyring.set_keyring(NoKeyring())
    _assert_unreadable(KeyringBook(), "No recommended backend was available")


@pytest.mark.parametrize("code", [*LOST_KEY, "fnox::config::invalid_toml"])
def test_fnox_list_gives_the_cause_and_the_file_once(
    fnox: FakeFnox, fnox_book: FnoxBook, tmp_path: Path, code: str
) -> None:
    fnox.fails["get"] = code
    flat = _assert_unreadable(fnox_book, code)
    assert f"cannotread{tmp_path / 'fnox.local.toml'}:" in flat


@pytest.fixture(params=["keyring", "fnox"])
def stored_api_key(
    request: pytest.FixtureRequest, fnox: FakeFnox, fnox_book: FnoxBook
) -> Callable[[str], SecretUtils]:
    def put(raw: str) -> SecretUtils:
        if request.param == "keyring":
            keyring.set_password("bakebook", "API_KEY", raw)
            return KeyringBook()
        fnox.entries["bakebook__API_KEY"] = raw
        return fnox_book

    return put


def test_list_marks_only_the_entry_that_is_not_in_bakes_format(
    stored_api_key: Callable[[str], SecretUtils],
) -> None:
    code, lines, stderr = _list(stored_api_key("fake-garbage"))

    assert code == 1
    assert "  API_KEY (fetched): cannot be read" in lines
    assert "  TYPED (typed): not set" in lines
    assert "not in bake's format" in " ".join(stderr.replace("│", "").split())


def test_list_names_the_file_of_two_damaged_entries_once(
    fnox: FakeFnox, fnox_book: FnoxBook, tmp_path: Path
) -> None:
    for key in ("API_KEY", "TYPED"):
        fnox.entries[f"bakebook__{key}"] = "fake-garbage"

    code, _, stderr = _list(fnox_book)

    flat = "".join(stderr.replace("│", "").split())
    assert code == 1
    assert flat.count(f"FnoxCache:cannotread{tmp_path / 'fnox.local.toml'}:") == 1
    assert flat.count(str(tmp_path)) == 1
    for key in ("API_KEY", "TYPED"):
        assert flat.count(f"thestoredentryfor'{key}'isnotinbake'sformat") == 1


@pytest.mark.parametrize("empty", ["null", '""'])
def test_list_reads_an_empty_value_of_an_older_bake_as_no_entry(
    stored_api_key: Callable[[str], SecretUtils], empty: str
) -> None:
    code, lines, _ = _list(stored_api_key(f'{{"value": {empty}, "timestamp": 1.0}}'))

    assert code == 0
    assert "  API_KEY (fetched): not cached" in lines
