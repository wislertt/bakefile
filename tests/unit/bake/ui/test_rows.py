import pytest

from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS, RowStatus
from bake.ui.rows import echo_details, echo_line, echo_total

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
