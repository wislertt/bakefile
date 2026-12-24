import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar

import keyring
import pytest
from keyring.backends.fail import Keyring as NoKeyring
from keyring.errors import KeyringLocked

from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib import FnoxSpace
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    FetchFn,
    NullFetchFn,
    SecretError,
    UserInputFetchFn,
)
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import record_terminal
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
    result = invoke_in_bake(book, ["secret", "list"])
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "fake-" not in result.output
    return result.exit_code, strip_ansi(result.stdout).splitlines(), strip_ansi(result.stderr)


def _cells(lines: list[str]) -> list[list[str]]:
    return [re.split(r" {2,}", line) for line in lines]


def _flat(stderr: str) -> str:
    return "".join(stderr.replace(MARKS.gutter, "").split())


def test_keyring_list_prints_one_unwrapped_line_per_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "20")
    for key in ("API_KEY", "TYPED"):
        keyring.set_password("bakebook", key, _entry("fake-value"))

    code, lines, _ = _list(KeyringBook())

    assert code == 0
    width = len(LONG_KEY)
    assert lines == [
        f"{MARKS.ok} {'API_KEY':{width}}  saved on this machine",
        f"{MARKS.skip} {'ASKED':{width}}  not saved yet, bake asks you for it on first use",
        f"{MARKS.skip} {LONG_KEY}  not saved yet, bake fetches it on first use",
        f"{MARKS.ok} {'TYPED':{width}}  saved on this machine, set by you",
    ]


@pytest.mark.parametrize(
    ("exported", "note"),
    [
        ("fake-from-env", "bake takes it from the environment on first use"),
        (" ", "bake asks you for it on first use"),
        (None, "bake asks you for it on first use"),
    ],
)
def test_list_says_where_an_unsaved_asked_key_will_come_from(
    monkeypatch: pytest.MonkeyPatch, exported: str | None, note: str
) -> None:
    if exported is None:
        monkeypatch.delenv("ASKED", raising=False)
    else:
        monkeypatch.setenv("ASKED", exported)

    code, lines, _ = _list(KeyringBook())

    assert code == 0
    assert [f"{MARKS.skip} ASKED", f"not saved yet, {note}"] in _cells(lines)


