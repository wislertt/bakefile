import io

import pytest
from rich.table import Table
from rich.text import Text

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS, RowStatus, result_line, start_line
from bake.ui.rows import echo_details, echo_error, echo_line, echo_rendered, echo_total
from bake.utils.settings import bake_settings

Capture = pytest.CaptureFixture[str]


def _err(capsys: Capture) -> str:
    out, err = capsys.readouterr()
    assert out == ""
    return strip_ansi(err)


def test_line_goes_out_whole_and_as_written(capsys: Capture) -> None:
    text = "[bold]a[/bold] :smile: " + "word " * 60 + "end"

    echo_line(text)

    out, err = capsys.readouterr()
    assert (strip_ansi(out), err) == (f"{text}\n", "")


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    "row",
    [
        "a\n::error::x",
        "  ::error::x",
        Text("a\n::error::x"),
        result_line("a\n::error::x"),
        result_line("a", note="b\n  ::error::x"),
        start_line("a\n::error::x", None),
        start_line("a", None, note="b\n::error::x"),
    ],
)
def test_no_line_of_a_row_is_a_live_command(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch, row: str | Text, nested: bool
) -> None:
    settings = bake_settings.model_copy(update={"github_actions": True, "bake_nested": nested})
    monkeypatch.setattr(console, "bake_settings", settings)

    echo_line(row, stderr=True)

    shown = _err(capsys)
    assert "::error::x" in shown
    assert not [line for line in shown.splitlines() if line.lstrip().startswith("::")]


def test_no_line_of_a_total_is_a_live_command(capsys: Capture) -> None:
    echo_total("check\n::error::x", "2 checked\n::error::y")

    gutter = MARKS.gutter
    assert _err(capsys) == (
        f"\n{MARKS.ok} check\n{gutter} ::error::x  2 checked\n{gutter} ::error::y\n"
    )


def test_line_can_go_to_stderr(capsys: Capture) -> None:
    echo_line("a", stderr=True)

    assert _err(capsys) == "a\n"


def test_every_line_of_the_details_is_in_the_gutter(capsys: Capture) -> None:
    echo_details(["one\ntwo", "::error::three"])

    gutter = f"  {MARKS.gutter} "
    assert _err(capsys) == f"{gutter}one\n{gutter}two\n{gutter}::error::three\n"


@pytest.mark.parametrize(
    ("failed", "status", "planned", "mark"),
    [
        (False, "passed", False, MARKS.ok),
        (False, "skipped", False, MARKS.skip),
        (True, "passed", False, MARKS.fail),
        (False, "passed", True, MARKS.start),
        (True, "passed", True, MARKS.fail),
    ],
)
def test_total_follows_an_empty_line(
    capsys: Capture, failed: bool, status: RowStatus, planned: bool, mark: str
) -> None:
    echo_total("check", "2 checked", failed=failed, status=status, planned=planned)

    assert _err(capsys) == f"\n{mark} check  2 checked\n"


def test_total_can_show_its_time_and_go_to_stdout(capsys: Capture) -> None:
    echo_total("check", "2 checked", seconds=65, stderr=False)

    out, err = capsys.readouterr()
    assert (strip_ansi(out), err) == (f"\n{MARKS.ok} check  2 checked  1m05s\n", "")


@pytest.fixture
def colour_terminal(terminal: io.StringIO, monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    monkeypatch.setattr(console.err, "no_color", False)
    return terminal


def _shown_by_a_failed_step(terminal: io.StringIO, *rows: Text, details: list[str]) -> list[str]:
    with pytest.raises(ValueError, match="stop"), console.step("deploy", collapse=True):
        for row in rows:
            echo_line(row, stderr=True)
        echo_details(details)
        raise ValueError("stop")
    return terminal.getvalue().splitlines()[1:]


def test_a_row_in_a_failed_folded_step_keeps_the_colours_of_its_parts(
    colour_terminal: io.StringIO,
) -> None:
    row = result_line("[bold]a[/bold]", 1, state="failed")

    (shown,) = _shown_by_a_failed_step(colour_terminal, row, details=[])

    assert strip_ansi(shown) == f"  {MARKS.gutter} {MARKS.fail} [bold]a[/bold]  failed"
    assert f"\x1b[31m{MARKS.fail}\x1b[0m" in shown
    assert "\x1b[1m[bold]a[/bold]\x1b[0m" in shown
    assert "\x1b[31mfailed\x1b[0m" in shown


def test_details_in_a_failed_folded_step_are_behind_one_gutter(
    colour_terminal: io.StringIO,
) -> None:
    shown = _shown_by_a_failed_step(colour_terminal, details=["one\n  \x1b[31mtwo\x1b[0m"])

    gutter = f"  {MARKS.gutter} "
    assert [strip_ansi(line) for line in shown] == [f"{gutter}one", f"{gutter}  two"]
    assert "\x1b[31mtwo\x1b[0m" in shown[1]


def test_a_style_passed_with_a_folded_row_stays_under_its_own(
    colour_terminal: io.StringIO,
) -> None:
    with pytest.raises(ValueError, match="stop"), console.step("deploy", collapse=True):
        console.echo(Text("own", style="red"), stderr=True, style="blue")
        raise ValueError("stop")

    assert "\x1b[31mown\x1b[0m" in colour_terminal.getvalue()


def test_a_workflow_command_in_the_details_stays_dead_in_a_failed_folded_step(
    colour_terminal: io.StringIO,
) -> None:
    (shown,) = _shown_by_a_failed_step(colour_terminal, details=["::error::x"])

    assert strip_ansi(shown) == f"  {MARKS.gutter} {MARKS.gutter} ::error::x"


def test_a_workflow_command_in_a_row_stays_dead_in_a_failed_folded_step(
    colour_terminal: io.StringIO,
) -> None:
    row = result_line("a\n::error::x")

    shown = _shown_by_a_failed_step(colour_terminal, row, details=[])

    gutter = f"  {MARKS.gutter} "
    assert [strip_ansi(line) for line in shown] == [
        f"{gutter}{MARKS.ok} a",
        f"{gutter}{MARKS.gutter} ::error::x",
    ]


@pytest.mark.parametrize(
    ("cause", "shown"),
    [
        ("", "✗ it failed\n"),
        ("[b]no[/b] :x:\n", "✗ it failed: [b]no[/b] :x:\n"),
        ("one\ntwo", "✗ it failed: one\n  │ one\n  │ two\n"),
    ],
)
def test_an_error_names_the_first_line_of_its_cause(
    cause: str, shown: str, capsys: Capture
) -> None:
    echo_error("it failed", cause)

    assert _err(capsys) == shown


def test_a_github_annotation_holds_the_first_line_of_the_cause(
    monkeypatch: pytest.MonkeyPatch, capsys: Capture
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)

    echo_error("it failed", "50% of\nthe rest")

    assert _err(capsys) == "::error::it failed: 50%25 of\n  │ 50% of\n  │ the rest\n"


@pytest.mark.parametrize("text", ["a\n::error::x ##[error]y", f"{'a' * 75} ::error::x ##[error]y"])
def test_no_line_of_a_table_or_rule_is_a_live_command(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    table = Table(box=None)
    table.add_column("Env")
    table.add_row(Text(text))

    echo_rendered(table)
    console.line(text, stderr=False)

    shown = strip_ansi(capsys.readouterr().out)
    assert "::error::x" in shown
    assert "##[" not in shown
    assert not [line for line in shown.splitlines() if line.lstrip().startswith("::")]
