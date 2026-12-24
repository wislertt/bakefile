import pytest

from bake.cli.common.debug_command import DebugCommandError
from bake.steps.runner import _show_error


@pytest.mark.parametrize("already_shown", [True, False])
def test_a_step_does_not_repeat_an_error_already_shown(
    already_shown: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    error = DebugCommandError("the vault is sealed")
    error.already_shown = already_shown

    _show_error(error)

    assert ("the vault is sealed" in capsys.readouterr().err) is not already_shown
