import io

import pytest
from rich.console import Console
from rich.text import Text

from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import (
    UNICODE_MARKS,
    RowName,
    format_duration,
    gutter_block,
    print_lines,
    result_line,
    start_line,
)


def printed(*, terminal: bool, interactive: bool | None = None) -> list[str]:
    file = io.StringIO()
    console = Console(
        file=file,
        width=30,
        force_terminal=terminal,
        force_interactive=interactive,
        no_color=True,
    )
    print_lines(console, gutter_block(["abc " * 20, "short"], marks=UNICODE_MARKS))
    return file.getvalue().splitlines()


def test_long_gutter_line_wraps_under_a_repeated_gutter_on_a_terminal() -> None:
    lines = printed(terminal=True, interactive=True)

    assert len(lines) > 2
    assert all(line.startswith("  │ ") and len(line) <= 30 for line in lines)
    assert lines[-1] == "  │ short"


def test_long_gutter_line_goes_out_whole_when_piped() -> None:
    assert printed(terminal=False) == ["  │ " + "abc " * 20, "  │ short"]


def test_long_gutter_line_goes_out_whole_on_a_forced_terminal_that_is_not_interactive() -> None:
    # GitHub Actions forces a terminal for colour, but its log is not interactive.
    assert printed(terminal=True, interactive=False) == ["  │ " + "abc " * 20, "  │ short"]


@pytest.mark.parametrize(
    ("seconds", "expected"), [(0.04, "0.0s"), (59.94, "59.9s"), (60, "1m00s"), (125.7, "2m05s")]
)
def test_format_duration_switches_to_minutes_at_one_minute(seconds: float, expected: str) -> None:
    assert format_duration(seconds) == expected


def test_workflow_commands_leave_the_gutter_whole_so_github_reads_them() -> None:
    file = io.StringIO()
    console = Console(file=file, width=30, force_terminal=True, force_interactive=False)
    long_error = "::error file=a.py,line=3::" + "x" * 40
    lines = [long_error, "\x1b[33m::warning::w\x1b[0m", "::add-mask::secret", "plain"]
    print_lines(console, gutter_block(lines, marks=UNICODE_MARKS))
    assert strip_ansi(file.getvalue()).splitlines() == [
        long_error,
        "::warning::w",
        "::add-mask::secret",
        "  │ plain",
    ]


def test_a_group_stays_in_the_gutter_as_the_outer_group_is_open() -> None:
    file = io.StringIO()
    console = Console(file=file, width=30, force_terminal=False)
    print_lines(console, gutter_block(["::group::inner", "::endgroup::"], marks=UNICODE_MARKS))
    assert file.getvalue().splitlines() == ["  │ ::group::inner", "  │ ::endgroup::"]


def _styles(line: Text) -> dict[str, str]:
    return {line.plain[span.start : span.end]: str(span.style) for span in line.spans}


def test_a_context_row_shows_its_verb_in_blue_and_its_name_bold() -> None:
    name = RowName("open", "warm-marker")

    for line in (start_line(name, None), result_line(name, 0, 0.1)):
        assert "open warm-marker" in line.plain
        assert _styles(line)["open"] == "blue"
        assert _styles(line)[" warm-marker"] == "bold"


def test_a_step_row_named_like_a_context_row_stays_bold() -> None:
    line = result_line("open warm-marker", 0, 0.1)

    assert _styles(line)["open warm-marker"] == "bold"
