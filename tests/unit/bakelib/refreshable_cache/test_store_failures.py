import asyncio
import json
import logging
import re

import keyring
import pytest
from keyring.backends.fail import Keyring as NoKeyring
from keyring.errors import NoKeyringError, PasswordDeleteError
from typer.testing import CliRunner

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    ChainedCache,
    FetchFn,
    KeyringCache,
    MemoryCache,
    RefreshableCache,
    RefreshNeededError,
    SecretError,
)
from bakelib.refreshable_cache.cache import CacheEntry

runner = CliRunner()

FAKE_VALUE = "fake-value-7f3a"


class _DiskCache(RefreshableCache[str]):
    entries: dict[str, str]
    failure: Exception | None
    save_failure: Exception | None

    def __init_subclass__(cls) -> None:
        cls.entries = {}
        cls.failure = None
        cls.save_failure = None

    def _fail(self) -> None:
        if self.failure is not None:
            raise self.failure

    def _get_entry(self) -> CacheEntry[str] | None:
        value = self.entries.get(self._key)
        return None if value is None else CacheEntry(value=value, timestamp=0)

    def set(self, value: str) -> None:
        self._fail()
        if self.save_failure is not None:
            raise self.save_failure
        self.entries[self._key] = value

    def delete(self) -> None:
        self._fail()
        self.entries.pop(self._key, None)


@pytest.fixture
def disks() -> tuple[type[_DiskCache], type[_DiskCache]]:
    class DiskA(_DiskCache):
        pass

    class DiskB(_DiskCache):
        pass

    return DiskA, DiskB


def _chain(*backends: type[RefreshableCache[str]], key: str = "K") -> ChainedCache[str]:
    return ChainedCache(list(backends), key, lambda: FAKE_VALUE, cached_type=str)


def test_set_tries_every_backend_and_names_the_one_that_failed(
    disks: tuple[type[_DiskCache], type[_DiskCache]],
) -> None:
    first, second = disks
    first.failure = OSError("disk is read-only")

    with pytest.raises(SecretError) as caught:
        _chain(first, second).set("new")

    assert second.entries == {"K": "new"}
    assert caught.value.format_message() == "Could not save 'K'. DiskA: disk is read-only"


def test_a_save_only_memory_took_is_a_failure(
    disks: tuple[type[_DiskCache], type[_DiskCache]],
) -> None:
    disk, _ = disks
    disk.failure = OSError("disk is read-only")
    with pytest.raises(SecretError, match="DiskA: disk is read-only"):
        _chain(MemoryCache, disk).set("new")


@pytest.mark.parametrize("stored", [None, "old"])
def test_a_failed_set_leaves_no_unsaved_value_in_memory(
    disks: tuple[type[_DiskCache], type[_DiskCache]], stored: str | None
) -> None:
    disk, _ = disks
    chain = _chain(MemoryCache, disk)
    if stored is not None:
        chain.set(stored)
    disk.save_failure = OSError("disk is full")

    with pytest.raises(SecretError, match="disk is full"):
        chain.set("unsaved")

    assert chain.get() == (stored or FAKE_VALUE)


def test_a_fetched_value_that_was_not_saved_is_fetched_once_in_a_process(
    disks: tuple[type[_DiskCache], type[_DiskCache]],
) -> None:
    disk, _ = disks
    disk.save_failure = OSError("disk is full")
    fetched: list[str] = []

    def fetch() -> str:
        fetched.append(FAKE_VALUE)
        return FAKE_VALUE

    chain = ChainedCache([MemoryCache, disk], "K", fetch)
    assert [chain.get(), chain.get()] == [FAKE_VALUE, FAKE_VALUE]
    assert len(fetched) == 1


def test_delete_tries_every_backend_and_names_each_that_failed(
    disks: tuple[type[_DiskCache], type[_DiskCache]],
) -> None:
    first, second = disks
    _chain(MemoryCache, first, second).set("old")
    first.failure = OSError("disk is read-only")

    with pytest.raises(SecretError) as caught:
        _chain(MemoryCache, first, second).delete()

    assert caught.value.format_message() == "Could not delete 'K'. DiskA: disk is read-only"
    assert second.entries == {}
    assert MemoryCache("K", lambda: "", cached_type=str).has_value() is False


