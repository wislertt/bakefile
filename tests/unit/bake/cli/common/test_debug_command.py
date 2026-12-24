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


@pytest.fixture(params=[(False, "╭", "╰"), (True, "┌", "└")], ids=["rounded", "legacy-windows"])
def corners(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    legacy_windows, top, bottom = request.param
    monkeypatch.setattr("rich.console.detect_legacy_windows", lambda: legacy_windows)
    return top, bottom


def _fail(
    error: ClickException, monkeypatch: pytest.MonkeyPatch, markup_mode: MarkupMode = "rich"
) -> list[str]:
    monkeypatch.setattr("typer.rich_utils.MAX_WIDTH", 80)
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


def test_the_command_is_one_line_below_the_panel(
    corners: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    top, bottom = corners
    error = _error(COMMAND)

    *panel, command = _fail(error, monkeypatch)

    assert command == COMMAND
    assert panel[0].startswith(f"{top}─ Error")
    assert "To see why, run the command below." in panel[-2]
    assert panel[-1].startswith(bottom)
    assert "DEMO_SEED" not in "".join(panel)
    assert error.message == str(error) == f"{TOLD}\n{COMMAND}"


def test_a_command_that_github_would_run_is_marked_as_outside_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    *_, command = _fail(_error("::error::pwned"), monkeypatch)

    assert command == f"{MARKS.gutter} ::error::pwned"


def test_the_panel_cannot_act_as_a_github_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    error = DebugCommandError(f"##[error]pwned\n{COMMAND}")
    error.debug_commands = (COMMAND,)

    shown = "\n".join(_fail(error, monkeypatch))

    assert "## [error]pwned" in shown
    assert "##[" not in shown


def test_each_command_is_one_line_below_the_panel(
    corners: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, bottom = corners
    other = COMMAND.replace("DEMO_API_KEY", "DEMO_OTHER_KEY")
    message = f"A: {TOLD}\n{COMMAND}\nB: {TOLD}\n{other}\nC: {TOLD}\n{COMMAND}"
    error = DebugCommandError(message)
    error.debug_commands = (COMMAND, other)

    *panel, first, second = _fail(error, monkeypatch)

    assert [first, second] == [COMMAND, other]
    assert panel[-1].startswith(bottom)
    assert "DEMO_SEED" not in "".join(panel)
    assert all(f"{key}: fetch failed" in "".join(panel) for key in "ABC")
    assert error.format_message() == message


def test_an_error_without_a_command_is_unchanged(
    corners: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, bottom = corners
    shown = _fail(_error(), monkeypatch)

    assert shown == _fail(ClickException(TOLD), monkeypatch)
    assert shown[-1].startswith(bottom)


def test_without_a_panel_the_message_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _fail(_error(COMMAND), monkeypatch, markup_mode=None)

    assert shown == [*f"Error: {TOLD}".splitlines(), COMMAND]


def test_an_error_already_shown_only_sets_the_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    error = _error(COMMAND)
    error.already_shown = True

    assert _fail(error, monkeypatch) == []
