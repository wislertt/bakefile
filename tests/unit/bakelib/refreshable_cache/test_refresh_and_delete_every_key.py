import re
from collections.abc import Callable

import keyring
import pytest
from keyring.backends.fail import Keyring as NoKeyring
from keyring.errors import PasswordDeleteError, PasswordSetError
from pydantic import PrivateAttr
from typer.testing import CliRunner

from bake._typer_compat import Abort, Exit
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchDeclinedError,
    FetchFn,
    KeyringCache,
    MemoryCache,
    NullFetchFn,
    RefreshableCache,
    RefreshableCacheRegistry,
    SecretError,
    UserInputFetchFn,
)

runner = CliRunner()


@pytest.fixture(autouse=True)
def not_in_github_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)


class _TypedBook(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (NullFetchFn("A"), NullFetchFn("B"), NullFetchFn("C"))


def _run(book: SecretUtils, *args: str) -> tuple[int, str]:
    result = runner.invoke(book._app, ["secret", *args], obj=context().obj)
    assert result.exception is None or isinstance(result.exception, SystemExit)
    output = " ".join(strip_ansi(result.output).replace("│", " ").split())
    return result.exit_code, re.sub(r"\d+\.\ds", "TIME", output)


def _run_with_debug_log(book: SecretUtils, *args: str) -> tuple[int, str]:
    book.bake_log = "debug"
    book.bake_log_verbosity = 3
    return _run(book, *args)


def test_del_tries_every_key_and_names_each_that_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    book = _TypedBook()
    for key in ("A", "B", "C"):
        book.vault().set(key, "old")
    delete = keyring.get_keyring().delete_password

    def denied(service: str, username: str) -> None:
        if username != "B":
            raise PasswordDeleteError(f"denied for {username}")
        delete(service, username)

    monkeypatch.setattr(keyring.get_keyring(), "delete_password", denied)
    code, output = _run(book, "del", "--all")

    assert code == 1
    assert "denied for A" in output
    assert "denied for C" in output
    for key in ("A", "C"):
        assert f"{MARKS.fail} {key} not deleted" in output
    assert f"{MARKS.ok} B deleted from the system keyring on this machine" in output
    assert f"{MARKS.fail} del 2 not deleted, 1 deleted (namespace: bakebook)" in output
    assert keyring.get_password("bakebook", "B") is None


class _SourceBook(SecretUtils):
    _source: dict[str, Callable[[], str | None]] = PrivateAttr(default_factory=dict)

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return tuple(
            CallableFetchFn[str | None](key, fetch=fetch) for key, fetch in self._source.items()
        )


def _book(**source: Callable[[], str | None]) -> _SourceBook:
    book = _SourceBook()
    book._source = source
    return book


@pytest.mark.parametrize("fetched", [None, ""])
def test_a_fetch_without_a_value_stores_nothing_and_runs_again(fetched: str | None) -> None:
    fetches: list[int] = []

    def fetch() -> str | None:
        fetches.append(1)
        return fetched

    book = _book(K=fetch)
    if fetched is None:
        assert book.get_secret("K") is None
        said = "Secret 'K' not found: its fetch returned no value."
    else:
        with pytest.raises(SecretError, match="Secret 'K' is empty in the remote"):
            book.get_secret("K")
        said = "Secret 'K' is empty in the remote"
    code, output = _run(book, "get", "K")
    assert code == 1
    assert said in output
    assert len(fetches) == 2
    assert not book.vault().has_value("K")
    assert keyring.get_password("bakebook", "K") is None


@pytest.mark.parametrize("stored", ["null", '""'])
def test_a_stored_entry_without_a_value_reads_as_no_entry(stored: str) -> None:
    keyring.set_password("bakebook", "K", f'{{"value": {stored}, "timestamp": 1}}')
    book = _book(K=lambda: "fetched")
    assert not book.vault().has_value("K")
    lone = RefreshableCacheRegistry[str | None](
        namespace="bakebook", backends=[KeyringCache], cached_type=str | None
    )
    assert not lone.insert_cache("K").has_value()
    assert book.get_secret("K") == "fetched"


@pytest.mark.parametrize("value", [None, ""])
@pytest.mark.parametrize("backends", [[MemoryCache], [KeyringCache], [MemoryCache, KeyringCache]])
def test_no_backend_stores_an_empty_value(
    value: str | None, backends: list[type[RefreshableCache[str | None]]]
) -> None:
    vault = RefreshableCacheRegistry[str | None](backends=backends, cached_type=str | None)
    vault.insert_cache("K")
    vault.set("K", "old")
    with pytest.raises(SecretError) as caught:
        vault.set("K", value)
    assert caught.value.format_message() == "Could not save 'K': the value is empty."
    assert vault.get("K") == "old"


def test_get_of_a_typed_key_without_a_keyring_says_so() -> None:
    keyring.set_keyring(NoKeyring())
    code, output = _run(_TypedBook(), "get", "A")
    assert code == 1
    assert "No recommended backend was available" in output
    assert "not found" not in output
    assert "not saved" not in output


def _declines() -> str:
    raise FetchDeclinedError("K")


KEPT = "kept, nothing fetched"


@pytest.mark.parametrize("fetch", [lambda: None, lambda: "", _declines])
@pytest.mark.parametrize("stored", ["old", None])
def test_a_refresh_with_nothing_to_fetch_keeps_the_value_and_says_so(
    fetch: Callable[[], str | None], stored: str | None
) -> None:
    book = _book(A=lambda: "new-a", K=fetch, Z=lambda: "new-z")
    if stored is not None:
        book.vault().set("K", stored)

    code, output = _run(book, "refresh", "K")
    assert code == 1
    kept = ", so any saved copy is kept" if stored else ""
    assert f"{MARKS.fail} K not refreshed nothing was fetched{kept}. " in f"{output} "

    code, output = _run(book, "refresh")
    assert code == 0
    row = f"{MARKS.warn} K {KEPT}" if stored else f"{MARKS.skip} K not refreshed, nothing saved"
    assert row in output
    counted = "1 kept" if stored else "1 not refreshed"
    assert f"{MARKS.ok} refresh 2 refreshed, {counted}" in output
    assert book.vault().get("Z") == "new-z"
    assert book.vault().has_value("K") is (stored is not None)
    if stored is not None:
        assert book.vault().get("K") == stored


@pytest.mark.parametrize("fetch_fn", [NullFetchFn("K"), UserInputFetchFn("K")])
def test_a_refresh_of_only_typed_keys_claims_no_success(
    fetch_fn: FetchFn[str | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (fetch_fn,)

    monkeypatch.delenv("K", raising=False)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
    book = Book()
    book.vault().set("K", "old")
    code, output = _run(book, "refresh")
    assert code == 0
    assert f"{MARKS.warn} K {KEPT}" in output
    assert f"{MARKS.skip} refresh 1 kept" in output
    assert "refreshed" not in output
    assert MARKS.ok not in output
    assert _run(book, "refresh", "K")[0] == 1
    assert book.get_secret("K") == "old"


FAKE_VALUE = "fake-value-7f3a"


def _raises(error: BaseException) -> Callable[[], str]:
    def fetch() -> str:
        raise error

    return fetch


def test_refresh_names_each_failure_by_type_and_goes_on() -> None:
    book = _book(
        A=_raises(RuntimeError(FAKE_VALUE)),
        B=_raises(SecretError("source [/x] is offline")),
        C=_raises(ConnectionError(FAKE_VALUE)),
        D=lambda: None,
        Z=lambda: "new",
    )
    for key in ("A", "B", "C", "D", "Z"):
        book.vault().set(key, "old")

    code, output = _run_with_debug_log(book, "refresh")
    assert code == 1
    assert f"{MARKS.fail} refresh 1 refreshed, 1 kept, 3 failed" in output
    assert "A failed TIME RuntimeError" in output
    assert "B failed TIME source [/x] is offline" in output
    assert "C failed TIME ConnectionError" in output
    assert f"{MARKS.warn} D {KEPT}" in output
    assert f"{MARKS.ok} refresh" not in output
    assert [book.get_secret(key) for key in "ABCDZ"] == ["old", "old", "old", "old", "new"]
    assert "ChainedCache: setting entry for namespace='bakebook', key='Z'" in output
    assert FAKE_VALUE not in output


@pytest.mark.parametrize("error", [RuntimeError(FAKE_VALUE), ConnectionError(FAKE_VALUE)])
def test_refresh_of_one_key_shows_only_the_type_of_a_foreign_error(error: Exception) -> None:
    keyring.set_password("bakebook", "K", '{"value": "old", "timestamp": 1}')
    book = _book(K=_raises(error))
    code, output = _run_with_debug_log(book, "refresh", "K")
    assert code == 1
    assert f"{MARKS.fail} K failed TIME {type(error).__name__}" in output
    assert "ChainedCache: initializing with 2 backends for key='K'" in output
    assert book.get_secret("K") == "old"
    assert FAKE_VALUE not in output


def test_refresh_reports_a_failed_save_and_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    book = _book(A=lambda: FAKE_VALUE, Z=lambda: "new")
    book.vault().set("A", "old")
    stored = keyring.get_password("bakebook", "A")
    save = keyring.get_keyring().set_password

    def locked(service: str, username: str, password: str) -> None:
        if username == "A":
            raise PasswordSetError("locked")
        save(service, username, password)

    monkeypatch.setattr(keyring.get_keyring(), "set_password", locked)
    code, output = _run(book, "refresh")
    assert code == 1
    assert "A failed TIME Could not save 'A'. KeyringCache: locked" in output
    assert keyring.get_password("bakebook", "A") == stored
    assert book.vault().get("Z") == "new"
    assert FAKE_VALUE not in output


@pytest.mark.parametrize("args", [["refresh"], ["refresh", "K"]])
@pytest.mark.parametrize(("stop", "code"), [(KeyboardInterrupt(), 130), (Abort(), 1)])
def test_ctrl_c_stops_a_refresh(stop: BaseException, code: int, args: list[str]) -> None:
    fetched: list[str] = []

    def later() -> str:
        fetched.append("Z")
        return "new"

    result = runner.invoke(
        _book(K=_raises(stop), Z=later)._app, ["secret", *args], obj=context().obj
    )
    assert result.exit_code == code
    assert fetched == []
    output = strip_ansi(result.output)
    if args == ["refresh", "K"] and isinstance(stop, Abort):
        assert "interrupted" not in output
    else:
        assert f"{MARKS.fail} K  interrupted" in output
    if args == ["refresh"]:
        assert f"{MARKS.fail} refresh  2 interrupted, nothing saved" in output
    else:
        assert "refresh" not in output


@pytest.mark.parametrize(
    "stop",
    [SystemExit(), SystemExit(0), SystemExit(3), SystemExit(FAKE_VALUE), Exit(0), Exit(3)],
    ids=repr,
)
def test_a_fetch_that_exits_is_a_failure_of_its_key(stop: BaseException) -> None:
    book = _book(K=_raises(stop), Z=lambda: "new")
    failure = f"Could not fetch 'K': its fetch function raised {type(stop).__name__}"
    book.vault().set("K", "old")

    code, output = _run(book, "refresh")
    assert code == 1
    assert f"K failed TIME {failure}" in output
    assert book.get_secret("Z") == "new"
    assert FAKE_VALUE not in output

    code, output = _run(book, "refresh", "K")
    assert code == 1
    assert failure in output
    assert FAKE_VALUE not in output
    assert book.get_secret("K") == "old"

    book.vault().delete("K")
    code, output = _run(book, "get", "K")
    assert code == 1
    assert failure in output
    assert FAKE_VALUE not in output

    with pytest.raises(SecretError, match="Could not fetch 'K'"):
        book.get_secret("K")


@pytest.mark.parametrize("args", [["refresh"], ["refresh", "A"]])
@pytest.mark.parametrize("in_memory", [True, False])
@pytest.mark.parametrize("stored", ["old", None])
def test_a_refresh_that_could_not_save_does_not_hand_out_the_new_value(
    monkeypatch: pytest.MonkeyPatch, stored: str | None, in_memory: bool, args: list[str]
) -> None:
    fetched = iter(["not-saved", "fetched-again"])
    book = _book(A=lambda: next(fetched))
    if stored is not None:
        book.vault().set("A", stored)
    if not in_memory:
        monkeypatch.setattr(MemoryCache, "_storage", {})

    def locked(*_: str) -> None:
        raise PasswordSetError("locked")

    monkeypatch.setattr(keyring.get_keyring(), "set_password", locked)
    code, output = _run(book, *args)

    assert code == 1
    assert "Could not save 'A'. KeyringCache: locked" in output
    assert book.get_secret("A") == (stored or "fetched-again")


def test_a_refresh_that_could_not_save_keeps_a_value_only_memory_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locked(*_: str) -> None:
        raise PasswordSetError("locked")

    monkeypatch.setattr(keyring.get_keyring(), "set_password", locked)
    fetched = iter(["first", "not-saved"])
    book = _book(A=lambda: next(fetched))

    assert book.get_secret("A") == "first"
    assert _run(book, "refresh")[0] == 1
    assert book.get_secret("A") == "first"
