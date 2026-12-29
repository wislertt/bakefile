import json
from collections.abc import Generator, Mapping
from pathlib import Path
from typing import ClassVar

import keyring
import pytest
from typer.testing import Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKE
from bake.utils.settings import bake_settings
from bakelib import FnoxSpace
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchFn,
    NullFetchFn,
    UserInputFetchFn,
)
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import RunCli, flat
from tests.utils.fake_fnox import FakeFnox

MODE = "BAKE_SECRET_CACHE_MODE"
KEY = "API_KEY"
SEED = "FNOX_X_TOKEN"
FETCHED = "fake-fetched"
SAVED = "fake-saved"
CAUSE = f"{MODE} is `memory`"
TO_SAVE = f"set {MODE} to `persistent`"
COMMANDS = [
    ["list"],
    ["get", KEY],
    ["set", KEY],
    ["del", KEY],
    ["del", "--all"],
    ["refresh"],
    ["refresh", KEY],
]
BAKEFILE = """
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import CallableFetchFn


class MyBakebook(SecretUtils):
    def get_secret_fetch_fns(self):
        return (CallableFetchFn[str | None]("API_KEY", fetch=lambda: "fake-fetched"),)


bakebook = MyBakebook()
"""


class Book(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            CallableFetchFn[str | None](KEY, fetch=lambda: FETCHED),
            CallableFetchFn[str | None]("DB_KEY", fetch=lambda: FETCHED),
        )


class TypedBook(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            CallableFetchFn[str | None](KEY, fetch=lambda: FETCHED),
            UserInputFetchFn("ASKED"),
            NullFetchFn[str | None]("TYPED"),
        )


class FnoxBook(FnoxSpace):
    fnox_secrets = (KEY,)
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Token"}


@pytest.fixture(autouse=True)
def fnox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeFnox:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.delenv(SEED, raising=False)
    monkeypatch.delenv("ASKED", raising=False)
    fake = FakeFnox(remote={KEY: FETCHED})
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


@pytest.fixture
def untouched_keyring(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    def refuse(*_: object) -> None:
        pytest.fail("the keyring was reached")

    for key in (KEY, "TYPED"):
        keyring.set_password("bakebook", key, json.dumps({"value": SAVED, "timestamp": 1.0}))
    with monkeypatch.context() as patch:
        for name in ("get_password", "set_password", "delete_password"):
            patch.setattr(keyring, name, refuse)
        yield


@pytest.fixture
def memory(monkeypatch: pytest.MonkeyPatch, untouched_keyring: None) -> None:
    _ = untouched_keyring
    monkeypatch.setenv(MODE, "memory")


def _secret(book: SecretUtils, *args: str, dry_run: bool = False) -> Result:
    obj = context(dry_run=dry_run).obj
    result = invoke_in_bake(book, ["secret", *args], obj=obj, stdin="fake-typed\n")
    assert "fake-typed" not in result.output
    assert SAVED not in result.output
    if args[0] != "get":
        assert FETCHED not in result.output
    return result


def test_the_default_mode_saves_values() -> None:
    book = Book()

    assert book.bake_secret_cache_mode == "persistent"
    assert _secret(book, "set", KEY).exit_code == 0
    assert "fake-typed" in (keyring.get_password("bakebook", KEY) or "")


@pytest.mark.usefixtures("memory")
@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
@pytest.mark.parametrize(
    ("args", "said"),
    [
        (["set", KEY], f"Could not save '{KEY}': {CAUSE}"),
        (["del", KEY], f"Could not delete '{KEY}': {CAUSE}"),
        (["del", "--all"], f"Could not delete the tracked secrets: {CAUSE}"),
    ],
)
def test_set_and_del_refuse_and_touch_nothing_in_memory_mode(
    monkeypatch: pytest.MonkeyPatch, args: list[str], said: str, dry_run: bool
) -> None:
    monkeypatch.setattr(
        "bakelib.bakebooks.secret.secret._read_value", lambda _: pytest.fail("asked for a value")
    )

    result = _secret(Book(), *args, dry_run=dry_run)

    assert result.exit_code == 1
    assert said in flat(result.stderr)
    assert TO_SAVE in flat(result.stderr)
    assert result.stdout == ""


@pytest.mark.usefixtures("scratch_machine")
@pytest.mark.parametrize("args", [["set", KEY], ["del", KEY], ["del", "--all"]])
def test_set_and_del_leave_the_fnox_store_untouched_in_memory_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, args: list[str]
) -> None:
    monkeypatch.setattr(
        "bakelib.refreshable_cache.fnox.run", lambda *_, **__: pytest.fail("fnox ran")
    )
    monkeypatch.setenv(MODE, "memory")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}

    result = _secret(FnoxBook(), *args)

    assert result.exit_code == 1
    assert CAUSE in flat(result.stderr)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


