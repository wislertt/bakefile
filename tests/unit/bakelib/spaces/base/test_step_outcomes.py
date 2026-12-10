import subprocess
from typing import ClassVar

import pytest

from bake import Context
from bake.ui.look import MARKS
from bakelib import BaseSpace, Skip, UpdateStep, UpdateSteps, Warn
from bakelib.spaces.base.step_runner import WARNING_OUTPUT_LINES, warning_output
from tests.utils.stepped import plain_text, step_rows, update_steps


class OutcomeSpace(BaseSpace):
    parallel: ClassVar[bool] = False

    def _get_update_steps(self, **_: object) -> UpdateSteps:
        return update_steps(
            {
                "returns-a-process": UpdateStep(
                    lambda: subprocess.CompletedProcess("true", 0),
                    at="project",
                    parallel=self.parallel,
                ),
                "returns-none": UpdateStep(lambda: None, at="project", parallel=self.parallel),
                "skips": UpdateStep(
                    lambda: Skip("nothing to do"), at="project", parallel=self.parallel
                ),
                "warns": UpdateStep(
                    lambda: Warn("it went half way", output="step 1\nerror: why", hint="see docs"),
                    at="project",
                    parallel=self.parallel,
                ),
                "summary-warns": UpdateStep(
                    lambda: self.ctx.summary.warning("raised inside"),
                    at="project",
                    parallel=self.parallel,
                ),
            }
        )


class ParallelOutcomeSpace(OutcomeSpace):
    parallel: ClassVar[bool] = True


@pytest.mark.parametrize("space", [OutcomeSpace, ParallelOutcomeSpace])
def test_each_outcome_a_step_returns_shows_on_its_row_and_in_the_tally(
    space: type[OutcomeSpace], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        space().update()

    assert sorted(step_rows(capsys.readouterr().err)) == sorted(
        [
            f"{MARKS.ok} returns-a-process",
            f"{MARKS.ok} returns-none",
            # the reason sits where the time of the other rows starts
            f"{MARKS.skip} {'skips':<{len('returns-a-process')}}  nothing to do",
            f"{MARKS.warn} warns",
            f"{MARKS.warn} summary-warns",
        ]
    )
    *warnings, tally = real_ctx.summary.entries
    assert sorted((plain_text(entry), entry.output, entry.under) for entry in warnings) == [
        ("it went half way\nsee docs", ("error: why",), "warns"),
        ("raised inside", (), None),
    ]
    assert tally.severity == "warning"
    assert plain_text(tally).startswith("update  2 passed, 2 warned, 1 skipped in ")


def test_the_output_of_a_warning_starts_at_the_first_error_line_and_keeps_its_colours() -> None:
    output = "resolving\n\x1b[31mmise ERROR failed\x1b[0m\n\nwhy it failed\n"

    assert warning_output(output) == ["\x1b[31mmise ERROR failed\x1b[0m", "why it failed"]


def test_the_output_of_a_warning_keeps_only_the_last_frame_of_a_progress_line() -> None:
    assert warning_output("downloading 10%\rdownloading 100%\ndone") == ["downloading 100%", "done"]


def test_the_output_of_a_warning_without_an_error_line_keeps_its_end() -> None:
    lines = [f"line {number}" for number in range(1, WARNING_OUTPUT_LINES + 3)]

    assert warning_output("\n".join(lines)) == lines[2:]


def test_the_output_of_a_long_error_is_cut_and_says_how_much_is_left() -> None:
    lines = ["error: first", *(f"detail {number}" for number in range(WARNING_OUTPUT_LINES + 2))]

    kept = warning_output("\n".join(lines))

    assert kept[:WARNING_OUTPUT_LINES] == lines[:WARNING_OUTPUT_LINES]
    assert kept[WARNING_OUTPUT_LINES:] == [f"{MARKS.ellipsis} 3 more lines"]


def test_one_line_left_of_a_long_error_is_counted_as_one_line() -> None:
    lines = ["error: first", *(f"detail {number}" for number in range(WARNING_OUTPUT_LINES))]

    assert warning_output("\n".join(lines))[-1] == f"{MARKS.ellipsis} 1 more line"
