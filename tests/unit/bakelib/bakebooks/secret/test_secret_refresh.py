import io
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import keyring
import pytest
from keyring.errors import KeyringError
from pydantic import PrivateAttr
from typer.testing import Result

from bake.cli.common.context import context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchFn,
    FnoxFetchFn,
    KeyringCache,
    MemoryCache,
    NullFetchFn,
    RefreshableCache,
    RefreshableCacheRegistry,
    SecretError,
    UserInputFetchFn,
)
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import flat, read_terminal, record_terminal
from tests.utils.fake_fnox import FakeFnox

VALUE = "fake-value-7f3a"
FNOX_TEXT = "fake-fnox-text-91bc"
STORE = "the system keyring on this machine"
KEPT_ROW = "kept, nothing fetched"
NOT_STORED_ROW = "not refreshed, nothing saved"
SPINNER = [mark for mark in MARKS.spinner if mark not in "-|"]
ERASE_LINE = "\x1b[2K"


@pytest.fixture(autouse=True)
def not_in_github_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    monkeypatch.setattr(bake_settings, "bake_nested", False)


@pytest.fixture(autouse=True)
def fnox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeFnox:
    monkeypatch.chdir(tmp_path)
    fake = FakeFnox(
        remote={"API_KEY": VALUE, "DB_KEY": VALUE},
        rejection=f"Error: {FNOX_TEXT}\ndiagnostic code: fnox::provider::auth_failed\n",
    )
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


class _Book(SecretUtils):
    _fetch_fns: tuple[FetchFn[str | None], ...] = PrivateAttr(default=())

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return self._fetch_fns


def _book(*fetch_fns: FetchFn[str | None]) -> _Book:
    book = _Book()
    book._fetch_fns = fetch_fns
    return book


def _refresh(book: SecretUtils, *args: str, dry_run: bool = False) -> Result:
    obj = context(dry_run=dry_run).obj
    result = invoke_in_bake(book, ["secret", "refresh", *args], obj=obj)
    assert VALUE not in result.output
    assert FNOX_TEXT not in result.output
    return result


def _lines(output: str) -> list[str]:
    return re.sub(r"\d+\.\ds", "TIME", strip_ansi(output)).splitlines()


