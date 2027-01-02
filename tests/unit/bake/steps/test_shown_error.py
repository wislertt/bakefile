import threading

import pytest

from bake.cli.common.debug_command import DebugCommandError
from bake.steps.runner import _show_error
from bake.ui.look import MARKS, gutter_block
from bake.ui.run.open_step import OpenStep
from bake.ui.run.step import Window, _entered


@pytest.mark.parametrize("already_shown", [True, False])
def test_a_step_does_not_repeat_an_error_already_shown(
    already_shown: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    error = DebugCommandError("the vault is sealed")
    error.already_shown = already_shown

    _show_error(error)

    assert ("the vault is sealed" in capsys.readouterr().err) is not already_shown


@pytest.mark.parametrize("error", [ValueError("a\n::error::x"), DebugCommandError("a\n::error::x")])
def test_an_error_prints_behind_the_gutter(
    error: Exception, capsys: pytest.CaptureFixture[str]
) -> None:
    _show_error(error)

    lines = capsys.readouterr().err.splitlines()
    assert lines[-1] == f"  {MARKS.gutter} ::error::x"
    assert all(line.startswith(f"  {MARKS.gutter} ") for line in lines)


@pytest.mark.parametrize("line", ["::error::x", "\x1b[0m::error::x", ":\x1b[0m:error::x"])
def test_an_error_kept_in_a_step_window_is_no_command_when_the_step_shows_it(line: str) -> None:
    window = Window(None, 0, threading.Lock())
    with _entered(OpenStep(window), lambda _code, _row: None):
        _show_error(ValueError(f"a\n{line}"))

    shown = [*gutter_block(window.record)]
    assert shown[-1].plain == f"  {MARKS.gutter} {MARKS.gutter} ::error::x"
