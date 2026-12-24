from rich.text import Text

from bake.steps.runner import tally_message
from bake.ui.look import MARKS
from bake.ui.summary import StepsResult


def test_a_tally_names_its_command_in_bold_and_leaves_its_counts_plain() -> None:
    result = StepsResult(
        passed=["a"], warned=["b"], failed=[("c", 2)], skipped=["d"], not_run=["e"], seconds=1.5
    )

    first = Text.from_markup(tally_message("lint", result)).split("\n")[0]

    assert first.plain == "lint  1 passed, 1 warned, 1 failed, 1 skipped, 1 not run  1.5s"
    assert {first.plain[span.start : span.end]: span.style for span in first.spans} == {
        "lint": "bold",
        "  1.5s": "dim",
    }


def test_the_output_a_tally_repeats_is_behind_a_dim_gutter_in_the_normal_colour() -> None:
    result = StepsResult(failed=[("c", 2)], failed_output={"c": ["no [config] found"]})

    [_, _, line] = Text.from_markup(tally_message("lint", result)).split("\n")

    assert line.plain == f"    {MARKS.gutter} no [config] found"
    assert [line.plain[span.start : span.end] for span in line.spans] == [MARKS.gutter]


def test_an_interrupted_tally_says_so_last() -> None:
    message = tally_message("lint", StepsResult(interrupted=True, seconds=0.2))

    assert Text.from_markup(message).plain == "lint  0 passed  0.2s (interrupted)"
