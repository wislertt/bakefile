import json
import logging
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

import pytest
from typer.testing import Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import FnoxSpace
from bakelib.refreshable_cache import (
    FetchFn,
    FnoxCache,
    MemoryCache,
    NullFetchFn,
    RefreshableCacheRegistry,
    SecretError,
)
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import flat
from tests.utils.fake_fnox import LOST_KEY, FakeFnox
from tests.utils.setup_fnox import run_setup_fnox

SEED = "FNOX_X_TOKEN"
UNREADABLE = [*LOST_KEY, "fnox::config::invalid_toml"]
FAILED_SAVES = [("set", "fnox::config::write_failed"), *(("get", code) for code in UNREADABLE)]


class Demo(FnoxSpace):
    fnox_secrets = ("API_KEY", "DB_KEY")
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Tok"}

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (*super().get_secret_fetch_fns(), NullFetchFn[str | None]("TYPED"))


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, scratch_machine: None, tmp_path: Path) -> Path:
    _ = scratch_machine
    for name in (SEED, "FNOX_PROFILE"):
        monkeypatch.setenv(name, "")
    return tmp_path / "fnox.local.toml"


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch, store: Path) -> FakeFnox:
    _ = store
    fake = FakeFnox(remote={"API_KEY": "fake-api", "DB_KEY": "fake-db"})
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


@pytest.fixture
def space(tmp_path: Path) -> Demo:
    key_file = tmp_path / "age.txt"
    key_file.touch()
    return Demo(fnox_age_key_file=key_file)


def _invoke(space: FnoxSpace, *args: str, stdin: str = "") -> Result:
    return invoke_in_bake(space, list(args), stdin=stdin, obj=context().obj)


def _invoke_setup_fnox(space: FnoxSpace, folder: Path) -> Result:
    with context(chdir=folder, dry_run=False) as ctx:
        return run_setup_fnox(space, ctx)


def _error(result: Result) -> str:
    output = " ".join(strip_ansi(result.output).replace("│", " ").split())
    assert result.exit_code == 1, output
    assert isinstance(result.exception, SystemExit)
    assert "fake-" not in output
    return output


def _entry(value: str) -> str:
    return json.dumps({"value": value, "timestamp": 1.0})


@pytest.mark.parametrize(("verb", "code"), FAILED_SAVES)
def test_set_exits_1_when_the_file_did_not_take_the_value(
    fnox: FakeFnox, space: Demo, verb: str, code: str
) -> None:
    fnox.fails[verb] = code
    output = _error(_invoke(space, "secret", "set", "API_KEY", stdin="fake-new"))
    assert code in output
    assert "saved in" not in output


@pytest.mark.parametrize(("verb", "code"), FAILED_SAVES)
def test_setup_fnox_fails_when_the_file_did_not_take_the_seed(
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    space: Demo,
    tmp_path: Path,
    verb: str,
    code: str,
) -> None:
    monkeypatch.setenv(SEED, "fake-seed")
    fnox.fails[verb] = code
    output = _error(_invoke_setup_fnox(space, tmp_path))
    _before, failed, cause = output.partition(f"{MARKS.fail} {SEED} not saved")
    assert failed
    assert cause.count(code) == 1
    assert "tested, stored" not in output


@pytest.mark.usefixtures("fnox")
def test_setup_fnox_fails_when_only_memory_took_the_seed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    space: Demo,
    store: Path,
) -> None:
    class MemoryOnly(Demo):
        def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
            return RefreshableCacheRegistry(
                namespace=self.get_secret_namespace(), backends=[MemoryCache]
            )

    monkeypatch.setenv(SEED, "fake-seed")
    memory_only = MemoryOnly(fnox_age_key_file=space.fnox_age_key_file)
    output = _error(_invoke_setup_fnox(memory_only, tmp_path))
    assert f"{MARKS.fail} {SEED} not saved {SEED} was not saved to {store}" in output
    assert "tested, stored" not in output


