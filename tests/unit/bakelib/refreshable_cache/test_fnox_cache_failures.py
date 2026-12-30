import errno
import os
import stat
import subprocess
import sys
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import pytest

from bake import PLAIN_OUTPUT_ENV
from bakelib.refreshable_cache import FnoxCache, SecretError
from bakelib.refreshable_cache.fnox import (
    FNOX_DOES_NOT_RUN,
    ON_WINDOWS,
    _age_pubkey,
    fetch_from_fnox,
)
from tests.utils.fake_fnox import (
    ERROR_FORMS,
    FAKE_RECIPIENT,
    LOST_KEY,
    NO_ENTRY,
    FakeFnox,
    empty_store,
    write_empty_store,
)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "fnox.local.toml"
    key_file = tmp_path / "age.txt"
    write_empty_store(path, key_file)
    monkeypatch.setattr(FnoxCache, "age_key_file", key_file)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox._age_pubkey", lambda _: FAKE_RECIPIENT)
    monkeypatch.setattr(FnoxCache, "cache_file", path)
    return path


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch, store: Path) -> FakeFnox:
    _ = store
    fake = FakeFnox()
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


def _cache() -> FnoxCache[str]:
    return FnoxCache(key="MY_KEY", namespace="ns", fetch_fn=lambda: "unused", cached_type=str)


@pytest.mark.parametrize("code", LOST_KEY)
def test_a_save_that_does_not_read_back_raises(fnox: FakeFnox, store: Path, code: str) -> None:
    fnox.fails["get"] = code
    with pytest.raises(SecretError) as caught:
        _cache().set("fake-value")
    assert str(store) in caught.value.message
    assert code in caught.value.message
    assert "fake-" not in caught.value.message


@pytest.mark.parametrize("before", [{}, {"ns__MY_KEY": '{"value":"fake-old","timestamp":1.0}'}])
def test_a_save_fnox_dropped_raises(fnox: FakeFnox, store: Path, before: dict[str, str]) -> None:
    fnox.entries, fnox.drops_writes = dict(before), True
    with pytest.raises(SecretError) as caught:
        _cache().set("fake-value")
    assert str(store) in caught.value.message
    assert "fake-" not in caught.value.message


@pytest.mark.parametrize("code", ["fnox::config::write_failed", "fnox::config::invalid_toml"])
@pytest.mark.parametrize("verb", ["set", "remove"])
def test_a_refused_write_raises_with_its_cause_and_file(
    fnox: FakeFnox, store: Path, verb: str, code: str
) -> None:
    fnox.fails[verb] = code
    with pytest.raises(SecretError) as caught:
        _cache().set("fake-value") if verb == "set" else _cache().delete()
    assert code in caught.value.message
    assert str(store) in caught.value.message
    assert "fake-" not in caught.value.message


@pytest.mark.parametrize("form", ERROR_FORMS.values(), ids=ERROR_FORMS)
@pytest.mark.parametrize("code", NO_ENTRY)
def test_a_missing_entry_reads_as_none_and_deletes_without_error(
    fnox: FakeFnox, code: str, form: str
) -> None:
    fnox.fails, fnox.error_form = {"get": code, "remove": code}, form
    assert _cache().has_value() is False
    _cache().delete()


def test_a_missing_file_holds_no_entry(fnox: FakeFnox, store: Path) -> None:
    store.unlink()
    assert _cache().has_value() is False
    _cache().delete()
    assert fnox.calls == []


@pytest.mark.parametrize("form", ERROR_FORMS.values(), ids=ERROR_FORMS)
@pytest.mark.parametrize(
    "code", ["fnox::config::invalid_toml", "fnox::config::read_failed", *LOST_KEY]
)
def test_an_unreadable_store_raises_with_its_cause_and_file(
    fnox: FakeFnox, store: Path, code: str, form: str
) -> None:
    fnox.fails["get"], fnox.error_form = code, form
    with pytest.raises(SecretError) as caught:
        _cache().get()
    assert f"cannot read {store}: " in caught.value.message
    assert code in caught.value.message
    assert "fake-" not in caught.value.message


@pytest.mark.parametrize("code", LOST_KEY)
def test_a_lost_age_key_names_both_ways_forward(fnox: FakeFnox, code: str) -> None:
    fnox.fails["get"] = code
    with pytest.raises(SecretError, match=r"restore the old age key, or delete .*setup-fnox"):
        _cache().get()


