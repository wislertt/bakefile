import io

from rich.console import Console

from bake.ui.look import UNICODE_MARKS, gutter_block, print_lines


def printed(*, terminal: bool) -> list[str]:
    file = io.StringIO()
    console = Console(file=file, width=30, force_terminal=terminal, no_color=True)
    print_lines(console, gutter_block(["abc " * 20, "short"], marks=UNICODE_MARKS))
    return file.getvalue().splitlines()


def test_long_gutter_line_wraps_under_a_repeated_gutter_on_a_terminal() -> None:
    lines = printed(terminal=True)

    assert len(lines) > 2
    assert all(line.startswith("  │ ") and len(line) <= 30 for line in lines)
    assert lines[-1] == "  │ short"


def test_long_gutter_line_goes_out_whole_when_piped() -> None:
    assert printed(terminal=False) == ["  │ " + "abc " * 20, "  │ short"]