@pytest.mark.parametrize("coloured", [True, False])
def test_the_mark_and_state_of_a_secret_have_colour_and_its_source_is_dim(
    monkeypatch: pytest.MonkeyPatch, coloured: bool
) -> None:
    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (
                RemoteFetchFn("API_KEY"),
                NullFetchFn[str | None]("TYPED"),
                RemoteFetchFn("KEY_[bold]:key:_1"),
            )

    shown, terminal = record_terminal(coloured=coloured)
    monkeypatch.setattr(console, "out", terminal)
    keyring.set_password("bakebook", "API_KEY", _entry("fake-value"))

    _list(Book())

    def sgr(code: int, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if coloured else text

    bold, dim, green = 1, 2, 32
    gap = " " * 10
    assert shown.getvalue().splitlines() == [
        f"{sgr(green, MARKS.ok)} {sgr(bold, 'API_KEY')}{gap}  "
        f"{sgr(green, 'saved on this machine')}",
        f"{sgr(dim, MARKS.skip)} {sgr(bold, 'KEY_[bold]:key:_1')}  "
        f"{sgr(dim, 'not saved yet')}{sgr(dim, ', bake fetches it on first use')}",
        f"{sgr(dim, MARKS.skip)} {sgr(bold, 'TYPED')}{gap}    "
        f"{sgr(dim, 'not saved')}{sgr(dim, ', run `bake secret set TYPED`')}",
    ]


def test_an_unreadable_secret_is_red_with_its_cause_uncoloured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keyring.set_keyring(NoKeyring())
    shown, terminal = record_terminal(coloured=True)
    monkeypatch.setattr(console, "out", terminal)
    monkeypatch.setattr(console, "err", terminal)

    _list(KeyringBook())

    lines = shown.getvalue().splitlines()
    assert lines[0].startswith(f"\x1b[31m{MARKS.fail}\x1b[0m \x1b[1mAPI_KEY\x1b[0m")
    assert "\x1b[31mcannot be read\x1b[0m" in lines[0]
    assert lines[4].startswith(f"  \x1b[2m{MARKS.gutter}\x1b[0m KeyringCache: No recommended")


def test_fnox_list_shows_a_saved_seed_as_saved(fnox: FakeFnox, fnox_book: FnoxBook) -> None:
    for key in ("API_KEY", "TYPED", SEED):
        fnox.entries[f"bakebook__{key}"] = _entry("fake-value")

    code, lines, _ = _list(fnox_book)

    assert code == 0
    assert _cells(lines) == [
        [f"{MARKS.ok} API_KEY", "saved on this machine"],
        [f"{MARKS.skip} ASKED", "not saved yet, bake asks you for it on first use"],
        [f"{MARKS.skip} {LONG_KEY}", "not saved yet, bake fetches it on first use"],
        [f"{MARKS.ok} {SEED}", "saved on this machine, set by you"],
        [f"{MARKS.ok} TYPED", "saved on this machine, set by you"],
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
    row = [f"{MARKS.ok} {SEED}", f"set in the environment by {variable}"]
    assert row in _cells(lines)


@pytest.mark.usefixtures("fnox")
def test_fnox_list_of_a_missing_cache_file_is_not_a_failure(
    fnox_book: FnoxBook, tmp_path: Path
) -> None:
    (tmp_path / "fnox.local.toml").unlink()

    code, lines, _ = _list(fnox_book)

    assert code == 0
    assert [f"{MARKS.skip} API_KEY", "not saved yet, bake fetches it on first use"] in _cells(lines)
    assert [f"{MARKS.skip} {SEED}", "not saved, run `bake setup-fnox`"] in _cells(lines)


def _assert_unreadable(book: SecretUtils, cause: str) -> str:
    code, lines, stderr = _list(book)
    flat = _flat(stderr)
    assert code == 1
    assert [cells[:2] for cells in _cells(lines)] == [
        [f"{MARKS.fail} {key}", "cannot be read"] for key in sorted(book.vault().list_cache_keys())
    ]
    assert all(line.startswith(f"  {MARKS.gutter} ") for line in stderr.splitlines())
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
    assert [f"{MARKS.fail} API_KEY", "cannot be read"] in _cells(lines)
    assert [f"{MARKS.skip} TYPED", "not saved, run `bake secret set TYPED`"] in _cells(lines)
    assert "notinbake'sformat" in _flat(stderr)
    assert "`bakesecretdelAPI_KEY`" in _flat(stderr)


def test_on_one_screen_the_cause_follows_the_last_secret_it_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keyring.set_password("bakebook", "API_KEY", "fake-garbage")
    shown, terminal = record_terminal(coloured=False)
    monkeypatch.setattr(console, "out", terminal)
    monkeypatch.setattr(console, "err", terminal)

    _list(KeyringBook())

    marks = [line.split()[0] for line in shown.getvalue().splitlines()]
    assert marks == [MARKS.fail, MARKS.gutter, MARKS.skip, MARKS.skip, MARKS.skip]


class SeedOnly(FnoxSpace):
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Tok"}


def test_list_gives_an_unreadable_store_its_own_row_when_every_secret_is_in_the_environment(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, tmp_path: Path
) -> None:
    monkeypatch.setenv(SEED, "fake-from-env")
    fnox.fails["get"] = LOST_KEY[0]

    code, lines, stderr = _list(SeedOnly(fnox_age_key_file=tmp_path / "age.txt"))

    assert code == 1
    assert _cells(lines) == [[f"{MARKS.ok} {SEED}", f"set in the environment by {SEED}"]]
    row, *causes = stderr.splitlines()
    assert row == f"{MARKS.fail} fnox.local.toml  cannot be read"
    assert causes[0].startswith(f"  {MARKS.gutter} ")
    assert LOST_KEY[0] in _flat(stderr)


def test_list_calls_a_store_whose_file_name_is_refused_just_store(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, tmp_path: Path
) -> None:
    monkeypatch.setenv(SEED, "fake-from-env")
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(tmp_path / "fnox.production.toml"))

    code, _, stderr = _list(SeedOnly(fnox_age_key_file=tmp_path / "age.txt"))

    assert code == 1
    assert stderr.splitlines()[0] == f"{MARKS.fail} store  cannot be read"
    assert "BAKE_FNOX_CACHE_FILE" in stderr
    assert fnox.entries == {}


def test_list_names_the_file_of_two_damaged_entries_once(
    fnox: FakeFnox, fnox_book: FnoxBook, tmp_path: Path
) -> None:
    for key in ("API_KEY", "TYPED"):
        fnox.entries[f"bakebook__{key}"] = "fake-garbage"

    code, _, stderr = _list(fnox_book)

    flat = _flat(stderr)
    assert code == 1
    assert flat.count(f"FnoxCache:cannotread{tmp_path / 'fnox.local.toml'}:") == 1
    assert flat.count(str(tmp_path)) == 1
    for key in ("API_KEY", "TYPED"):
        assert flat.count(f"thesavedentryfor'{key}'isnotinbake'sformat") == 1


@pytest.mark.parametrize("empty", ["null", '""'])
def test_list_reads_an_empty_value_of_an_older_bake_as_no_entry(
    stored_api_key: Callable[[str], SecretUtils], empty: str
) -> None:
    code, lines, _ = _list(stored_api_key(f'{{"value": {empty}, "timestamp": 1.0}}'))

    assert code == 0
    assert [f"{MARKS.skip} API_KEY", "not saved yet, bake fetches it on first use"] in _cells(lines)


def test_a_python_caller_of_list_catches_a_secret_error_on_an_unreadable_store() -> None:
    keyring.set_password("bakebook", "API_KEY", "fake-garbage")

    with pytest.raises(SecretError, match="not in bake's format") as raised:
        KeyringBook().secret_list()

    assert raised.value.already_shown


def test_list_shows_the_type_of_a_store_error_without_text(monkeypatch: pytest.MonkeyPatch) -> None:
    def locked(*_: str) -> None:
        raise KeyringLocked(" ")

    monkeypatch.setattr(keyring.get_keyring(), "get_password", locked)
    _assert_unreadable(KeyringBook(), "KeyringCache: KeyringLocked")