def test_an_entry_in_another_format_raises_with_the_file(fnox: FakeFnox, store: Path) -> None:
    fnox.entries["ns__MY_KEY"] = "fake-plain-text"
    with pytest.raises(SecretError, match="not in bake's format") as caught:
        _cache().get()
    assert str(store) in caught.value.message
    assert "fake-" not in caught.value.message


def test_a_missing_fnox_raises_with_the_file(monkeypatch: pytest.MonkeyPatch, store: Path) -> None:
    def missing(*_args: Any, **_kwargs: Any) -> None:
        raise FileNotFoundError

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", missing)
    for act in (_cache().get, _cache().delete, lambda: _cache().set("fake-value")):
        with pytest.raises(SecretError, match="fnox") as caught:
            act()
        assert str(store) in caught.value.message


def test_reads_never_fall_back_to_the_default_profile(fnox: FakeFnox) -> None:
    _cache().has_value()
    assert fnox.calls[0][-1] == "--no-defaults"


@pytest.mark.parametrize("verb", ["get", "set", "remove"])
def test_a_store_failure_without_a_code_shows_none_of_fnoxs_text(fnox: FakeFnox, verb: str) -> None:
    fnox.fails[verb], fnox.error_form = "x", "DEBUG fake-logged\nError: fake-cause {code}\nfake-x"
    act = {"get": _cache().get, "set": lambda: _cache().set("v"), "remove": _cache().delete}[verb]
    with pytest.raises(SecretError) as caught:
        act()
    assert caught.value.message.endswith(": fnox gave no error code")


@pytest.mark.parametrize("printed", ["", "\n"], ids=["nothing", "blank-line"])
@pytest.mark.parametrize("runs", [True, False], ids=["fnox-runs", "fnox-does-not-run"])
def test_a_failure_with_no_output_says_whether_fnox_runs(
    fnox: FakeFnox, store: Path, runs: bool, printed: str
) -> None:
    fnox.fails["get"], fnox.error_form = "x", printed
    if not runs:
        fnox.fails["--version"] = "x"
    with pytest.raises(SecretError) as caught:
        _cache().get()
    cause = "fnox exited without printing an error" if runs else FNOX_DOES_NOT_RUN
    assert caught.value.message == f"cannot read {store}: {cause}"


@pytest.mark.parametrize("code", [*LOST_KEY, "fnox::config::read_failed"])
def test_a_save_that_cannot_be_read_back_leaves_the_store_as_it_was(
    fnox: FakeFnox, store: Path, code: str
) -> None:
    fnox.fails["get"] = code
    with pytest.raises(SecretError, match=code):
        _cache().set("fake-value")
    assert store.read_text(encoding="utf-8") == empty_store(store.with_name("age.txt"))
    assert _files_beside(store) == ["fnox.local.toml"]


@pytest.fixture
def no_store_yet(store: Path) -> None:
    store.unlink()


@pytest.mark.usefixtures("no_store_yet")
def test_a_first_save_that_cannot_be_read_back_makes_no_store(fnox: FakeFnox, store: Path) -> None:
    fnox.fails["get"] = LOST_KEY[0]
    with pytest.raises(SecretError, match=LOST_KEY[0]):
        _cache().set("fake-value")
    assert _files_beside(store) == []


@pytest.mark.usefixtures("fnox")
@pytest.mark.parametrize(
    ("code", "says"),
    [
        (errno.EXDEV, "links to another filesystem.*Set `BAKE_FNOX_CACHE_FILE` to "),
        (errno.EBUSY, "busy"),
    ],
)
def test_a_store_that_cannot_be_swapped_is_refused(
    store: Path, monkeypatch: pytest.MonkeyPatch, code: int, says: str
) -> None:
    def refuse(*_: object) -> None:
        raise OSError(code, "busy")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(SecretError, match=says):
        _cache().set("fake-value")
    assert store.read_text(encoding="utf-8") == empty_store(store.with_name("age.txt"))
    assert _files_beside(store) == ["fnox.local.toml"]


def _files_beside(store: Path) -> list[str]:
    return sorted(file.name for file in store.parent.glob("*.toml"))


