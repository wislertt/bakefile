import errno
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import keyring
import pytest
from keyring.errors import KeyringLocked

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import FnoxSpace
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchFn,
    MemoryCache,
    NullFetchFn,
    SecretError,
)
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import flat
from tests.utils.fake_fnox import FakeFnox

pytestmark = pytest.mark.usefixtures("scratch_machine", "fnox")

KEY = "API_KEY"
SEED = "FNOX_X_TOKEN"
LOCKED = "keychain is locked"
COMMANDS = [("get", KEY), ("refresh", KEY), ("refresh",), ("set", KEY), ("del", KEY)]
COMMANDS += [("del", "--all")]


class KeyringBook(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            CallableFetchFn[str | None](KEY, fetch=lambda: "fake-api"),
            NullFetchFn[str | None]("TYPED"),
        )


class FnoxBook(FnoxSpace):
    fnox_secrets = (KEY,)
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Token"}


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch) -> FakeFnox:
    fake = FakeFnox(remote={KEY: "fake-api"})
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


@pytest.fixture(params=["keyring", "broken-file", "lost-age-key"])
def broken(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    tmp_path: Path,
) -> SecretUtils:
    store = tmp_path / "fnox.local.toml"
    if request.param == "broken-file":
        store.write_text("not = [toml\n", encoding="utf-8")
        fnox.config_files = [store]
        return FnoxBook()
    if request.param == "lost-age-key":
        (tmp_path / "age.txt").unlink()
        fnox.config_files = [store]
        return FnoxBook()

    def locked(*_: str) -> None:
        raise KeyringLocked(LOCKED)

    for name in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(keyring.get_keyring(), name, locked)
    return KeyringBook()


def _run(book: SecretUtils, *args: str, dry_run: bool) -> tuple[int, str, str]:
    MemoryCache._storage.clear()
    obj = context(dry_run=dry_run).obj
    result = invoke_in_bake(book, ["secret", *args], stdin="fake-new", obj=obj)
    # the dry run and the real run may round their time differently
    stderr = re.sub(r"  \d+\.\ds$", "  TIME", strip_ansi(result.stderr), flags=re.MULTILINE)
    return result.exit_code, result.stdout, stderr


@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
def test_dry_run_with_a_broken_store_ends_as_the_real_run_does(
    broken: SecretUtils, args: tuple[str, ...]
) -> None:
    dry = _run(broken, *args, dry_run=True)
    real = _run(broken, *args, dry_run=False)

    assert dry[0] == real[0], dry
    if real[0]:
        assert dry == real


@pytest.mark.parametrize("args", [a for a in COMMANDS if a[0] != "get"], ids=" ".join)
def test_a_store_that_cannot_be_used_fails_every_change(
    broken: SecretUtils, args: tuple[str, ...]
) -> None:
    code, stdout, stderr = _run(broken, *args, dry_run=True)

    assert code == 1
    assert "would" not in (stdout + stderr).lower()


def _files(folder: Path) -> dict[Path, bytes | None]:
    return {p: p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
@pytest.mark.parametrize("store", ["none", "empty", "damaged-entry"])
def test_dry_run_with_a_usable_store_writes_and_fetches_nothing(
    fnox: FakeFnox,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    store: str,
    args: tuple[str, ...],
) -> None:
    if store == "none":
        monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(tmp_path / "new" / "fnox.local.toml"))
    elif store == "damaged-entry":
        fnox.entries[f"bakebook__{KEY}"] = "fake-garbage"
    before = _files(tmp_path)

    code, stdout, stderr = _run(FnoxBook(), *args, dry_run=True)

    assert code == 0, stderr
    assert "would" in (stdout + stderr).lower() or f"{KEY} not saved in" in flat(stdout)
    assert _files(tmp_path) == before
    assert not [call for call in fnox.calls if KEY in call or "set" in call or "remove" in call]


def test_a_save_makes_the_folder_of_a_new_store(
    fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store = tmp_path / "new" / "fnox.local.toml"
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(store))

    code, _, stderr = _run(FnoxBook(), "set", KEY, dry_run=False)

    assert code == 0, stderr
    assert "fake-new" in fnox.saved(store)[f"bakebook__{KEY}"]


def test_get_names_the_cause_of_a_broken_store_file_once(fnox: FakeFnox, tmp_path: Path) -> None:
    store = tmp_path / "fnox.local.toml"
    store.write_text("not = [toml\n", encoding="utf-8")
    fnox.config_files = [store]

    code, _, stderr = _run(FnoxBook(), "get", KEY, dry_run=False)

    assert code == 1
    assert flat(stderr).count("it is not valid TOML") == 1