def _live_terminal(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    shown = io.StringIO()
    err = console.Console(
        file=shown, force_terminal=True, force_interactive=True, width=80, legacy_windows=False
    )
    monkeypatch.setattr(console, "err", err)
    return shown


def test_a_bare_refresh_prints_a_row_per_key_and_a_total() -> None:
    result = _refresh(_book(FnoxFetchFn("DB_KEY"), FnoxFetchFn("API_KEY"), NullFetchFn("TYPED")))

    assert (result.exit_code, result.stdout) == (0, "")
    assert "\x1b" not in result.output
    assert _lines(result.stderr) == [
        f"{MARKS.start} DB_KEY   $ fnox get DB_KEY",
        f"{MARKS.start} API_KEY  $ fnox get API_KEY",
        f"{MARKS.ok} DB_KEY   refreshed  TIME",
        f"{MARKS.ok} API_KEY  refreshed  TIME",
        f"{MARKS.skip} TYPED    {NOT_STORED_ROW}",
        f"  {MARKS.gutter} Run `bake secret set TYPED` to save a value.",
        "",
        f"{MARKS.ok} refresh  2 refreshed, 1 not refreshed  TIME",
    ]


def test_a_mixed_refresh_gives_each_advice_once_and_the_commands_last() -> None:
    names = ("BAD_ONE", "API_KEY", "BAD_TWO")
    result = _refresh(_book(*map(FnoxFetchFn, names), NullFetchFn("TYPED")))
    lines = _lines(result.stderr)

    assert (result.exit_code, result.stdout) == (1, "")
    for key in ("BAD_ONE", "BAD_TWO"):
        assert lines.count(f"{MARKS.fail} {key}  failed  TIME") == 1
    first, second = (
        lines.index(f"{MARKS.fail} {key}  failed  TIME") for key in ("BAD_ONE", "BAD_TWO")
    )
    assert lines[first + 1].startswith(f"  {MARKS.gutter} ")
    assert lines[second + 1] == lines[first + 1]
    advice = lines[first + 2 : lines.index(f"{MARKS.ok} API_KEY  refreshed  TIME")]
    assert advice
    assert all(lines.count(line) == 1 for line in advice)
    assert lines[second + 2].startswith(MARKS.skip)
    assert lines[-6:] == [
        "",
        f"{MARKS.fail} refresh  1 refreshed, 1 not refreshed, 2 failed  TIME",
        "",
        "To see why, run:",
        "fnox --if-missing error get BAD_ONE >/dev/null",
        "fnox --if-missing error get BAD_TWO >/dev/null",
    ]
    assert result.stderr.count("To see why") == 1
    assert "failed: " not in result.stderr
    assert "Error" not in result.stderr


def test_refresh_of_one_key_prints_its_row_and_no_total() -> None:
    result = _refresh(_book(FnoxFetchFn("API_KEY")), "API_KEY")

    assert (result.exit_code, result.stdout) == (0, "")
    assert _lines(result.stderr) == [
        f"{MARKS.start} API_KEY  $ fnox get API_KEY",
        f"{MARKS.ok} API_KEY  refreshed  TIME",
    ]


def test_refresh_of_one_declined_key_fails() -> None:
    result = _refresh(_book(NullFetchFn("TYPED")), "TYPED")

    assert (result.exit_code, result.stdout) == (1, "")
    assert _lines(result.stderr) == [
        f"{MARKS.fail} TYPED  not refreshed",
        f"  {MARKS.gutter} nothing was fetched.",
        f"  {MARKS.gutter} Run `bake secret set TYPED` to save a value.",
    ]


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_bare_refresh_without_tracked_keys_says_so(dry_run: bool) -> None:
    result = _refresh(_book(), dry_run=dry_run)

    assert result.exit_code == 0
    assert (result.stdout if dry_run else result.stderr) == "No tracked secrets.\n"


def test_a_dry_run_of_only_typed_keys_says_nothing_would_happen() -> None:
    result = _refresh(_book(NullFetchFn("TYPED")), dry_run=True)

    assert result.exit_code == 0
    assert _lines(result.stdout) == ["", f"{MARKS.skip} refresh  1 not refreshed"]
    assert _lines(result.stderr)[0] == f"{MARKS.skip} TYPED  {NOT_STORED_ROW}"


def test_a_dry_run_that_fails_puts_every_row_on_stderr() -> None:
    class Unreachable(CallableFetchFn[str | None]):
        def check_fetch(self) -> None:
            checks.append(self.key)
            raise SecretError("the source is offline")

    checks: list[str] = []
    book = _book(FnoxFetchFn("API_KEY"), Unreachable("OFFLINE", fetch=lambda: VALUE))
    result = _refresh(book, dry_run=True)

    assert (result.exit_code, result.stdout) == (1, "")
    assert checks == ["OFFLINE"]
    assert _lines(result.stderr) == [
        f"{MARKS.start} API_KEY  would refresh in {STORE}",
        f"{MARKS.fail} OFFLINE  failed",
        f"  {MARKS.gutter} the source is offline",
        "",
        f"{MARKS.fail} refresh  would refresh 1, 1 failed  TIME",
    ]
    assert "$ fnox get" not in result.stderr
    dry = _refresh(book, "OFFLINE", dry_run=True)
    real = _refresh(book, "OFFLINE")
    assert (dry.exit_code, dry.stdout, dry.stderr) == (real.exit_code, real.stdout, real.stderr)


def test_only_a_value_that_is_there_counts_as_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    book = _book(*map(NullFetchFn, ("EMPTY", "LOCKED", "STORED")))
    for key in ("LOCKED", "STORED"):
        KeyringCache(key, NullFetchFn[str | None](key), namespace="bakebook", cached_type=str).set(
            VALUE
        )
    read = keyring.get_password

    def get_password(service: str, name: str) -> str | None:
        if name == "LOCKED":
            raise KeyringError("the keyring is locked")
        return read(service, name)

    monkeypatch.setattr(keyring, "get_password", get_password)

    result = _refresh(book)

    assert result.exit_code == 0
    assert _lines(result.stderr) == [
        f"{MARKS.skip} EMPTY   {NOT_STORED_ROW}",
        f"  {MARKS.gutter} Run `bake secret set EMPTY` to save a value.",
        f"{MARKS.warn} LOCKED  not refreshed",
        f"  {MARKS.gutter} The store cannot be read. KeyringCache: the keyring is locked",
        f"{MARKS.warn} STORED  {KEPT_ROW}",
        "",
        f"{MARKS.skip} refresh  1 kept, 2 not refreshed  TIME",
    ]


def test_in_github_actions_an_annotation_replaces_the_row_of_a_kept_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    result = _refresh(_book(NullFetchFn("TYPED")))

    assert result.exit_code == 0
    hint = "Run `bake secret set TYPED` to save a value."
    assert f"::warning::TYPED: {NOT_STORED_ROW}%0A{hint}\n" in strip_ansi(result.stderr)
    assert f"{MARKS.skip} TYPED" not in strip_ansi(result.stderr)
    assert "kept" not in result.stderr


def test_in_github_actions_an_annotation_says_a_stored_value_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    book = _book(NullFetchFn("TYPED"))
    book.vault().set("TYPED", VALUE)

    # not `_refresh`: GitHub's mask command holds the value
    result = invoke_in_bake(book, ["secret", "refresh"], obj=context().obj)

    assert f"::warning::TYPED: {KEPT_ROW}\n" in strip_ansi(result.stderr)


def test_colour_marks_how_each_key_went(monkeypatch: pytest.MonkeyPatch) -> None:
    shown, terminal = record_terminal(coloured=True)
    monkeypatch.setattr(console, "err", terminal)

    book = _book(FnoxFetchFn("API_KEY"), NullFetchFn("TYPED"), FnoxFetchFn("BAD"))
    book.vault().set("TYPED", VALUE)
    _refresh(book)

    output = shown.getvalue()
    assert f"\x1b[32m{MARKS.ok}\x1b[0m \x1b[1mAPI_KEY\x1b[0m  \x1b[2mrefreshed\x1b[0m" in output
    assert f"\x1b[33m{MARKS.warn}\x1b[0m \x1b[1mTYPED\x1b[0m    \x1b[33m{KEPT_ROW}\x1b[0m" in output
    assert f"\x1b[31m{MARKS.fail}\x1b[0m \x1b[1mBAD\x1b[0m      \x1b[31mfailed\x1b[0m" in output
    assert "\nfnox --if-missing error get BAD >/dev/null\n" in output
    assert VALUE not in output
    assert FNOX_TEXT not in output


def test_the_spinner_line_turns_into_the_result_row(monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _live_terminal(monkeypatch)

    _refresh(_book(FnoxFetchFn("API_KEY")), "API_KEY")

    output = shown.getvalue()
    assert any(f"{mark} API_KEY  $ fnox get API_KEY" in strip_ansi(output) for mark in SPINNER)
    left = "\n".join(_lines(output.rpartition(ERASE_LINE)[2]))
    assert left.strip() == f"{MARKS.ok} API_KEY  refreshed  TIME"


def test_no_spinner_is_live_while_a_fetch_function_may_ask(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = _live_terminal(monkeypatch)
    before_prompt: list[str] = []

    def ask(*_: object) -> str:
        before_prompt.append(strip_ansi(shown.getvalue()))
        return VALUE

    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", ask)
    monkeypatch.delenv("ASKED", raising=False)
    book = _book(UserInputFetchFn("ASKED"), CallableFetchFn("CUSTOM", fetch=ask))

    assert _refresh(book).exit_code == 0

    assert before_prompt[0] == ""
    assert before_prompt[1].endswith(f"{MARKS.start} CUSTOM\n")
    assert not any(mark in shown.getvalue() for mark in SPINNER)
    assert ERASE_LINE not in shown.getvalue()
    assert _lines(shown.getvalue())[0] == f"{MARKS.ok} ASKED   refreshed"
    assert VALUE not in shown.getvalue()


ASKING_KEYRING_APP = """
import getpass
import time

import keyring
import typer
from keyring.backend import KeyringBackend

from bake.cli.common.context import context
from bake.cli.common.debug_command import DebugCommandGroup
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import FnoxFetchFn, fnox


class AskingKeyring(KeyringBackend):
    priority = 1

    def get_password(self, service, username):
        getpass.getpass("Keyring password: ")

    def set_password(self, service, username, password):
        getpass.getpass("Keyring password: ")


class Book(SecretUtils):
    def get_secret_fetch_fns(self):
        return (FnoxFetchFn("API_KEY"),)


def fetch(key):
    time.sleep(0.3)
    return "fake-value-7f3a"


fnox.fetch_from_fnox = fetch
FnoxFetchFn.check_fetch = lambda _: None
keyring.set_keyring(AskingKeyring())
app = typer.Typer(cls=DebugCommandGroup)
app.add_typer(Book()._app)
app(["secret", "refresh", "API_KEY"], obj=context().obj)
"""


@pytest.mark.skipif(os.name != "posix", reason="PTY only on Unix")
@pytest.mark.slow
def test_the_spinner_never_draws_over_a_keyrings_question(tmp_path: Path) -> None:
    import pty

    question = b"Keyring password: "
    script = tmp_path / "asking_keyring_app.py"
    script.write_text(ASKING_KEYRING_APP, encoding="utf-8")
    env = {"HOME": str(tmp_path), "PATH": os.defpath, "TERM": "xterm", "PYTHONUTF8": "1"}
    ours, theirs = pty.openpty()
    with subprocess.Popen(
        [sys.executable, str(script)],
        stdin=theirs,
        stdout=theirs,
        stderr=theirs,
        cwd=tmp_path,
        env=env,
        start_new_session=True,
    ) as bake:
        os.close(theirs)
        shown: list[str] = []
        try:
            for _ in ("check the store", "save the value"):
                before_answer = read_terminal(ours, until=question)
                # several spinner frames long
                before_answer += read_terminal(ours, seconds=0.5)
                assert before_answer.endswith(question)
                shown.append(before_answer.decode())
                os.write(ours, b"fake-password\n")
            shown.append(read_terminal(ours).decode())
        finally:
            bake.kill()
            os.close(ours)

    before_fetch, during_fetch, after_fetch = shown
    assert not any(mark in before_fetch + after_fetch for mark in SPINNER)
    assert any(
        f"{mark} API_KEY  $ fnox get API_KEY" in strip_ansi(during_fetch) for mark in SPINNER
    )
    assert during_fetch.rpartition(ERASE_LINE)[2] == question.decode()
    assert _lines(after_fetch)[-1] == f"{MARKS.ok} API_KEY  refreshed  TIME"


def test_ctrl_c_at_a_keyrings_question_marks_every_key_interrupted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(keyring, "get_password", _raises(KeyboardInterrupt()))

    result = _refresh(_book(NullFetchFn("TYPED"), FnoxFetchFn("API_KEY"), FnoxFetchFn("DB_KEY")))

    assert result.exit_code == 130
    assert _lines(result.stderr) == [
        f"{MARKS.fail} TYPED    interrupted",
        f"{MARKS.fail} API_KEY  interrupted",
        f"{MARKS.fail} DB_KEY   interrupted",
        "",
        f"{MARKS.fail} refresh  3 interrupted, nothing saved  TIME",
    ]
    assert "$ fnox get" not in result.stderr


def _raises(error: BaseException) -> Callable[..., str]:
    def fetch(*_: object) -> str:
        raise error

    return fetch


def test_ctrl_c_at_the_prompt_of_one_key_leaves_an_interrupted_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ASKED", raising=False)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", _raises(KeyboardInterrupt()))

    result = _refresh(_book(UserInputFetchFn("ASKED")), "ASKED")

    assert result.exit_code == 130
    assert f"{MARKS.fail} ASKED  interrupted  TIME" in _lines(result.stderr)
    assert "refresh" not in result.stderr


def test_ctrl_c_after_a_fetch_without_a_value_says_nothing_was_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fetch_nothing() -> None:
        # the store is read next, to tell whether a value is kept
        monkeypatch.setattr(keyring, "get_password", _raises(KeyboardInterrupt()))

    result = _refresh(_book(CallableFetchFn("EMPTY", fetch=fetch_nothing)))

    assert result.exit_code == 130
    assert _lines(result.stderr)[-1] == (
        f"{MARKS.fail} refresh  1 interrupted, nothing saved  TIME"
    )


class _LockedCache(KeyringCache[str | None]):
    def set(self, value: str | None) -> None:
        _ = value
        raise SecretError("locked")


class _TwoStoresBook(_Book):
    def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
        return RefreshableCacheRegistry(backends=[KeyringCache, _LockedCache])


def test_ctrl_c_after_a_save_that_failed_in_one_store_does_not_say_nothing_saved() -> None:
    book = _TwoStoresBook()
    book._fetch_fns = (
        CallableFetchFn("HALF", fetch=lambda: VALUE),
        CallableFetchFn("LATER", fetch=_raises(KeyboardInterrupt())),
    )

    result = _refresh(book)

    assert result.exit_code == 130
    assert _lines(result.stderr)[-1] == f"{MARKS.fail} refresh  1 failed, 1 interrupted  TIME"


def test_ctrl_c_during_fnox_leaves_an_interrupted_row_and_no_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = _live_terminal(monkeypatch)
    monkeypatch.setattr(
        "bakelib.refreshable_cache.fnox.fetch_from_fnox", _raises(KeyboardInterrupt())
    )

    result = _refresh(_book(FnoxFetchFn("API_KEY")), "API_KEY")

    assert result.exit_code == 130
    left = strip_ansi(shown.getvalue().rpartition(ERASE_LINE)[2])
    assert f"{MARKS.fail} API_KEY  interrupted" in left
    assert "refresh" not in left


def test_a_python_caller_catches_a_secret_error() -> None:
    book = _book(FnoxFetchFn("API_KEY"), FnoxFetchFn("BAD"), NullFetchFn("TYPED"))

    with context(), pytest.raises(SecretError, match="Could not refresh 1 of 3 secrets") as every:
        book.secret_refresh()
    with context(), pytest.raises(SecretError, match="fnox get BAD failed") as one:
        book.secret_refresh("BAD")
    with context(), pytest.raises(SecretError, match="'TYPED' not refreshed") as declined:
        book.secret_refresh("TYPED")

    assert all(raised.value.already_shown for raised in (every, one, declined))


def test_different_errors_in_the_same_words_each_show_under_their_key() -> None:
    result = _refresh(
        _book(
            CallableFetchFn("ONE", fetch=_raises(SecretError("the vault is sealed"))),
            CallableFetchFn("TWO", fetch=_raises(FileNotFoundError("the vault is sealed"))),
            CallableFetchFn("THREE", fetch=_raises(SecretError("the vault is sealed"))),
            CallableFetchFn("FOUR", fetch=_raises(FileNotFoundError("another text"))),
        )
    )

    lines = _lines(result.stderr)
    reasons = {
        name: lines[lines.index(f"{MARKS.fail} {name.ljust(5)}  failed  TIME") + 1].split(
            maxsplit=1
        )[1]
        for name in ("ONE", "TWO", "THREE", "FOUR")
    }
    assert reasons == {
        "ONE": "the vault is sealed",
        "TWO": "FileNotFoundError",
        "THREE": "the vault is sealed",
        "FOUR": "FileNotFoundError",
    }


@pytest.mark.parametrize("args", [(), ("BLANK",)], ids=["bare", "one-key"])
@pytest.mark.parametrize("text", ["", " \n"], ids=["empty", "blank"])
def test_a_failed_key_whose_error_has_no_text_shows_the_errors_type(
    text: str, args: tuple[str, ...]
) -> None:
    book = _book(CallableFetchFn("BLANK", fetch=_raises(SecretError(text))))

    assert _lines(_refresh(book, *args).stderr)[1:3] == [
        f"{MARKS.fail} BLANK  failed  TIME",
        f"  {MARKS.gutter} SecretError",
    ]


def test_a_key_that_fails_before_its_fetch_shows_no_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FnoxFetchFn, "check_fetch", _raises(SecretError("fnox is not installed")))

    result = _refresh(_book(FnoxFetchFn("API_KEY")), "API_KEY")

    assert result.exit_code == 1
    assert _lines(result.stderr)[0] == f"{MARKS.fail} API_KEY  failed"


def test_a_dry_run_that_fails_on_a_fnox_key_prints_no_start_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_: object) -> None:
        raise SecretError("a config file is broken")

    monkeypatch.setattr(FnoxFetchFn, "check_fetch", refuse)
    result = _refresh(_book(FnoxFetchFn("API_KEY")), dry_run=True)

    assert (result.exit_code, result.stdout) == (1, "")
    assert _lines(result.stderr)[0] == f"{MARKS.fail} API_KEY  failed"
    assert MARKS.start not in result.stderr
    assert "$ fnox get" not in result.stderr