def test_get_returns_the_fetched_value_and_warns_once_per_cause(
    disks: tuple[type[_DiskCache], type[_DiskCache]], capsys: pytest.CaptureFixture[str]
) -> None:
    first, second = disks
    first.failure = OSError("disk [bold]is[/x] read-only")

    assert _chain(first, second).get() == FAKE_VALUE
    assert _chain(first, second, key="OTHER").get() == FAKE_VALUE
    second.failure = RuntimeError(FAKE_VALUE)
    assert _chain(first, second, key="THIRD").get() == FAKE_VALUE

    out, err = capsys.readouterr()
    text = " ".join(strip_ansi(err).split())
    assert out == ""
    assert text.count("DiskA: disk [bold]is[/x] read-only") == 1
    assert text.count("DiskB: RuntimeError") == 1
    assert FAKE_VALUE not in text


def test_a_lone_backend_that_cannot_save_still_returns_the_fetched_value(
    disks: tuple[type[_DiskCache], type[_DiskCache]], capsys: pytest.CaptureFixture[str]
) -> None:
    disk, _ = disks
    disk.failure = OSError("disk is read-only")
    assert disk("K", lambda: FAKE_VALUE, cached_type=str).get() == FAKE_VALUE
    assert "DiskA: disk is read-only" in strip_ansi(capsys.readouterr().err)


def test_a_refresh_that_cannot_fetch_or_save_keeps_the_stored_value(
    disks: tuple[type[_DiskCache], type[_DiskCache]],
) -> None:
    disk, _ = disks
    disk.entries["K"] = "old"
    disk.save_failure = OSError("disk is full")

    with pytest.raises(SecretError, match="disk is full"):
        _chain(MemoryCache, disk).refresh()
    assert disk.entries == {"K": "old"}

    def broken_fetch() -> str:
        raise RuntimeError("offline")

    disk.save_failure = None
    with pytest.raises(RuntimeError, match="offline"):
        ChainedCache([disk], "K", broken_fetch).refresh()
    assert disk.entries == {"K": "old"}


@pytest.mark.parametrize("is_async", [False, True])
def test_catch_refresh_retries_when_the_delete_fails(is_async: bool) -> None:
    keyring.set_keyring(NoKeyring())
    cache = _chain(MemoryCache, KeyringCache)
    attempts: list[str] = []

    def use() -> str:
        attempts.append(cache.get())
        if len(attempts) == 1:
            raise RefreshNeededError
        return "done"

    async def ause() -> str:
        return use()

    if is_async:
        assert asyncio.run(cache.acatch_refresh(ause)()) == "done"
    else:
        assert cache.catch_refresh(use)() == "done"
    assert attempts == [FAKE_VALUE, FAKE_VALUE]


def _deny_deletes(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(_service: str, _username: str) -> None:
        raise PasswordDeleteError("denied by the user")

    monkeypatch.setattr(keyring.get_keyring(), "delete_password", denied)


def test_keyring_reports_a_refused_delete_but_not_a_missing_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _deny_deletes(monkeypatch)
    cache = KeyringCache("K", lambda: "", cached_type=str)
    cache.delete()

    cache.set("old")
    with pytest.raises(PasswordDeleteError, match="denied by the user"):
        cache.delete()


def test_keyring_reports_a_refused_delete_when_it_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _deny_deletes(monkeypatch)

    def no_read(_service: str, _username: str) -> None:
        raise NoKeyringError("locked")

    monkeypatch.setattr(keyring.get_keyring(), "get_password", no_read)
    with pytest.raises(PasswordDeleteError, match="denied by the user"):
        KeyringCache("K", lambda: "", cached_type=str).delete()


class _Fetch(FetchFn[str]):
    def __call__(self) -> str:
        return FAKE_VALUE


class _Book(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str], ...]:
        return (_Fetch("K"),)


