import json
import logging
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar, NamedTuple

import keyring
import pytest
from keyring.errors import KeyringLocked
from pydantic import PrivateAttr
from typer.testing import Result

from bake.cli.common.context import context
from bakelib import FnoxSpace
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchFn,
    NullFetchFn,
    SecretError,
)
from bakelib.refreshable_cache.utils import NoValueError
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import flat
from tests.utils.fake_fnox import AUTH_FAILED, LOST_KEY, FakeFnox

pytestmark = pytest.mark.usefixtures("scratch_machine")

SEED = "FNOX_X_TOKEN"
FAKE_TEXT = "fake-value-in-the-text"


class _Fetches(SecretUtils):
    _fetch: Callable[[], str | None] = PrivateAttr(default_factory=lambda: lambda: "fake-fetched")

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            *super().get_secret_fetch_fns(),
            CallableFetchFn[str | None]("API_KEY", fetch=lambda: self._fetch()),
            CallableFetchFn[str | None]("DB_KEY", fetch=lambda: "fake-db"),
            NullFetchFn[str | None]("TYPED"),
        )


class FnoxBook(_Fetches, FnoxSpace):
    pass


class SeededBook(FnoxSpace):
    fnox_secrets = ("REMOTE_KEY",)
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Tok"}


class Store(NamedTuple):
    book: _Fetches
    put: Callable[[str, str], None]
    make_unreadable: Callable[[], str]


@pytest.fixture(params=["keyring", "fnox"])
def store(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    tmp_path: Path,
) -> Store:
    if request.param == "fnox":

        def lose_key() -> str:
            fnox.fails["get"] = LOST_KEY[0]
            return LOST_KEY[0]

        def put_fnox(key: str, raw: str) -> None:
            fnox.entries[f"bakebook__{key}"] = raw

        return Store(FnoxBook(fnox_age_key_file=tmp_path / "age.txt"), put_fnox, lose_key)

    def locked(*_: str) -> None:
        raise KeyringLocked("keychain is locked")

    def lock() -> str:
        monkeypatch.setattr(keyring.get_keyring(), "get_password", locked)
        return "keychain is locked"

    def put_keyring(key: str, raw: str) -> None:
        keyring.set_password("bakebook", key, raw)

    return Store(_Fetches(), put_keyring, lock)


def _run(book: SecretUtils, *args: str) -> Result:
    return invoke_in_bake(book, ["secret", *args], obj=context().obj)


def _failure(result: Result) -> str:
    output = flat(result.output)
    assert result.exit_code == 1, output
    assert isinstance(result.exception, SystemExit)
    assert "fake-" not in output
    assert "Traceback" not in output
    return output


def _raise(error: BaseException) -> Callable[[], str | None]:
    def fetch() -> str | None:
        raise error

    return fetch


def test_get_warns_once_when_the_read_failed_and_the_save_worked(store: Store) -> None:
    store.put("API_KEY", "fake-garbage")

    first = _run(store.book, "get", "API_KEY")
    again = _run(store.book, "get", "API_KEY")

    assert (first.exit_code, first.stdout.strip()) == (0, "fake-fetched")
    assert flat(first.stderr).count("not in bake's format") == 1
    assert "fake-" not in first.stderr
    assert (again.exit_code, again.stdout.strip(), again.stderr) == (0, "fake-fetched", "")