NOTHING_USABLE = {
    "no-value": ("", "fnox has no value for 'API_KEY'. Check its entry in fnox.toml."),
    "empty-value": (
        "\n",
        "Secret 'API_KEY' is empty in the remote or, with fnox, in its `default` in fnox.toml. "
        "Give it a value there, then run the same command again.",
    ),
}
nothing_usable = pytest.mark.parametrize(
    ("answer", "cause"), NOTHING_USABLE.values(), ids=NOTHING_USABLE
)
STAYS = "The saved copy stays in use"
UNCHANGED = "Any saved copy is unchanged."
DROP = "To drop it now, run `bake secret del API_KEY`."


@nothing_usable
def test_refresh_of_an_empty_answer_fails_names_it_and_keeps_the_saved_copy(
    answer: str, cause: str, fnox: FakeFnox
) -> None:
    book = _book(FnoxFetchFn("API_KEY"))
    book.vault().set("API_KEY", "fake-old")
    fnox.remote["API_KEY"] = answer

    result = _refresh(book, "API_KEY")

    output = flat(strip_ansi(result.stderr))
    assert result.exit_code == 1
    assert "nothing was fetched, so any saved copy is kept." in output
    assert cause in output
    assert (f"{STAYS}. {DROP}" in output) == (answer == "\n")
    assert book.get_secret("API_KEY") == "fake-old"