def test_get_without_fnox_still_names_the_store_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def missing(*_: object, **_kwargs: object) -> None:
        raise FileNotFoundError

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", missing)

    code, _, stderr = _run(FnoxBook(), "get", KEY, dry_run=False)

    assert code == 1
    assert str(tmp_path / "fnox.local.toml") in "".join(stderr.replace("│", "").split())


@pytest.fixture
def locked_folder(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "locked"
    folder.mkdir()
    shutil.copy(tmp_path / "fnox.local.toml", folder)
    folder.chmod(0o500)
    yield folder
    folder.chmod(0o700)


posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="chmod does not lock a folder there"
)


@posix_only
@pytest.mark.parametrize("args", COMMANDS[1:], ids=" ".join)
@pytest.mark.parametrize("store", ["fnox.local.toml", "new/fnox.local.toml"])
def test_dry_run_in_a_folder_bake_cannot_write_ends_as_the_real_run_does(
    monkeypatch: pytest.MonkeyPatch, locked_folder: Path, store: str, args: tuple[str, ...]
) -> None:
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(locked_folder / store))

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert dry[0] == real[0] == int(store == "fnox.local.toml" or args[0] != "del"), dry
    if dry[0]:
        assert "would" not in "".join(dry[1:]).lower()
        assert str(locked_folder) in "".join(dry[2].replace("│", "").split())


@posix_only
@pytest.mark.parametrize("args", [("refresh", KEY), ("refresh",)], ids=" ".join)
def test_refresh_in_a_folder_bake_cannot_write_says_nothing_of_the_saved_copy(
    monkeypatch: pytest.MonkeyPatch, locked_folder: Path, fnox: FakeFnox, args: tuple[str, ...]
) -> None:
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(locked_folder / "fnox.local.toml"))
    fnox.entries[f"bakebook__{KEY}"] = '{"value": "fake-old", "timestamp": 1}'
    assert FnoxBook().vault().has_value(KEY)

    for dry_run in (True, False):
        code, _, stderr = _run(FnoxBook(), *args, dry_run=dry_run)

        assert code == 1
        assert "saved copy" not in flat(stderr)


@posix_only
@pytest.mark.parametrize("args", [("del", KEY), ("del", "--all")], ids=" ".join)
def test_a_delete_with_an_empty_store_passes_in_a_folder_bake_cannot_write(
    monkeypatch: pytest.MonkeyPatch, locked_folder: Path, args: tuple[str, ...]
) -> None:
    store = locked_folder / "fnox.local.toml"
    store.write_bytes(b"")
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(store))

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert (dry[0], real[0]) == (0, 0), (dry, real)


@pytest.mark.skipif(sys.platform != "darwin", reason="the ACL is one of macOS")
@pytest.mark.parametrize("args", COMMANDS[1:], ids=" ".join)
def test_a_real_run_works_in_a_folder_that_refuses_only_new_folders(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    acl = "everyone deny add_subdirectory"
    subprocess.run(["/bin/chmod", "+a", acl, str(tmp_path)], check=True)

    code, _, stderr = _run(FnoxBook(), *args, dry_run=False)

    assert code == 0, stderr


@posix_only
@pytest.mark.parametrize("args", COMMANDS[1:], ids=" ".join)
def test_dry_run_with_a_link_into_a_folder_bake_cannot_write_ends_as_the_real_run_does(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, locked_folder: Path, args: tuple[str, ...]
) -> None:
    link = tmp_path / "linked" / "fnox.local.toml"
    link.parent.mkdir()
    link.symlink_to(locked_folder / "fnox.local.toml")
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(link))

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert (dry[0], real[0]) == (1, 1), (dry, real)
    assert str(locked_folder.resolve()) in "".join(dry[2].replace("│", "").split())


