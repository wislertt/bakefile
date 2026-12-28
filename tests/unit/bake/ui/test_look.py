import io

import pytest
from rich.console import Console
from rich.text import Text

from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import (
    MARKS,
    UNICODE_MARKS,
    GutterLine,
    RowName,
    defuse_commands,
    format_duration,
    gutter_block,
    print_lines,
    result_line,
    start_line,
    total_line,
    whole_line,
)
from bake.utils.settings import bake_settings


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


def test_of_the_workflow_commands_only_a_mask_leaves_the_gutter() -> None:
    file = io.StringIO()
    console = Console(file=file, width=30, force_terminal=True, force_interactive=False)
    long_error = "::error file=a.py,line=3::" + "x" * 40
    lines = [long_error, "\x1b[33m::warning::w\x1b[0m", "::add-mask::secret", "plain"]
    print_lines(console, gutter_block(lines, marks=UNICODE_MARKS))
    assert strip_ansi(file.getvalue()).splitlines() == [
        f"  │ {long_error}",
        "  │ ::warning::w",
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


@pytest.mark.parametrize(
    ("line", "plain", "styles"),
    [
        (
            result_line("KEY", state="cached", note="fetched", name_width=5),
            f"{MARKS.ok} KEY    cached  fetched",
            {MARKS.ok: "green", "cached": "green", "fetched": "dim"},
        ),
        (
            result_line("KEY", status="skipped", state="not set", note="typed"),
            f"{MARKS.skip} KEY  not set  typed",
            {MARKS.skip: "dim", "not set": "dim", "typed": "dim"},
        ),
        (
            result_line("KEY", 1, state="failed", note="fetched"),
            f"{MARKS.fail} KEY  failed  fetched",
            {MARKS.fail: "red", "failed": "red", "fetched": "dim"},
        ),
        (
            result_line("KEY", note="refreshed"),
            f"{MARKS.ok} KEY  refreshed",
            {MARKS.ok: "green", "refreshed": "dim"},
        ),
        (
            result_line("KEY", status="warned", note="expires tomorrow"),
            f"{MARKS.warn} KEY  expires tomorrow",
            {MARKS.warn: "yellow", "expires tomorrow": "yellow"},
        ),
        (
            result_line("refresh", 1, state="1 failed", name_width=9),
            f"{MARKS.fail} refresh    1 failed",
            {MARKS.fail: "red", "1 failed": "red"},
        ),
        (
            result_line("del", note="all deleted", note_style=""),
            f"{MARKS.ok} del  all deleted",
            {MARKS.ok: "green"},
        ),
        (
            total_line("refresh", "1 kept, 1 failed", 1, 0.7),
            f"{MARKS.fail} refresh  1 kept, 1 failed  0.7s",
            {MARKS.fail: "red", "  0.7s": "dim"},
        ),
        (
            total_line("", "2 passed", 0, 1.2),
            f"{MARKS.ok} 2 passed  1.2s",
            {MARKS.ok: "green", "  1.2s": "dim"},
        ),
        (result_line("KEY", name_width=9), f"{MARKS.ok} KEY", {MARKS.ok: "green"}),
        (
            result_line("ruff", 2, 0.4, status="warned", note="hidden", name_width=5),
            f"{MARKS.fail} ruff   exit 2  0.4s",
            {MARKS.fail: "red", "exit 2": "red", "0.4s": "dim"},
        ),
        (
            start_line("KEY", None, note="would save", name_width=5),
            f"{MARKS.start} KEY    would save",
            {MARKS.start: "blue", "  would save": "dim"},
        ),
    ],
)
def test_a_row_colours_its_mark_and_state_and_leaves_out_what_it_lacks(
    line: Text, plain: str, styles: dict[str, str]
) -> None:
    assert line.plain == plain
    shown = {text: style for text, style in _styles(line).items() if style != "bold"}
    assert {text: style for text, style in shown.items() if style} == styles


def _printed_plain(line: Text) -> list[str]:
    buf = io.StringIO()
    print_lines(Console(file=buf, width=80, no_color=True, color_system=None), [line])
    return buf.getvalue().splitlines()


@pytest.mark.parametrize("command", ["::error::x", "  ::error file=a::x", "::group::x"])
def test_a_later_line_of_a_row_is_no_live_command(command: str) -> None:
    lines = _printed_plain(result_line(f"build\n{command}"))
    assert lines == [f"{MARKS.ok} build", f"{MARKS.gutter} {command}"]


def test_a_line_break_inside_a_tool_line_starts_no_command() -> None:
    raw = "::warning::a\n::error::x"
    assert _printed_plain(GutterLine(raw)) == [
        f"  {MARKS.gutter} ::warning::a",
        f"{MARKS.gutter} ::error::x",
    ]
    assert _printed_plain(whole_line(raw)) == [
        f"{MARKS.gutter} ::warning::a",
        f"{MARKS.gutter} ::error::x",
    ]


def test_defused_text_keeps_its_styles_and_blank_lines() -> None:
    text = Text.assemble("a\n\n", ("::error::x", "red"), "\n")
    defused = defuse_commands(text)
    assert defused.plain == f"a\n\n{MARKS.gutter} ::error::x\n"
    assert _styles(defused)["::error::x"] == "red"


def test_text_with_no_command_is_left_alone() -> None:
    text = Text("std::vector\n  a::b")
    assert defuse_commands(text) is text


@pytest.fixture
def in_github(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)


@pytest.mark.usefixtures("in_github")
def test_an_old_style_command_is_broken_anywhere_in_a_line() -> None:
    text = Text.assemble("a ", ("##[error]x", "red"), "\n##[group]b ##[debug]c")
    defused = defuse_commands(text)
    assert defused.plain == "a ## [error]x\n## [group]b ## [debug]c"
    assert _styles(defused)["[error]x"] == "red"
    assert _printed_plain(GutterLine("a ##\x1b[31m[error]x")) == [f"  {MARKS.gutter} a ## [error]x"]


@pytest.mark.usefixtures("in_github")
def test_a_mask_keeps_its_value() -> None:
    raw = "::add-mask::a##[b"
    assert _printed_plain(GutterLine(raw)) == [raw]
    assert _printed_plain(GutterLine(f"{raw}\n##[error]x")) == [raw, "## [error]x"]


def test_an_old_style_command_is_left_alone_outside_github(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    text = Text("a ##[error]x")
    assert defuse_commands(text) is text