@nothing_usable
@pytest.mark.parametrize("mode", ["persistent", "memory"])
def test_a_bare_refresh_names_the_cause_of_an_empty_answer(
    mode: str, answer: str, cause: str, fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BAKE_SECRET_CACHE_MODE", mode)
    fnox.remote["API_KEY"] = answer

    result = _refresh(_book(FnoxFetchFn("API_KEY")))

    output = flat(strip_ansi(result.stderr))
    assert result.exit_code == 0
    assert f"API_KEY {NOT_STORED_ROW}" in output
    assert cause in output
    assert "bake secret set" not in output


def test_a_bare_refresh_keeps_the_saved_copy_of_an_empty_value_and_says_why(
    fnox: FakeFnox,
) -> None:
    book = _book(FnoxFetchFn("API_KEY"))
    book.vault().set("API_KEY", "fake-old")
    fnox.remote["API_KEY"] = "\n"

    result = _refresh(book)

    assert result.exit_code == 0
    output = flat(strip_ansi(result.stderr))
    assert f"API_KEY {KEPT_ROW}" in output
    assert NOTHING_USABLE["empty-value"][1] in output
    assert DROP in output


def _book_with_lifetime(seconds: float, *fetch_fns: FetchFn[str | None]) -> _Book:
    class WithLifetime(_Book):
        def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
            registry = super()._build_registry()
            registry.ttl = seconds
            return registry

    book = WithLifetime()
    book._fetch_fns = fetch_fns
    return book


@pytest.mark.parametrize("args", [(), ("API_KEY",)], ids=["bare", "one-key"])
@pytest.mark.parametrize("expired", [False, True])
def test_a_copy_with_a_lifetime_is_in_use_only_until_it_expires(
    expired: bool, args: tuple[str, ...], fnox: FakeFnox
) -> None:
    book = _book_with_lifetime(-1 if expired else 3600, FnoxFetchFn("API_KEY"))
    book.vault().set("API_KEY", "fake-old")
    fnox.remote["API_KEY"] = "\n"

    output = flat(strip_ansi(_refresh(book, *args).stderr))

    gone = "The saved copy of 'API_KEY' has expired and is no longer used."
    assert (f"{STAYS} until it expires. {DROP}" in output) == (not expired)
    assert (STAYS in output) == (not expired)
    assert (gone in output) == expired
    assert ("kept" in output) == (not expired)
    assert "nothing saved" not in output
    assert NOTHING_USABLE["empty-value"][1] in output


def test_a_bare_refresh_counts_a_key_with_an_expired_copy_as_not_refreshed() -> None:
    book = _book_with_lifetime(-1, NullFetchFn("TYPED"))
    book.vault().set("TYPED", "fake-old")

    result = _refresh(book)

    assert result.exit_code == 0
    assert _lines(result.stderr) == [
        f"{MARKS.warn} TYPED  not refreshed",
        f"  {MARKS.gutter} The saved copy of 'TYPED' has expired and is no longer used.",
        "",
        f"{MARKS.skip} refresh  1 not refreshed  TIME",
    ]


def _raise_value_error() -> str:
    raise ValueError(VALUE)


FAILING = {
    "fnox-error": FnoxFetchFn("BAD_KEY"),
    "foreign-error": CallableFetchFn[str | None]("BAD_KEY", fetch=_raise_value_error),
}


@pytest.mark.parametrize("args", [(), ("BAD_KEY",)], ids=["bare", "one-key"])
@pytest.mark.parametrize("fetch_fn", FAILING.values(), ids=FAILING)
@pytest.mark.parametrize("lifetime", [None, 3600, -1], ids=["no-lifetime", "in-use", "expired"])
@pytest.mark.parametrize("mode", ["persistent", "memory"])
def test_a_failed_fetch_leaves_any_saved_copy_and_reads_no_store_after_it(
    mode: str,
    lifetime: float | None,
    fetch_fn: FetchFn[str | None],
    args: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetch_fns = (fetch_fn, FnoxFetchFn("BAD_TOO"))
    book = _book(*fetch_fns) if lifetime is None else _book_with_lifetime(lifetime, *fetch_fns)
    book.vault().set("BAD_KEY", "fake-old")
    saved = keyring.get_password("bakebook", "BAD_KEY")
    MemoryCache._storage.clear()
    monkeypatch.setenv("BAKE_SECRET_CACHE_MODE", mode)
    book = _book(*fetch_fns) if lifetime is None else _book_with_lifetime(lifetime, *fetch_fns)
    events: list[str] = []
    read, only_fetch = keyring.get_password, RefreshableCache._only_fetch

    def record_read(namespace: str, key: str) -> str | None:
        events.append("read")
        return read(namespace, key)

    def record_fetch(
        cache: RefreshableCache[str | None], fetch: Callable[[], str | None]
    ) -> str | None:
        events.append("fetch")
        return only_fetch(cache, fetch)

    with monkeypatch.context() as recorded:
        recorded.setattr(keyring, "get_password", record_read)
        recorded.setattr(RefreshableCache, "_only_fetch", record_fetch)
        result = _refresh(book, *args)

    output = flat(strip_ansi(result.stderr))
    assert result.exit_code == 1
    assert events[-1] == "fetch"
    assert f"{MARKS.fail} BAD_KEY failed" in output
    assert output.count(UNCHANGED) == 1
    assert STAYS not in output
    assert saved is not None
    assert keyring.get_password("bakebook", "BAD_KEY") == saved


def test_a_failed_prompt_says_any_saved_copy_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: str) -> str:
        raise SecretError("fake-refusal")

    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", refuse)

    result = _refresh(_book(UserInputFetchFn("TYPED")), "TYPED")

    assert _lines(result.stderr) == [
        f"{MARKS.fail} TYPED  failed",
        f"  {MARKS.gutter} fake-refusal",
        f"  {MARKS.gutter} {UNCHANGED}",
    ]


def test_a_failed_save_does_not_say_any_saved_copy_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    book = _book(FnoxFetchFn("API_KEY"))
    book.vault().set("API_KEY", "fake-old")

    def refuse(*_: str) -> None:
        raise KeyringError("fake-refusal")

    monkeypatch.setattr(keyring, "set_password", refuse)

    result = _refresh(book, "API_KEY")

    assert result.exit_code == 1
    assert "fake-refusal" in result.stderr
    assert UNCHANGED not in result.stderr


@nothing_usable
@pytest.mark.parametrize("args", [(), ("URL",)], ids=["bare", "one-key"])
def test_refresh_names_the_key_with_no_value_that_a_fetch_function_reads(
    args: tuple[str, ...], answer: str, cause: str, fnox: FakeFnox
) -> None:
    class Nested(_Book):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            url = CallableFetchFn[str | None]("URL", fetch=lambda: self.get_secret("API_KEY"))
            return (FnoxFetchFn("API_KEY"), url)

    fnox.remote["API_KEY"] = answer
    book = Nested()
    book.vault().set("URL", "fake-old")

    result = _refresh(book, *args)

    output = flat(strip_ansi(result.stderr))
    assert result.exit_code == 1
    assert f"{MARKS.fail} URL failed" in output
    assert cause in output
    assert UNCHANGED in output
    assert "'URL'" not in output


@pytest.mark.parametrize(
    ("args", "if_empty"),
    [((), "skip"), (("ONE",), "stop, nothing is saved")],
    ids=["several-keys", "one-key"],
)
def test_the_prompt_says_nothing_is_saved_only_when_no_other_key_follows(
    args: tuple[str, ...], if_empty: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def ask(_key: str, text: str) -> str:
        asked.append(text)
        return VALUE

    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", ask)
    book = _book(UserInputFetchFn("ONE"), UserInputFetchFn("TWO"))

    assert _refresh(book, *args).exit_code == 0

    keys = args or ("ONE", "TWO")
    assert asked == [f"Paste your {key} (empty to {if_empty})" for key in keys]
    assert all(book.vault().has_value(key) for key in keys)


def test_a_field_a_subclass_adds_to_the_prompt_takes_its_place_by_position() -> None:
    @dataclass(frozen=True)
    class Prompt(UserInputFetchFn):
        team: str = ""

    prompt = Prompt("KEY", "label", "platform")

    assert (prompt.team, prompt.can_skip) == ("platform", False)
