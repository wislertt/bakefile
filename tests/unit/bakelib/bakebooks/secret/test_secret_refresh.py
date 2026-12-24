import io
import re
from collections.abc import Callable
from pathlib import Path

import pytest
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
    NullFetchFn,
    SecretError,
    UserInputFetchFn,
)
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import record_terminal
from tests.utils.fake_fnox import FakeFnox

VALUE = "fake-value-7f3a"
FNOX_TEXT = "fake-fnox-text-91bc"
STORE = "the system keyring on this machine"
KEPT_ROW = "kept, nothing fetched"
KEPT = "nothing was fetched, so any stored value is kept."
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
        f"{MARKS.ok} DB_KEY   refreshed  TIME",
        f"{MARKS.start} API_KEY  $ fnox get API_KEY",
        f"{MARKS.ok} API_KEY  refreshed  TIME",
        f"{MARKS.warn} TYPED    {KEPT_ROW}",
        f"  {MARKS.gutter} Run `bake secret set TYPED` to store a value.",
        "",
        f"{MARKS.ok} refresh  2 refreshed, 1 kept  TIME",
    ]


def test_a_mixed_refresh_gives_each_advice_once_and_the_commands_last() -> None:
    names = ("BAD_ONE", "API_KEY", "BAD_TWO")
    result = _refresh(_book(*map(FnoxFetchFn, names), NullFetchFn("TYPED")))
    lines = _lines(result.stderr)

    assert (result.exit_code, result.stdout) == (1, "")
    for key in ("BAD_ONE", "BAD_TWO"):
        assert lines.count(f"{MARKS.fail} {key}  failed") == 1
    details = [line for line in lines if line.startswith(f"  {MARKS.gutter} ")]
    assert details
    assert len(details) == len(set(details))
    second = lines.index(f"{MARKS.fail} BAD_TWO  failed")
    assert lines[second + 1] == f"  {MARKS.gutter} same cause as BAD_ONE"
    assert lines[second + 2].startswith(MARKS.warn)
    assert lines[-6:] == [
        "",
        f"{MARKS.fail} refresh  1 refreshed, 1 kept, 2 failed  TIME",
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
        f"  {MARKS.gutter} {KEPT}",
        f"  {MARKS.gutter} Run `bake secret set TYPED` to store a value.",
    ]


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_bare_refresh_without_tracked_keys_says_so(dry_run: bool) -> None:
    result = _refresh(_book(), dry_run=dry_run)

    assert result.exit_code == 0
    assert (result.stdout if dry_run else result.stderr) == "No tracked secrets.\n"


def test_a_dry_run_of_only_typed_keys_says_nothing_would_happen() -> None:
    result = _refresh(_book(NullFetchFn("TYPED")), dry_run=True)

    assert result.exit_code == 0
    assert _lines(result.stdout) == ["", f"{MARKS.skip} refresh  1 kept"]
    assert _lines(result.stderr)[0] == f"{MARKS.warn} TYPED  {KEPT_ROW}"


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
        f"{MARKS.start} OFFLINE",
        f"{MARKS.fail} OFFLINE  failed",
        f"  {MARKS.gutter} the source is offline",
        "",
        f"{MARKS.fail} refresh  would refresh 1, 1 failed  TIME",
    ]
    dry = _refresh(book, "OFFLINE", dry_run=True)
    real = _refresh(book, "OFFLINE")
    assert (dry.exit_code, dry.stdout, dry.stderr) == (real.exit_code, real.stdout, real.stderr)


def test_in_github_actions_an_annotation_replaces_the_row_of_a_kept_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    result = _refresh(_book(NullFetchFn("TYPED")))

    assert result.exit_code == 0
    assert f"::warning::Secret 'TYPED' not refreshed: {KEPT}" in strip_ansi(result.stderr)
    assert f"{MARKS.warn} TYPED" not in strip_ansi(result.stderr)


def test_colour_marks_how_each_key_went(monkeypatch: pytest.MonkeyPatch) -> None:
    shown, terminal = record_terminal(coloured=True)
    monkeypatch.setattr(console, "err", terminal)

    _refresh(_book(FnoxFetchFn("API_KEY"), NullFetchFn("TYPED"), FnoxFetchFn("BAD")))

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


def _raises(error: BaseException) -> Callable[..., str]:
    def fetch(*_: object) -> str:
        raise error

    return fetch


def test_ctrl_c_during_fnox_leaves_an_interrupted_row_and_no_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = _live_terminal(monkeypatch)
    monkeypatch.setattr(
        "bakelib.refreshable_cache.fnox.fetch_from_fnox", _raises(KeyboardInterrupt())
    )

    result = _refresh(_book(FnoxFetchFn("API_KEY"), FnoxFetchFn("DB_KEY")))

    assert result.exit_code == 130
    left = strip_ansi(shown.getvalue().rpartition(ERASE_LINE)[2])
    assert f"{MARKS.fail} API_KEY  interrupted" in left
    assert "DB_KEY" not in left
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


def test_a_failure_with_only_a_shared_reason_names_the_key_that_told_it() -> None:
    sealed = _raises(SecretError("the vault is sealed"))
    names = ("ONE", "TWO", "THREE")
    result = _refresh(_book(*(CallableFetchFn(name, fetch=sealed) for name in names)))

    lines = _lines(result.stderr)
    after = [lines[lines.index(f"{MARKS.fail} {name.ljust(5)}  failed") + 1] for name in names]
    assert after == [
        f"  {MARKS.gutter} the vault is sealed",
        f"  {MARKS.gutter} same cause as ONE",
        f"  {MARKS.gutter} same cause as ONE",
    ]
