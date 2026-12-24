import subprocess
from dataclasses import dataclass

import pytest

from bake import command
from bake._typer_compat import ClickException
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import (
    FetchDeclinedError,
    FetchFn,
    FnoxFetchFn,
    SecretError,
    UserInputFetchFn,
)
from bakelib.refreshable_cache.registry import KeysFailedError
from tests.utils.bake_group import invoke_in_bake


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
    result = invoke_in_bake(_Book(), args, obj=context().obj)
    output = strip_ansi(result.output)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Traceback" not in output
    if args in (["secret", "refresh", "REMOTE_KEY"], ["secret", "refresh", "TYPED_KEY"]):
        assert output.count(f"{MARKS.fail} {args[2]}") == 1
        assert "Error" not in output
    else:
        assert output.count("Error") == 1
    return output


COMMANDS = [["secret", "get"], ["secret", "refresh"], ["deploy"]]


def test_secret_errors_are_click_exceptions() -> None:
    assert issubclass(SecretError, ClickException)
    assert issubclass(FetchDeclinedError, SecretError)


def test_only_an_error_that_says_how_to_see_why_has_a_debug_command() -> None:
    error = SecretError("failed", hint="hint", how_to_see_why="Run this:\nfnox get K")

    assert error.debug_commands == error.without_hint().debug_commands == ("fnox get K",)
    assert str(error).splitlines()[-1] == "fnox get K"
    assert SecretError("failed", hint="hint").debug_commands == ()


def test_failed_keys_carry_each_distinct_debug_command_once() -> None:
    def failed(command: str) -> SecretError:
        return SecretError("failed", hint="hint", how_to_see_why=f"Run this:\n{command}")

    failures = {"A": failed("fnox get A"), "B": failed("fnox get B"), "C": failed("fnox get A")}
    error = KeysFailedError("Could not refresh 3 of 3 secrets.", failures)

    assert error.debug_commands == ("fnox get A", "fnox get B")
    assert error.without_hint().debug_commands == error.debug_commands
    assert set(error.debug_commands) < set(str(error).splitlines())


def test_each_failed_key_gives_its_own_reason_when_two_share_a_cause() -> None:
    cause = "store: locked"
    failures = {
        key: SecretError(f"Could not delete '{key}'. {cause}", store_causes=[cause])
        for key in ("A", "B")
    }

    assert str(KeysFailedError("Could not delete 2 of 2 secrets.", failures)).splitlines() == [
        "Could not delete 2 of 2 secrets.",
        f"A: Could not delete 'A'. {cause}",
        f"B: Could not delete 'B'. {cause}",
    ]


def test_a_store_cause_keeps_the_debug_commands_of_the_failed_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failed = SecretError("failed", how_to_see_why="Run this:\nfnox get A")
    book = _Book()
    monkeypatch.setattr(_Book, "_unreadable_store_causes", lambda *_: ["store: damaged"])

    error = book._with_store_cause(KeysFailedError("Could not refresh.", {"A": failed}), ["A"])

    assert "The store also failed: store: damaged" in str(error)
    assert "fnox get A" in str(error).splitlines()
    assert error.debug_commands == ("fnox get A",)


@pytest.mark.parametrize(
    ("key", "quoted"), [("REMOTE_KEY", "REMOTE_KEY"), ("my key; $(id)", "'my key; $(id)'")]
)
def test_the_debug_command_quotes_only_a_key_the_shell_would_split(
    monkeypatch: pytest.MonkeyPatch, key: str, quoted: str
) -> None:
    _fail_fnox(monkeypatch, _not_found("no entry"))

    with pytest.raises(SecretError) as failed:
        FnoxFetchFn(key=key)()

    (command,) = failed.value.debug_commands
    assert command.endswith(f"get {quoted} >/dev/null")


@pytest.mark.parametrize("args", COMMANDS)
def test_failed_fetch_shows_one_error_without_fnoxs_text(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    _fail_fnox(monkeypatch, _not_found("no entry fake-value"))
    output = _error_shown([*args, "REMOTE_KEY"])
    assert "the active fnox profile does not declare" in output
    assert ("fnox get REMOTE_KEY failed: " in output) is (args != ["secret", "refresh"])
    assert "fake-value" not in output


NOT_SET = "Secret 'TYPED_KEY' not set: no value given and none stored."


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (["secret", "get"], NOT_SET),
        (["secret", "refresh"], "TYPED_KEY  not refreshed"),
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

    result = invoke_in_bake(Book(), ["secret", "get", "BARE_KEY"], obj=context().obj)
    output = strip_ansi(result.output)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Secret not set: no value given and none stored." in output


@pytest.mark.parametrize("args", [*COMMANDS, ["secret", "del"]])
def test_untracked_key_shows_one_error_with_its_brackets(args: list[str]) -> None:
    output = _error_shown([*args, "a[/x]b"])
    assert "Secret key 'a[/x]b' not tracked." in output


@pytest.mark.parametrize("text", ["", " \n"])
def test_an_error_without_text_gives_its_type_as_the_reason(text: str) -> None:
    class VaultSealedError(SecretError):
        pass

    error = VaultSealedError(text, hint="Unseal it.")

    assert error.reason == "VaultSealedError"
    assert str(error) == "VaultSealedError\nUnseal it."


def test_advice_outlives_the_hint() -> None:
    error = SecretError("failed", advice="advice", hint="hint", how_to_see_why="Run this:\nls")

    assert str(error).splitlines() == ["failed", "advice", "hint", "Run this:", "ls"]
    assert str(error.without_hint()).splitlines() == ["failed", "advice", "Run this:", "ls"]