@pytest.mark.usefixtures("memory")
def test_get_fetches_past_the_store_in_memory_mode() -> None:
    result = _secret(Book(), "get", KEY)

    assert result.exit_code == 0, result.output
    assert result.stdout == FETCHED + "\n"
    assert result.stderr == ""


@pytest.mark.usefixtures("memory")
def test_a_dry_run_of_get_names_no_store_in_memory_mode() -> None:
    result = _secret(Book(), "get", KEY, dry_run=True)

    assert result.exit_code == 0, result.output
    assert flat(result.stderr) == f"● Would fetch {KEY} and print it, and save nothing"


@pytest.mark.usefixtures("memory")
def test_get_reads_a_typed_key_as_not_set_in_memory_mode() -> None:
    result = _secret(TypedBook(), "get", "TYPED")

    assert result.exit_code == 1
    assert "Secret 'TYPED' not found." in flat(result.stderr)
    assert CAUSE in flat(result.stderr)
    assert "bake secret set" not in flat(result.stderr)


@pytest.mark.usefixtures("memory")
def test_refresh_of_one_key_says_the_value_is_not_saved_in_memory_mode() -> None:
    result = _secret(Book(), "refresh", KEY)

    assert result.exit_code == 0, result.output
    assert f"{MARKS.ok} {KEY}  fetched, not saved" in strip_ansi(result.stderr)
    assert CAUSE in flat(result.stderr)
    assert "refreshed" not in result.output


@pytest.mark.usefixtures("memory")
def test_a_bare_refresh_counts_the_values_it_did_not_save_in_memory_mode() -> None:
    result = _secret(Book(), "refresh")

    assert result.exit_code == 0, result.output
    assert "2 fetched and not saved" in flat(result.stderr)
    assert flat(result.stderr).count(CAUSE) == 1


@pytest.mark.usefixtures("memory")
def test_a_dry_run_of_refresh_plans_no_save_in_memory_mode() -> None:
    result = _secret(Book(), "refresh", dry_run=True)

    assert result.exit_code == 0, result.output
    assert f"{KEY}  would fetch, not save" in strip_ansi(result.stdout)
    assert "would fetch 2 and save nothing" in flat(result.stdout)
    assert "keyring" not in result.output


@pytest.mark.usefixtures("memory")
def test_refresh_of_a_typed_key_does_not_advise_a_save_in_memory_mode() -> None:
    result = _secret(TypedBook(), "refresh", "TYPED")

    assert result.exit_code == 1
    assert "not refreshed" in flat(result.stderr)
    assert CAUSE in flat(result.stderr)
    assert "bake secret set" not in result.output