def test_get_secret_warns_once_per_cause(
    store: Store, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    cause = store.make_unreadable()
    # only the read fails
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.FnoxCache.set", lambda *_: None)

    assert store.book.get_secret("API_KEY") == "fake-fetched"
    assert store.book.get_secret("DB_KEY") == "fake-db"

    captured = capsys.readouterr()
    assert captured.out == ""
    assert flat(captured.err).count(cause) == 1


def test_get_of_a_typed_key_gives_the_cause_of_an_unreadable_store(store: Store) -> None:
    cause = store.make_unreadable()

    assert cause in _failure(_run(store.book, "get", "TYPED"))
    with pytest.raises(SecretError, match=cause):
        store.book.get_secret("TYPED")


@pytest.mark.parametrize("readable", [True, False])
def test_get_names_only_the_type_of_a_foreign_error(store: Store, readable: bool) -> None:
    cause = "" if readable else store.make_unreadable()
    store.book._fetch = _raise(ValueError(FAKE_TEXT))

    output = _failure(_run(store.book, "get", "API_KEY"))

    assert "Could not get 'API_KEY': ValueError" in output
    assert cause in output


def test_get_keeps_the_reason_of_a_bakelib_error(store: Store) -> None:
    store.book._fetch = _raise(SecretError("the vault is sealed"))
    assert "the vault is sealed" in _failure(_run(store.book, "get", "API_KEY"))


def test_ctrl_c_in_a_fetch_stops_get(store: Store) -> None:
    store.book._fetch = _raise(KeyboardInterrupt())
    result = _run(store.book, "get", "API_KEY")
    assert result.exit_code == 130
    assert "Could not get" not in result.output


def test_get_secret_raises_the_fetch_functions_own_error(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store.book._fetch = _raise(ValueError(FAKE_TEXT))
    with pytest.raises(ValueError, match=FAKE_TEXT):
        store.book.get_secret("API_KEY")
    assert "Fetching value for key 'API_KEY'" in caplog.text
    assert FAKE_TEXT not in caplog.text


def test_get_of_an_empty_fetch_gives_the_cause_of_an_unreadable_store(store: Store) -> None:
    cause = store.make_unreadable()
    store.book._fetch = lambda: ""

    output = _failure(_run(store.book, "get", "API_KEY"))

    assert "'API_KEY' is empty in the remote" in output
    assert output.count(cause) == 1


def test_a_key_with_no_value_keeps_its_message_beside_an_unreadable_store(store: Store) -> None:
    cause = store.make_unreadable()
    store.book._fetch = _raise(NoValueError("API_KEY"))

    output = _failure(_run(store.book, "get", "API_KEY"))
    with pytest.raises(SecretError) as caught:
        store.book.get_secret("API_KEY")

    for told in (output, flat(caught.value.message)):
        assert "fnox has no value for 'API_KEY'. Check its entry in fnox.toml." in told
        assert told.count(cause) == 1


@pytest.mark.parametrize("empty", [None, ""])
def test_get_secret_of_an_empty_fetch_warns_once_of_an_unreadable_store(
    store: Store, capsys: pytest.CaptureFixture[str], empty: str | None
) -> None:
    cause = store.make_unreadable()
    store.book._fetch = lambda: empty

    for _ in range(2):
        if empty is None:
            assert store.book.get_secret("API_KEY") is None
        else:
            with pytest.raises(SecretError, match="is empty in the remote"):
                store.book.get_secret("API_KEY")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert flat(captured.err).count(cause) == 1


def test_get_secret_warns_of_each_damaged_entry(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    for key in ("API_KEY", "DB_KEY"):
        store.put(key, "fake-garbage")
        assert store.book.get_secret(key)

    err = flat(capsys.readouterr().err)
    for key in ("API_KEY", "DB_KEY"):
        assert err.count(f"the saved entry for '{key}' is not in bake's format") == 1


def test_get_secret_of_a_typed_key_does_not_also_warn(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    store.make_unreadable()

    with pytest.raises(SecretError):
        store.book.get_secret("TYPED")

    assert capsys.readouterr().err == ""


def test_refresh_of_a_typed_key_gives_the_cause_of_an_unreadable_store(store: Store) -> None:
    cause = store.make_unreadable()

    assert cause in _failure(_run(store.book, "refresh", "TYPED"))


def test_a_bare_refresh_warns_of_an_unreadable_typed_key(store: Store) -> None:
    store.put("TYPED", "fake-garbage")

    result = _run(store.book, "refresh")

    assert result.exit_code == 0, result.output
    assert "not in bake's format" in flat(result.stderr)
    assert "fake-" not in result.output


@pytest.mark.parametrize("args", [["refresh"], ["refresh", "REMOTE_KEY"], ["get", "REMOTE_KEY"]])
def test_a_fetch_that_needs_an_unreadable_seed_gives_the_stores_cause(
    fnox: FakeFnox, tmp_path: Path, args: list[str]
) -> None:
    fnox.entries[f"bakebook__{SEED}"] = json.dumps({"value": ["fake-x"], "timestamp": 1.0})

    output = _failure(_run(SeededBook(fnox_age_key_file=tmp_path / "age.txt"), *args))

    assert "The store also failed:" in output
    assert "not in bake's format" in output
    assert "not set" not in output


def test_a_bare_refresh_gives_the_stores_cause_under_each_key_that_failed(
    fnox: FakeFnox, tmp_path: Path
) -> None:
    class Book(SeededBook):
        fnox_secrets = ("REMOTE_KEY", "OTHER_KEY")

    fnox.entries[f"bakebook__{SEED}"] = "fake-garbage"

    output = _failure(_run(Book(fnox_age_key_file=tmp_path / "age.txt"), "refresh"))

    assert output.count("The store also failed:") == 2


def test_two_keys_that_fail_through_a_stored_seed_share_its_advice(
    fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Book(SeededBook):
        fnox_secrets = ("REMOTE_KEY", "OTHER_KEY")

    monkeypatch.delenv(SEED, raising=False)
    book = Book(fnox_age_key_file=tmp_path / "age.txt")
    book.vault().set(SEED, "fake-seed")

    output = _failure(_run(book, "refresh"))

    fetches = [env for call, env in zip(fnox.calls, fnox.envs, strict=True) if call[2] == "get"]
    assert [env[SEED] for env in fetches] == ["fake-seed", "fake-seed"]
    assert output.count(AUTH_FAILED) == 2
    advice = f"{SEED} was passed from the store. To replace it, run `bake secret set {SEED}`."
    assert output.count(advice) == 1


def _get_remote_key_from_an_unreadable_store(fnox: FakeFnox, tmp_path: Path) -> str:
    fnox.fails["get"] = LOST_KEY[0]
    book = SeededBook(fnox_age_key_file=tmp_path / "age.txt")
    return _failure(_run(book, "get", "REMOTE_KEY"))


def test_a_rejected_seed_in_the_environment_keeps_its_hint_on_an_unreadable_store(
    fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SEED, "fake-rejected")

    output = _get_remote_key_from_an_unreadable_store(fnox, tmp_path)

    assert f"{SEED} was passed from the environment" in output
    assert output.index("was passed from") < output.index(LOST_KEY[0]) < output.index("To see why")


def test_an_unreadable_seed_is_not_called_unset(fnox: FakeFnox, tmp_path: Path) -> None:
    output = _get_remote_key_from_an_unreadable_store(fnox, tmp_path)

    assert "not set" not in output
    assert output.count(LOST_KEY[0]) == 1


def test_an_unset_seed_is_named_when_only_another_entry_is_unreadable(
    fnox: FakeFnox, tmp_path: Path
) -> None:
    fnox.entries["bakebook__REMOTE_KEY"] = "fake-garbage"
    book = SeededBook(fnox_age_key_file=tmp_path / "age.txt")

    output = _failure(_run(book, "get", "REMOTE_KEY"))

    assert f"{SEED} is not set. To save it, run" in output
    assert "not in bake's format" in output


def test_a_damaged_entry_names_its_delete_command(store: Store) -> None:
    store.put("API_KEY", "fake-garbage")
    assert "`bake secret del API_KEY`" in _failure(_run(store.book, "list"))


def test_an_entry_fnox_cannot_decrypt_names_the_delete_command(
    fnox: FakeFnox, tmp_path: Path
) -> None:
    fnox.fails["get"] = "fnox::encryption::age::decrypt_failed"
    output = _failure(_run(FnoxBook(fnox_age_key_file=tmp_path / "age.txt"), "list"))
    assert output.count("`bake secret del KEY`") == 1


def test_a_bare_refresh_gives_a_shared_cause_under_each_key(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    cause = store.make_unreadable()

    def refuse(*_: object) -> None:
        raise SecretError(cause)

    monkeypatch.setattr("bakelib.refreshable_cache.cache.KeyringCache.set", refuse)

    output = _failure(_run(store.book, "refresh"))

    assert output.count(cause) == 3
    assert "TYPED not refreshed The store cannot be read." in output
    for key in ("API_KEY", "DB_KEY"):
        # a locked keyring fails before the fetch, so its row has no time
        assert re.search(rf"{key} failed (\d+\.\ds )?Could not save '{key}'\.", output)


@pytest.mark.parametrize("args", [["refresh"], ["refresh", "API_KEY"], ["get", "API_KEY"]])
def test_every_line_of_a_fetch_functions_own_reason_is_kept(
    fnox: FakeFnox, tmp_path: Path, args: list[str]
) -> None:
    class Book(FnoxBook):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Tok"}

    fnox.entries[f"bakebook__{SEED}"] = "fake-garbage"
    book = Book(fnox_age_key_file=tmp_path / "age.txt")
    book._fetch = _raise(SecretError("the vault is sealed\nunseal it first"))

    output = _failure(_run(book, *args))

    assert "the vault is sealed unseal it first" in output
    assert "not in bake's format" in output


def test_a_failed_save_names_the_stores_cause_once(fnox: FakeFnox, tmp_path: Path) -> None:
    class Book(FnoxBook):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Tok"}

    fnox.fails["get"] = LOST_KEY[0]
    book = Book(fnox_age_key_file=tmp_path / "age.txt")

    assert _failure(_run(book, "refresh", "API_KEY")).count(LOST_KEY[0]) == 1