def test_setup_fnox_reports_a_seed_it_read_back(
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    space: Demo,
    store: Path,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv(SEED, "fake-seed")
    result = _invoke_setup_fnox(space, tmp_path)
    assert result.exit_code == 0, result.output
    assert f"{MARKS.ok} {SEED}  tested, stored" in strip_ansi(result.output)
    assert json.loads(fnox.saved(store)[f"bakebook__{SEED}"])["value"] == "fake-seed"


def test_del_exits_1_when_the_file_refuses(fnox: FakeFnox, space: Demo) -> None:
    fnox.entries["bakebook__API_KEY"] = _entry("fake-old")
    fnox.fails["remove"] = "fnox::config::write_failed"
    output = _error(_invoke(space, "secret", "del", "API_KEY"))
    assert "fnox::config::write_failed" in output
    assert "deleted" not in output


@pytest.mark.usefixtures("fnox")
def test_del_of_a_key_with_no_entry_exits_0(space: Demo) -> None:
    assert _invoke(space, "secret", "del", "API_KEY").exit_code == 0


@pytest.mark.parametrize(("verb", "code"), FAILED_SAVES)
def test_get_prints_the_fetched_value_and_warns_once_per_cause(
    fnox: FakeFnox, space: Demo, verb: str, code: str
) -> None:
    fnox.fails[verb] = code
    first = _invoke(space, "secret", "get", "API_KEY")
    second = _invoke(space, "secret", "get", "DB_KEY")
    assert (first.exit_code, second.exit_code) == (0, 0)
    assert (first.stdout.strip(), second.stdout.strip()) == ("fake-api", "fake-db")
    assert code in first.stderr
    assert "fake-" not in first.stderr
    assert second.stderr == ""


@pytest.mark.parametrize("key", [SEED, "TYPED"])
@pytest.mark.parametrize("code", UNREADABLE)
def test_with_nothing_to_fetch_from_the_error_is_the_stores_cause(
    fnox: FakeFnox, space: Demo, store: Path, key: str, code: str
) -> None:
    fnox.fails["get"] = code
    with pytest.raises(SecretError) as caught:
        space.get_secret(key)
    assert code in caught.value.message
    assert str(store) in caught.value.message
    assert "not set" not in caught.value.message
    output = _error(_invoke(space, "secret", "get", key))
    assert code in output
    assert "not set" not in output


def test_a_failed_fetch_also_gives_the_stores_cause(fnox: FakeFnox, space: Demo) -> None:
    fnox.remote.clear()
    fnox.fails["get"] = LOST_KEY[1]
    output = _error(_invoke(space, "secret", "get", "API_KEY"))
    assert LOST_KEY[1] in output
    assert "auth_failed" in output
    assert "not set" not in output


def test_a_failed_fetch_names_an_unreadable_seed(fnox: FakeFnox, space: Demo) -> None:
    fnox.remote.clear()
    fnox.entries[f"bakebook__{SEED}"] = "fake-garbled"
    output = _error(_invoke(space, "secret", "get", "API_KEY"))
    assert "not in bake's format" in output
    assert "not set" not in output


def test_a_failed_fetch_from_a_readable_store_keeps_its_own_error(
    fnox: FakeFnox, space: Demo
) -> None:
    fnox.remote.clear()
    assert f"{SEED} is not set. To store it, run" in _error(
        _invoke(space, "secret", "get", "API_KEY")
    )
    assert "'TYPED' not found" in _error(_invoke(space, "secret", "get", "TYPED"))


@pytest.mark.usefixtures("fnox")
def test_the_cache_encrypts_to_the_bakebooks_age_key(store: Path, tmp_path: Path) -> None:
    age_keygen = shutil.which("age-keygen")
    assert age_keygen is not None
    key_file = tmp_path / "own" / "age.txt"
    key_file.parent.mkdir()
    subprocess.run([age_keygen, "-pq=false", "-o", key_file], capture_output=True, check=True)
    store.unlink()
    result = _invoke(Demo(fnox_age_key_file=key_file), "secret", "set", "API_KEY", stdin="fake-new")
    assert result.exit_code == 0, result.output
    assert f'key_file = "{key_file.as_posix()}"' in store.read_text(encoding="utf-8")


def test_no_debug_line_holds_a_value(
    fnox: FakeFnox, space: Demo, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    fnox.entries["bakebook__API_KEY"] = "fake-garbled"
    assert space.get_secret("API_KEY") == "fake-api"
    fnox.fails["get"] = LOST_KEY[1]
    with pytest.raises(SecretError):
        space.vault().set("DB_KEY", "fake-new")
    assert "FnoxCache" in caplog.text
    assert "fake-" not in caplog.text


@pytest.mark.usefixtures("fnox")
def test_del_all_names_each_stored_seed_it_deleted(
    monkeypatch: pytest.MonkeyPatch, space: Demo
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    for key in (SEED, "TYPED"):
        assert _invoke(space, "secret", "set", key, stdin="fake-one").exit_code == 0

    result = _invoke(space, "secret", "del", "--all")

    output = " ".join(strip_ansi(result.output).split())
    assert result.exit_code == 0, output
    assert f"{MARKS.warn} {SEED} deleted from fnox.local.toml on this machine" in output
    assert "`bake setup-fnox`" in output
    assert not space.vault().has_value(SEED)
    assert "setup-fnox" not in _invoke(space, "secret", "del", "--all").output


@pytest.mark.usefixtures("fnox")
def test_ctrl_c_during_del_all_claims_no_deleted_seed(
    monkeypatch: pytest.MonkeyPatch, space: Demo
) -> None:
    assert _invoke(space, "secret", "set", SEED, stdin="fake-one").exit_code == 0

    def stop(_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(FnoxCache, "delete", stop)
        result = _invoke(space, "secret", "del", "--all")

    assert result.exit_code == 130
    assert "deleted" not in result.output
    assert space.vault().has_value(SEED)


def test_del_all_does_not_claim_a_seed_it_could_not_read_was_stored(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, space: Demo
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    fnox.fails["get"] = LOST_KEY[0]

    result = _invoke(space, "secret", "del", "--all")

    output = " ".join(strip_ansi(result.output).split())
    assert result.exit_code == 0, output
    assert f"{MARKS.warn} {SEED} may have been deleted from fnox.local.toml" in output
    assert f"{SEED} deleted" not in output


def test_del_all_that_failed_for_one_key_names_the_seed_it_deleted(
    monkeypatch: pytest.MonkeyPatch, fnox: FakeFnox, space: Demo
) -> None:
    _ = fnox
    monkeypatch.setattr(bake_settings, "github_actions", False)
    assert _invoke(space, "secret", "set", SEED, stdin="fake-one").exit_code == 0
    typed = space.vault().get_cache("TYPED")

    def refuse() -> None:
        raise SecretError("refused")

    monkeypatch.setattr(typed, "delete", refuse)
    result = _invoke(space, "secret", "del", "--all")

    output = " ".join(strip_ansi(result.output).split())
    assert result.exit_code == 1
    assert f"{MARKS.warn} {SEED} deleted from fnox.local.toml on this machine" in output
    assert f"{MARKS.fail} TYPED not deleted │ refused" in output
    assert f"{MARKS.fail} del 1 not deleted, 1 deleted, 2 not stored" in output


@pytest.mark.parametrize(
    ("key", "note"),
    [
        ("API_KEY", "The remote is unchanged; `bake secret refresh API_KEY` replaces"),
        ("TYPED", "bake keeps no other copy."),
        (SEED, "bake keeps no other copy. It is saved, not tested: `bake setup-fnox` tests it."),
    ],
)
@pytest.mark.usefixtures("fnox")
def test_set_names_the_cache_file_and_what_else_holds_the_value(
    space: Demo, key: str, note: str
) -> None:
    result = _invoke(space, "secret", "set", key, stdin="fake-one")

    output = flat(result.stderr)
    assert result.exit_code == 0, output
    assert f"{MARKS.ok} {key} saved in fnox.local.toml on this machine {note}" in output
    assert ("not tested" in output) is (key == SEED)


def test_del_does_not_say_a_key_it_could_not_read_was_missing(fnox: FakeFnox, space: Demo) -> None:
    fnox.fails["get"] = LOST_KEY[0]

    result = _invoke(space, "secret", "del", "TYPED")

    assert result.exit_code == 0, result.output
    said = f"{MARKS.ok} TYPED  may have been deleted from fnox.local.toml on this machine"
    assert said in strip_ansi(result.stderr).splitlines()