@pytest.mark.parametrize("args", COMMANDS[1:], ids=" ".join)
@pytest.mark.parametrize(("content", "code"), [("*.log\n", 1), ("*.local.toml\n", 0)])
def test_dry_run_with_a_read_only_gitignore_ends_as_the_real_run_does(
    tmp_path: Path, content: str, code: int, args: tuple[str, ...]
) -> None:
    gitignore = tmp_path / ".gitignore"
    gitignore.write_text(content, encoding="utf-8")
    gitignore.chmod(0o400)

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert (dry[0], real[0]) == (code, code), (dry, real)
    if code:
        assert str(gitignore) in "".join(dry[2].replace("│", "").split())


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no write-only file")
@pytest.mark.parametrize("args", COMMANDS[1:], ids=" ".join)
def test_dry_run_with_a_gitignore_bake_cannot_read_ends_as_the_real_run_does(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    gitignore = tmp_path / ".gitignore"
    gitignore.write_text("*.local.toml\n", encoding="utf-8")
    gitignore.chmod(0o200)

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert (dry[0], real[0]) == (1, 1), (dry, real)
    assert str(gitignore) in "".join(dry[2].replace("│", "").split())


@pytest.fixture
def refused_parent_file(fnox: FakeFnox, tmp_path: Path) -> Path:
    file = tmp_path / "outer" / "fnox.local.toml"
    file.parent.mkdir()
    file.write_text('[providers.bw]\ntype = "vault"\n', encoding="utf-8")
    fnox.config_files = [file]
    return file


@pytest.mark.parametrize("args", COMMANDS[:3], ids=" ".join)
def test_dry_run_of_a_fetch_that_a_refused_file_stops_ends_as_the_real_run_does(
    refused_parent_file: Path, args: tuple[str, ...]
) -> None:
    dry = _run(FnoxBook(), *args, dry_run=True)

    assert dry == _run(FnoxBook(), *args, dry_run=False)
    assert dry[0] == 1
    assert str(refused_parent_file) in "".join(dry[2].replace("│", "").split())


@pytest.fixture
def no_fnox(fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch) -> None:
    _ = fnox

    def missing(*_: object, **_kwargs: object) -> None:
        raise FileNotFoundError

    which = shutil.which
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", missing)
    monkeypatch.setattr(
        "bakelib.refreshable_cache.fnox.shutil.which",
        lambda name: None if name == "fnox" else which(name),
    )


@pytest.mark.usefixtures("no_fnox")
@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
@pytest.mark.parametrize("has_store", [True, False])
def test_dry_run_without_fnox_ends_as_the_real_run_does(
    tmp_path: Path, has_store: bool, args: tuple[str, ...]
) -> None:
    if not has_store:
        (tmp_path / "fnox.local.toml").unlink()

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert dry[0] == real[0] == int(has_store or args[0] != "del"), dry
    if real[0]:
        assert dry == real
        assert "fnox not found" in flat(dry[2])


@pytest.mark.usefixtures("no_fnox")
def test_set_without_fnox_fails_before_it_reads_the_value(monkeypatch: pytest.MonkeyPatch) -> None:
    read: list[str] = []
    monkeypatch.setattr("bakelib.bakebooks.secret.secret._read_value", read.append)

    code, _, _ = _run(FnoxBook(), "set", KEY, dry_run=False)

    assert (code, read) == (1, [])


@dataclass(frozen=True)
class CheckedFetchFn(FetchFn[str | None]):
    def check_fetch(self) -> None:
        raise SecretError("fake-refusal")

    def __call__(self) -> str | None:
        raise AssertionError("fetched")


class CheckedBook(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (CheckedFetchFn(KEY),)


@pytest.mark.parametrize("args", COMMANDS[:3], ids=" ".join)
def test_dry_run_fails_with_the_fetch_functions_own_check_and_never_fetches(
    args: tuple[str, ...],
) -> None:
    code, stdout, stderr = _run(CheckedBook(), *args, dry_run=True)

    assert code == 1
    assert "fake-refusal" in stderr
    assert "would" not in (stdout + stderr).lower()


def test_a_plain_function_as_the_fetch_function_can_be_refreshed() -> None:
    cache = MemoryCache[str](key=KEY, fetch_fn=lambda: "fake-api", cached_type=str)

    cache.check_refresh()

    assert cache.refresh() == "fake-api"


def _broken_program(*_: object, **_kwargs: object) -> None:
    raise OSError(errno.ENOEXEC, "Exec format error")


@pytest.mark.parametrize("args", [("set", KEY), ("refresh", KEY), ("del", KEY)], ids=" ".join)
@pytest.mark.parametrize("cause", ["shim", "broken-program"])
def test_a_fnox_that_does_not_run_fails_a_dry_run_as_it_does_the_real_one(
    fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch, cause: str, args: tuple[str, ...]
) -> None:
    fnox.fails["--version"] = "fake-code"
    if cause == "broken-program":
        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", _broken_program)
    monkeypatch.setattr("bakelib.bakebooks.secret.secret._read_value", pytest.fail)

    dry = _run(FnoxBook(), *args, dry_run=True)
    real = _run(FnoxBook(), *args, dry_run=False)

    assert dry == real
    assert dry[0] == 1
    assert "Run `fnox --version` in a terminal to see why" in flat(dry[2])