@pytest.mark.parametrize(
    "args", [["set", "K"], ["del", "K"], ["del", "--all"], ["refresh", "K"], ["refresh"]]
)
def test_set_del_and_refresh_without_a_keyring_show_one_error(args: list[str]) -> None:
    keyring.set_keyring(NoKeyring())
    result = runner.invoke(_Book()._app, ["secret", *args], input=FAKE_VALUE, obj=context().obj)
    output = " ".join(strip_ansi(result.output).replace("│", " ").split())
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "KeyringCache: No recommended backend was available." in output
    assert f"{MARKS.ok} K" not in output
    assert "saved in" not in output
    assert "deleted from" not in output
    assert not re.search(r"\d deleted", output)
    assert result.stdout == ""
    assert FAKE_VALUE not in output


def test_del_the_keyring_refuses_exits_1(monkeypatch: pytest.MonkeyPatch) -> None:
    book = _Book()
    assert (
        runner.invoke(
            book._app, ["secret", "set", "K"], input=FAKE_VALUE, obj=context().obj
        ).exit_code
        == 0
    )
    _deny_deletes(monkeypatch)
    result = runner.invoke(book._app, ["secret", "del", "K"], obj=context().obj)
    assert result.exit_code == 1
    assert "denied by the user" in strip_ansi(result.output)
    assert result.stdout == ""


def test_get_without_a_keyring_prints_only_the_value_on_stdout() -> None:
    keyring.set_keyring(NoKeyring())
    result = runner.invoke(_Book()._app, ["secret", "get", "K"], obj=context().obj)
    assert result.exit_code == 0
    assert result.stdout == f"{FAKE_VALUE}\n"
    assert strip_ansi(result.stderr).count("KeyringCache") == 1
    assert FAKE_VALUE not in result.stderr


def test_a_value_of_the_wrong_type_is_not_saved_or_shown(
    caplog: pytest.LogCaptureFixture, recwarn: pytest.WarningsRecorder
) -> None:
    caplog.set_level(logging.DEBUG)
    cache = ChainedCache([MemoryCache, KeyringCache], "K", lambda: FAKE_VALUE, cached_type=int)
    with pytest.raises(SecretError) as caught:
        cache.set(FAKE_VALUE)
    assert "KeyringCache" in caught.value.format_message()
    assert keyring.get_password("bakelib.refreshable_cache", "K") is None
    assert FAKE_VALUE not in caught.value.format_message()
    assert "ChainedCache: save failed" in caplog.text
    assert FAKE_VALUE not in caplog.text
    assert [str(w.message) for w in recwarn if FAKE_VALUE in str(w.message)] == []


@pytest.mark.parametrize(
    "stored", [FAKE_VALUE, json.dumps({"value": FAKE_VALUE, "timestamp": FAKE_VALUE})]
)
def test_an_entry_not_in_the_cache_format_is_not_shown(
    stored: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    keyring.set_password("bakelib.refreshable_cache", "K", stored)
    with pytest.raises(SecretError) as caught:
        KeyringCache("K", lambda: "", cached_type=str).get()
    assert FAKE_VALUE not in caught.value.format_message()

    assert ChainedCache([KeyringCache], "K", lambda: "fetched", cached_type=str).get() == "fetched"
    assert "backend 0 failed" in caplog.text
    assert FAKE_VALUE not in caplog.text


def test_debug_log_shows_the_text_of_known_errors_only(
    disks: tuple[type[_DiskCache], type[_DiskCache]], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    first, second = disks
    first.failure = RuntimeError(FAKE_VALUE)
    second.failure = OSError("disk is read-only")
    cache = _chain(first, second)
    for act in (lambda: cache.set(FAKE_VALUE), cache.delete):
        with pytest.raises(SecretError) as caught:
            act()
        assert "DiskA: RuntimeError; DiskB: disk is read-only" in caught.value.format_message()
        assert caught.value.__context__ is None
    assert cache.get() == FAKE_VALUE
    assert "disk is read-only" in caplog.text
    assert "RuntimeError" in caplog.text
    assert FAKE_VALUE not in caplog.text
