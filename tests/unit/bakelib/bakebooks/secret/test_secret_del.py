from collections.abc import Callable

import keyring
import pytest
from keyring.errors import KeyringLocked, PasswordDeleteError
from typer.testing import Result

from bake.cli.common.context import context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchFn,
    MemoryCache,
    NullFetchFn,
    SecretError,
)
from bakelib.refreshable_cache.fnox import SeedSecretFetchFn
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import record_terminal

TYPED = "DEMO_TYPED"
FETCHED = "DEMO_FETCHED"
SEED = "DEMO_SEED"
OTHER_SEED = "DEMO_SEED_TWO"
FROM = "from the system keyring on this machine"
NO_REMOTE = f"  {MARKS.gutter} No remote was changed."


@pytest.fixture(autouse=True)
def not_in_github_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setattr(bake_settings, "bake_nested", False)


class _Book(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            NullFetchFn[str | None](TYPED),
            CallableFetchFn[str | None](FETCHED, fetch=lambda: "fake-remote"),
        )


class _SeedBook(_Book):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        seeds = (SeedSecretFetchFn(key) for key in (OTHER_SEED, SEED))
        return (*seeds, *super().get_secret_fetch_fns())


def _fill(bakebook: _Book, *keys: str) -> _Book:
    for key in keys:
        bakebook.vault().set(key, "fake-stored")
    return bakebook


def _full_book() -> _Book:
    return _fill(_Book(), TYPED, FETCHED)


def _del(bakebook: SecretUtils, *args: str) -> Result:
    return invoke_in_bake(bakebook, ["secret", "del", *args], obj=context().obj)


def _text(output: str) -> str:
    return " ".join(strip_ansi(output).replace("│", " ").split())


@pytest.mark.parametrize("args", [(), (TYPED, "--all"), ("--all", TYPED)])
def test_del_without_one_clear_target_exits_2_and_deletes_nothing(args: tuple[str, ...]) -> None:
    bakebook = _full_book()

    result = _del(bakebook, *args)

    assert result.exit_code == 2
    assert "`bake secret del KEY`" in _text(result.stderr)
    assert "`bake secret del --all`" in _text(result.stderr)
    assert result.stdout == ""
    for key in (TYPED, FETCHED):
        assert bakebook.vault().get(key) == "fake-stored"


def test_del_all_deletes_every_local_copy_and_says_so() -> None:
    bakebook = _full_book()

    result = _del(bakebook, "--all")

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.ok} {FETCHED}  deleted {FROM}",
        f"{MARKS.ok} {TYPED}    deleted {FROM}",
        "",
        f"{MARKS.ok} del  2 deleted (namespace: bakebook)",
        NO_REMOTE,
    ]
    for key in (TYPED, FETCHED):
        assert not bakebook.vault().has_value(key)


def test_del_of_a_stored_key_says_deleted_and_a_second_one_says_nothing_was_stored() -> None:
    bakebook = _full_book()

    first = _del(bakebook, TYPED)
    second = _del(bakebook, TYPED)

    assert (first.exit_code, second.exit_code) == (0, 0)
    assert (first.stdout, second.stdout) == ("", "")
    assert strip_ansi(first.stderr) == f"{MARKS.ok} {TYPED}  deleted {FROM}\n"
    assert strip_ansi(second.stderr) == f"{MARKS.skip} {TYPED}  not stored in the system keyring\n"


def test_del_all_without_tracked_keys_says_so() -> None:
    result = _del(SecretUtils(), "--all")

    assert result.exit_code == 0, result.output
    assert (result.stdout, strip_ansi(result.stderr)) == ("", "No tracked secrets.\n")


def test_del_all_warns_of_each_lost_seed_and_says_once_how_to_store_them_again() -> None:
    result = _del(_fill(_SeedBook(), SEED, OTHER_SEED, FETCHED), "--all")

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.ok} {FETCHED}   deleted {FROM}",
        f"{MARKS.warn} {SEED}      deleted {FROM}",
        f"{MARKS.warn} {OTHER_SEED}  deleted {FROM}",
        f"  {MARKS.gutter} Run `bake setup-fnox` to store them again.",
        f"{MARKS.skip} {TYPED}     not stored in the system keyring",
        "",
        f"{MARKS.ok} del  3 deleted, 1 not stored (namespace: bakebook)",
        NO_REMOTE,
    ]


def test_del_of_a_seed_says_how_to_store_it_again() -> None:
    result = _del(_fill(_SeedBook(), SEED), SEED)

    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.warn} {SEED}  deleted {FROM}",
        f"  {MARKS.gutter} Run `bake setup-fnox` to store it again.",
    ]


@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
@pytest.mark.parametrize("target", [TYPED, "--all"])
def test_del_in_github_actions_never_prints_a_stored_value(
    target: str, dry_run: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    bakebook = _full_book()
    monkeypatch.setattr(bake_settings, "github_actions", True)

    result = invoke_in_bake(bakebook, ["secret", "del", target], obj=context(dry_run=dry_run).obj)

    assert result.exit_code == 0, result.output
    assert ("would delete" if dry_run else "deleted") in result.output
    assert "fake-stored" not in result.stdout
    assert "fake-stored" not in result.stderr


def test_del_does_not_claim_an_unreadable_key_was_stored() -> None:
    keyring.set_password("bakebook", TYPED, "fake-garbage")

    result = _del(_Book(), TYPED)

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.ok} {TYPED}  may have been deleted {FROM}"
    ]


