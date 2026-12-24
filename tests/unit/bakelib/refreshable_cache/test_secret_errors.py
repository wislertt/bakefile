import subprocess
from dataclasses import dataclass

import pytest
from typer.testing import CliRunner

from bake import command
from bake._typer_compat import ClickException
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    FetchDeclinedError,
    FetchFn,
    FnoxFetchFn,
    SecretError,
    UserInputFetchFn,
)

runner = CliRunner()


class _Book(SecretUtils):
    def get_secret_namespace(self) -> str:
        return "test-secret-errors"

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str], ...]:
        return (FnoxFetchFn(key="REMOTE_KEY"), UserInputFetchFn(key="TYPED_KEY"))

    @command()
    def deploy(self, key: str) -> None:
        self.get_secret(key)


def _fail_fnox(monkeypatch: pytest.MonkeyPatch, stderr: str) -> None:
    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(argv, 1, stdout="fake-value", stderr=stderr)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)


def _not_found(cause: str) -> str:
    code = "fnox::secret::not_found"
    return f"Error: {cause}\n    Diagnostic severity: error\ndiagnostic code: {code}\n"


def _error_shown(args: list[str]) -> str:
    result = runner.invoke(_Book()._app, args, obj=context().obj)
    output = strip_ansi(result.output)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Traceback" not in output
    assert output.count("Error") == 1
    return output


COMMANDS = [["secret", "get"], ["secret", "refresh"], ["deploy"]]


def test_secret_errors_are_click_exceptions() -> None:
    assert issubclass(SecretError, ClickException)
    assert issubclass(FetchDeclinedError, SecretError)


def test_only_an_error_that_says_how_to_see_why_has_a_debug_command() -> None:
    error = SecretError("failed", hint="hint", how_to_see_why="Run this:\nfnox get K")

    assert error.debug_command == error.without_hint().debug_command == "fnox get K"
    assert str(error).splitlines()[-1] == "fnox get K"
    assert SecretError("failed", hint="hint").debug_command is None


@pytest.mark.parametrize("args", COMMANDS)
def test_failed_fetch_shows_one_error_without_fnoxs_text(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    _fail_fnox(monkeypatch, _not_found("no entry fake-value"))
    output = _error_shown([*args, "REMOTE_KEY"])
    assert "fnox get REMOTE_KEY failed: the active fnox profile does not declare" in output
    assert "fake-value" not in output


NOT_SET = "Secret 'TYPED_KEY' not set: no value given and none stored."


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (["secret", "get"], NOT_SET),
        (["secret", "refresh"], "Secret 'TYPED_KEY' not refreshed: nothing was fetched"),
        (["deploy"], NOT_SET),
    ],
)
def test_declined_fetch_shows_one_error(
    monkeypatch: pytest.MonkeyPatch, args: list[str], error: str
) -> None:
    monkeypatch.delenv("TYPED_KEY", raising=False)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
    output = _error_shown([*args, "TYPED_KEY"])
    assert error in output


def test_declined_fetch_error_reads_the_same_everywhere() -> None:
    error = FetchDeclinedError("K")
    assert str(error) == "Secret 'K' not set: no value given and none stored."
    assert error.format_message() == str(error)
    assert error.key == "K"


def test_a_bare_declined_fetch_shows_one_error() -> None:
    @dataclass(frozen=True)
    class Declining(FetchFn[str]):
        def __call__(self) -> str:
            raise FetchDeclinedError

    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str], ...]:
            return (Declining("BARE_KEY"),)

    result = runner.invoke(Book()._app, ["secret", "get", "BARE_KEY"], obj=context().obj)
    output = strip_ansi(result.output)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Secret not set: no value given and none stored." in output


@pytest.mark.parametrize("args", [*COMMANDS, ["secret", "del"]])
def test_untracked_key_shows_one_error_with_its_brackets(args: list[str]) -> None:
    output = _error_shown([*args, "a[/x]b"])
    assert "Secret key 'a[/x]b' not tracked." in output