@pytest.mark.usefixtures("memory")
def test_refresh_keeps_the_cause_of_a_failed_fetch_in_memory_mode() -> None:
    class Failing(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (CallableFetchFn[str | None](KEY, fetch=lambda: str(1 / 0)),)

    result = _secret(Failing(), "refresh", KEY)

    assert result.exit_code == 1
    assert "ZeroDivisionError" in flat(result.stderr)


@pytest.mark.usefixtures("memory")
def test_an_interrupted_refresh_says_nothing_was_saved_in_memory_mode() -> None:
    def interrupt() -> str:
        raise KeyboardInterrupt

    class Interrupted(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (
                CallableFetchFn[str | None](KEY, fetch=lambda: FETCHED),
                CallableFetchFn[str | None]("DB_KEY", fetch=interrupt),
            )

    result = _secret(Interrupted(), "refresh")

    assert result.exit_code == 130
    assert "1 fetched and not saved, 1 interrupted, nothing saved" in flat(result.stderr)


@pytest.mark.usefixtures("memory")
def test_list_says_values_stay_in_memory_and_never_reads_the_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _secret(TypedBook(), "list")

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stdout).splitlines() == [
        f"{MARKS.skip} API_KEY  not saved, bake fetches it on each run that needs it",
        f"{MARKS.skip} ASKED    not saved, bake asks you for it on each run that needs it",
        f"{MARKS.skip} TYPED    not set, bake has nowhere to fetch it from",
    ]
    assert CAUSE in flat(result.stderr)

    monkeypatch.setenv("ASKED", "fake-exported")
    listed = _secret(TypedBook(), "list").stdout
    assert "bake takes it from the environment on each run that needs it" in listed


@pytest.mark.usefixtures("memory")
def test_list_names_a_value_this_run_already_holds() -> None:
    book = Book()
    book.get_secret(KEY)

    assert f"{KEY}  in memory until this run ends" in _secret(book, "list").stdout


@pytest.mark.usefixtures("scratch_machine")
def test_list_says_a_seed_secret_comes_from_the_environment_in_memory_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(MODE, "memory")

    assert f"{SEED}  not set, export {SEED}" in strip_ansi(_secret(FnoxBook(), "list").stdout)


def test_list_names_the_store_in_persistent_mode() -> None:
    result = _secret(Book(), "list")

    assert result.exit_code == 0, result.output
    assert "Values are kept in the system keyring on this machine." in flat(result.stderr)


def test_the_environment_wins_over_a_dotenv_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(f"{MODE}=persistent\n", encoding="utf-8")
    assert Book().bake_secret_cache_mode == "persistent"

    monkeypatch.setenv(MODE, "memory")
    assert Book().bake_secret_cache_mode == "memory"

    monkeypatch.delenv(MODE)
    (tmp_path / ".env").write_text(f"{MODE}=memory\n", encoding="utf-8")
    assert Book().bake_secret_cache_mode == "memory"


@pytest.mark.usefixtures("untouched_keyring")
@pytest.mark.parametrize(
    ("args", "value", "source"),
    [
        pytest.param(
            args,
            value,
            source,
            id=f"{' '.join(args)}-{value}-{source}",
            # quick: every command for one value, and every value and source for one command
            marks=()
            if args == ["get", KEY] or (value, source) == ("memroy", "environment")
            else pytest.mark.slow,
        )
        for source in ("environment", "dotenv")
        for value in ("", " ", "MEMORY", "memroy")
        for args in COMMANDS
    ],
)
def test_an_invalid_mode_fails_every_command_and_never_falls_back_to_the_store(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    run_cli: RunCli,
    args: list[str],
    value: str,
    source: str,
) -> None:
    if source == "environment":
        monkeypatch.setenv(MODE, value)
    else:
        (tmp_path / ".env").write_text(f'{MODE}="{value}"\n', encoding="utf-8")
    (tmp_path / "bakefile.py").write_text(BAKEFILE, encoding="utf-8")

    result = run_cli(CMD_BAKE, tmp_path, ["secret", *args]).stripped()

    assert result.exit_code == 1
    assert f"Environment variable: {MODE}" in flat(result.err)
    assert "'persistent' or 'memory'" in flat(result.err)
    assert result.out == ""