def test_del_all_does_not_claim_an_unreadable_key_was_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locked(*_: str) -> None:
        raise KeyringLocked("locked")

    monkeypatch.setattr(keyring.get_keyring(), "get_password", locked)
    monkeypatch.setattr(keyring.get_keyring(), "delete_password", lambda *_: None)

    result = _del(_SeedBook(), "--all")

    assert result.exit_code == 0, result.output
    lines = strip_ansi(result.stderr).splitlines()
    assert f"{MARKS.warn} {SEED}      may have been deleted {FROM}" in lines
    assert f"{MARKS.ok} {TYPED}     may have been deleted {FROM}" in lines
    total = f"{MARKS.ok} del  4 may have been deleted (namespace: bakebook)"
    assert total in lines


def test_in_github_actions_one_annotation_stands_in_for_the_rows_of_lost_seeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bakebook = _fill(_SeedBook(), SEED, OTHER_SEED)
    monkeypatch.setattr(bake_settings, "github_actions", True)

    result = _del(bakebook, "--all")

    lines = strip_ansi(result.stderr).splitlines()
    assert [line for line in lines if SEED in line or "setup-fnox" in line] == [
        f"::warning::{SEED} deleted {FROM}. {OTHER_SEED} deleted {FROM}. "
        "Run `bake setup-fnox` to store them again."
    ]
    assert f"{MARKS.ok} del  2 deleted, 2 not stored (namespace: bakebook)" in lines


def _refuse_deletes(monkeypatch: pytest.MonkeyPatch, why: Callable[[str], str | None]) -> None:
    delete = keyring.get_keyring().delete_password

    def refuse(service: str, username: str) -> None:
        if reason := why(username):
            raise PasswordDeleteError(reason)
        delete(service, username)

    monkeypatch.setattr(keyring.get_keyring(), "delete_password", refuse)


def test_a_failed_del_all_says_what_became_of_each_key_and_why_it_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bakebook = _fill(_SeedBook(), SEED, OTHER_SEED, FETCHED)
    refused = {FETCHED: "denied by the user", OTHER_SEED: "denied by the user"}
    _refuse_deletes(monkeypatch, refused.get)

    result = _del(bakebook, "--all")

    assert result.exit_code == 1
    assert result.stdout == ""
    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.fail} {FETCHED}   not deleted",
        f"  {MARKS.gutter} KeyringCache: denied by the user",
        f"{MARKS.warn} {SEED}      deleted {FROM}",
        f"  {MARKS.gutter} Run `bake setup-fnox` to store it again.",
        f"{MARKS.fail} {OTHER_SEED}  not deleted",
        f"  {MARKS.gutter} KeyringCache: denied by the user",
        f"{MARKS.skip} {TYPED}     not stored in the system keyring",
        "",
        f"{MARKS.fail} del  2 not deleted, 1 deleted, 1 not stored (namespace: bakebook)",
        NO_REMOTE,
    ]
    MemoryCache._storage.clear()
    assert [bakebook.vault().has_value(key) for key in (FETCHED, SEED, OTHER_SEED)] == [
        True,
        False,
        True,
    ]


@pytest.mark.parametrize("coloured", [True, False])
def test_colour_marks_how_each_deletion_went_and_the_text_holds_without_it(
    monkeypatch: pytest.MonkeyPatch, coloured: bool
) -> None:
    bakebook = _fill(_SeedBook(), SEED, OTHER_SEED, FETCHED)
    _refuse_deletes(monkeypatch, {OTHER_SEED: "denied"}.get)
    shown, terminal = record_terminal(coloured=coloured)
    monkeypatch.setattr(console, "err", terminal)

    _del(bakebook, "--all")

    def sgr(code: int, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if coloured else text

    bold, dim, red, green, yellow = 1, 2, 31, 32, 33
    gutter = f"  {sgr(dim, MARKS.gutter)} "
    assert shown.getvalue().splitlines() == [
        f"{sgr(green, MARKS.ok)} {sgr(bold, FETCHED)}   {sgr(dim, f'deleted {FROM}')}",
        f"{sgr(yellow, MARKS.warn)} {sgr(bold, SEED)}      {sgr(yellow, f'deleted {FROM}')}",
        f"{gutter}Run `bake setup-fnox` to store it again.",
        f"{sgr(red, MARKS.fail)} {sgr(bold, OTHER_SEED)}  {sgr(red, 'not deleted')}",
        f"{gutter}KeyringCache: denied",
        f"{sgr(dim, MARKS.skip)} {sgr(bold, TYPED)}     "
        f"{sgr(dim, 'not stored in the system keyring')}",
        "",
        f"{sgr(red, MARKS.fail)} {sgr(bold, 'del')}  "
        "1 not deleted, 2 deleted, 1 not stored (namespace: bakebook)",
        f"{gutter}No remote was changed.",
    ]


def test_del_all_with_nothing_stored_ends_in_the_skipped_mark() -> None:
    result = _del(_Book(), "--all")

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stderr).splitlines()[-3:] == [
        "",
        f"{MARKS.skip} del  2 not stored (namespace: bakebook)",
        NO_REMOTE,
    ]


def test_a_python_caller_of_a_failed_del_all_catches_a_secret_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bakebook = _full_book()
    _refuse_deletes(monkeypatch, {FETCHED: "denied"}.get)

    with context(), pytest.raises(SecretError, match="denied") as raised:
        bakebook.secret_del(delete_all=True)

    assert raised.value.already_shown


@pytest.mark.parametrize("target", [FETCHED, "--all"])
def test_a_failed_del_whose_error_has_no_text_shows_the_errors_type(
    target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    bakebook = _fill(_Book(), FETCHED)
    _refuse_deletes(monkeypatch, lambda _: " ")

    result = _del(bakebook, target)

    assert result.exit_code == 1
    assert "KeyringCache: PasswordDeleteError" in _text(result.output)
