import pytest
import typer
from typer.testing import CliRunner

from bake._typer_compat import ClickException, MarkupMode
from bake.cli.common.debug_command import DebugCommandError, DebugCommandGroup
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings

COMMAND = (
    'DEMO_SEED="$(env -u OTHER_SEED bake secret get DEMO_SEED)" '
    "fnox --profile [bold] get DEMO_API_KEY >/dev/null"
)
TOLD = "fetch failed\nTo see why, run the command below."


def _fail(
    error: ClickException, monkeypatch: pytest.MonkeyPatch, markup_mode: MarkupMode = "rich"
) -> list[str]:
    monkeypatch.setattr("bake.ui.console.err._width", 80)
    app = typer.Typer(cls=DebugCommandGroup, rich_markup_mode=markup_mode)
    group = typer.Typer()
    app.callback()(lambda: None)
    app.add_typer(group, name="secret")

    @group.command()
    def get() -> None:
        raise error

    result = CliRunner().invoke(app, ["secret", "get"])

    assert result.exit_code == error.exit_code
    assert result.stdout == ""
    return strip_ansi(result.stderr).splitlines()


def _error(*commands: str) -> DebugCommandError:
    error = DebugCommandError("\n".join([TOLD, *commands]))
    error.debug_commands = commands
    return error


@pytest.mark.parametrize("markup_mode", ["rich", None])
def test_the_command_is_one_line_below_the_error(
    monkeypatch: pytest.MonkeyPatch, markup_mode: MarkupMode
) -> None:
    error = _error(COMMAND)

    shown = _fail(error, monkeypatch, markup_mode)

    assert shown == [f"{MARKS.fail} fetch failed", "To see why, run the command below.", COMMAND]
    assert error.message == str(error) == f"{TOLD}\n{COMMAND}"


def test_a_command_that_github_would_run_is_marked_as_outside_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    *_, command = _fail(_error("::error::pwned"), monkeypatch)

    assert command == f"{MARKS.gutter} ::error::pwned"


def test_the_error_cannot_act_as_a_github_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    error = DebugCommandError(f"failed\n##[error]pwned\n{COMMAND}")
    error.debug_commands = (COMMAND,)

    # one annotation: GitHub reads no command inside another
    assert _fail(error, monkeypatch) == ["::error::failed%0A##[error]pwned", COMMAND]


def test_each_command_is_one_line_below_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    other = COMMAND.replace("DEMO_API_KEY", "DEMO_OTHER_KEY")
    message = f"A: {TOLD}\n{COMMAND}\nB: {TOLD}\n{other}\nC: {TOLD}\n{COMMAND}"
    error = DebugCommandError(message)
    error.debug_commands = (COMMAND, other)

    *told, first, second = _fail(error, monkeypatch)

    assert [first, second] == [COMMAND, other]
    assert "DEMO_SEED" not in "".join(told)
    assert all(f"{key}: fetch failed" in "".join(told) for key in "ABC")
    assert error.format_message() == message


def test_an_error_without_a_command_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _fail(_error(), monkeypatch)

    assert shown == _fail(ClickException(TOLD), monkeypatch)


def test_an_error_already_shown_only_sets_the_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    error = _error(COMMAND)
    error.already_shown = True

    assert _fail(error, monkeypatch) == []