def test_ctrl_c_during_a_save_leaves_the_store_and_no_copy(
    monkeypatch: pytest.MonkeyPatch, store: Path
) -> None:
    beside: list[list[str]] = []

    def interrupted(*_args: Any, **_kwargs: Any) -> None:
        beside.append(_files_beside(store))
        raise KeyboardInterrupt

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        _cache().set("fake-value")
    assert beside == [["fnox.local.toml", "new-fnox.local.toml.local.toml"]]
    assert _files_beside(store) == ["fnox.local.toml"]
    assert store.read_text(encoding="utf-8") == empty_store(store.with_name("age.txt"))


@pytest.fixture(params=["this-platform", "windows"])
def file_rules(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.param == "this-platform":
        return
    unlink = os.unlink

    def unlink_as_windows_does(path: Path) -> None:
        if not os.lstat(path).st_mode & stat.S_IWRITE:
            raise PermissionError(errno.EACCES, "Access is denied", str(path))
        unlink(path)

    monkeypatch.setattr("os.unlink", unlink_as_windows_does)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.ON_WINDOWS", True)


@pytest.mark.usefixtures("file_rules")
def test_a_save_replaces_the_copy_a_killed_bake_left(fnox: FakeFnox, store: Path) -> None:
    left = store.with_name("new-fnox.local.toml.local.toml")
    left.write_text("# left behind\n", encoding="utf-8")
    left.chmod(0o400)
    _cache().set("fake-value")
    assert _files_beside(store) == ["fnox.local.toml"]
    assert "left behind" not in store.read_text(encoding="utf-8")
    assert "fake-value" in fnox.saved(store)["ns__MY_KEY"]


@pytest.mark.usefixtures("file_rules", "no_store_yet", "fnox")
def test_a_first_save_replaces_the_copy_a_killed_bake_left(store: Path) -> None:
    left = store.with_name("new-fnox.local.toml.local.toml")
    left.touch(0o400)
    _cache().set("fake-value")
    assert _files_beside(store) == ["fnox.local.toml"]


@pytest.mark.usefixtures("file_rules")
@pytest.mark.parametrize("verb", ["set", "remove"])
def test_a_read_only_store_gives_fnoxs_cause_and_leaves_no_copy(
    fnox: FakeFnox, store: Path, verb: str
) -> None:
    store.chmod(0o400)
    fnox.fails[verb] = "fnox::config::write_failed"
    with pytest.raises(SecretError, match="fnox::config::write_failed"):
        _cache().set("fake-value") if verb == "set" else _cache().delete()
    assert _files_beside(store) == ["fnox.local.toml"]
    assert not store.stat().st_mode & stat.S_IWRITE


@pytest.mark.usefixtures("fnox", "file_rules")
def test_a_hard_link_in_the_copys_place_leaves_the_other_file_as_it_was(
    store: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.write_text("mine\n", encoding="utf-8")
    other.chmod(0o400)
    store.with_name("new-fnox.local.toml.local.toml").hardlink_to(other)
    with suppress(SecretError):
        _cache().set("fake-value")
    assert other.read_text(encoding="utf-8") == "mine\n"
    assert not other.stat().st_mode & stat.S_IWRITE


@pytest.mark.parametrize("act", [lambda: _cache().set("fake-value"), lambda: _cache().delete()])
def test_a_lock_that_cannot_be_made_refuses_the_write(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, act: Callable[[], None]
) -> None:
    monkeypatch.setattr("bake.steps.machine_lock.machine_locks_dir", lambda: store / "locks")
    with pytest.raises(SecretError, match="cannot write") as caught:
        act()
    assert str(store) in caught.value.message
    assert fnox.calls == []


def test_the_lock_files_never_hold_the_value(
    fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    locks = tmp_path / "locks"
    monkeypatch.setattr("bake.steps.machine_lock.machine_locks_dir", lambda: locks)
    monkeypatch.setattr("sys.argv", ["bake", "secret", "set", "MY_KEY", "fake-value"])
    seen: list[str] = []

    def during(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        for file in locks.iterdir():
            try:
                seen.append(file.read_text(encoding="utf-8"))
            except PermissionError:
                # Windows lets no one read a file while it is locked
                assert ON_WINDOWS
        return fnox(argv, **kwargs)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", during)
    _cache().set("fake-value")
    seen.extend(file.read_text(encoding="utf-8") for file in locks.iterdir())
    assert seen
    assert "fake-" not in "".join(seen)


def test_no_fnox_call_carries_the_value_in_its_arguments(fnox: FakeFnox) -> None:
    _cache().set("fake-value")
    assert _cache().get() == "fake-value"
    _cache().delete()

    assert [call[4] for call in fnox.calls] == ["set", "get", "get", "remove"]
    assert "fake-value" not in str(fnox.calls)
    assert ["fake-value" in (each or "") for each in fnox.inputs] == [True, False, False, False]


def test_store_calls_leave_out_the_users_age_key_and_global_config(
    monkeypatch: pytest.MonkeyPatch, store: Path
) -> None:
    seen: list[dict[str, str | None]] = []

    def record(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(argv, 0, "\n", "")

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", record)
    _cache().delete()
    fetch_from_fnox("MY_KEY")

    assert seen == [
        {
            **PLAIN_OUTPUT_ENV,
            "NO_GRAPHICS": None,
            "FNOX_AGE_KEY": None,
            "FNOX_CONFIG_DIR": str(store),
        },
        {**PLAIN_OUTPUT_ENV, "NO_GRAPHICS": None},
        {**PLAIN_OUTPUT_ENV, "NO_GRAPHICS": "1", "RUST_LOG": "warn", "FNOX_IF_MISSING": "error"},
    ]


def test_a_store_that_cannot_be_looked_up_is_unreadable(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, store: Path
) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(type(store), "read_bytes", refuse)
    for act in (_cache().get, _cache().delete):
        with pytest.raises(SecretError, match="Permission denied") as caught:
            act()
        assert str(store) in caught.value.message
    assert fnox.calls == []


@pytest.mark.skipif(sys.platform == "win32", reason="chmod does not lock a folder there")
def test_a_delete_in_a_folder_that_cannot_be_entered_says_so(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, tmp_path: Path
) -> None:
    folder = tmp_path / "locked"
    folder.mkdir()
    monkeypatch.setattr(FnoxCache, "cache_file", folder / "fnox.local.toml")
    folder.chmod(0)
    try:
        with pytest.raises(SecretError, match=r"cannot write .*Permission denied"):
            _cache().delete()
    finally:
        folder.chmod(0o700)
    assert fnox.calls == []


def test_a_delete_in_an_empty_store_changes_nothing(fnox: FakeFnox, store: Path) -> None:
    store.write_bytes(b"")
    _cache().delete()
    assert store.read_bytes() == b""
    assert fnox.calls == []


def test_a_delete_that_empties_the_file_is_refused_and_leaves_the_store_as_it_was(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cache().set("fake-value")
    before = store.read_bytes()

    def empties_the_file(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        result = fnox(argv, **kwargs)
        if "remove" in argv:
            Path(argv[3]).write_bytes(b"")
        return result

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", empties_the_file)
    with pytest.raises(SecretError) as caught:
        _cache().delete()
    assert caught.value.message == f"cannot write {store}: fnox left the file empty"
    assert store.read_bytes() == before
    assert list(store.parent.glob("*.toml*")) == [store]


def test_a_store_read_without_age_keygen_names_the_store_and_the_install(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, store: Path, tmp_path: Path
) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.fnox._age_pubkey", _age_pubkey)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SecretError, match=r"age-keygen not found.*bake setup-dev") as caught:
        _cache().get()
    assert str(store) in caught.value.message
    assert fnox.calls == []


def test_a_refresh_that_fetches_nothing_says_the_stored_entry_cannot_be_read(
    fnox: FakeFnox, store: Path
) -> None:
    fnox.fails["get"] = LOST_KEY[0]
    cache = FnoxCache(key="MY_KEY", namespace="ns", fetch_fn=lambda: "", cached_type=str)
    with pytest.raises(SecretError, match="nothing was fetched, and the store cannot be read") as e:
        cache.refresh()
    assert "Secret 'MY_KEY' is empty in the remote" in e.value.message
    assert str(store) in e.value.message


def test_a_store_made_with_another_age_key_file_refuses_a_save(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, store: Path, tmp_path: Path
) -> None:
    old, new = tmp_path / "old.txt", tmp_path / "new.txt"
    write_empty_store(store, old)
    monkeypatch.setattr(FnoxCache, "age_key_file", new)
    with pytest.raises(SecretError, match="setup-fnox") as caught:
        _cache().set("fake-value")
    assert old.as_posix() in caught.value.message
    assert str(new) in caught.value.message
    assert fnox.calls == []

    monkeypatch.setattr(FnoxCache, "age_key_file", old)
    _cache().set("fake-value")
