from typing import Unpack

import pytest

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from bake.steps.init import InitStep
from bake.steps.steps import StepsError
from tests.utils.stepped import commands_ran, echo, failing, invoke


class ReportedBakebook(Bakebook):
    @stepped_command(help="Run the checks, then report them")
    def check(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps(
            {
                "smoke": Step(echo(self, "smoke"), tier="fast"),
                "load": Step(echo(self, "load"), tier="slow"),
                "report": Step(
                    echo(self, "report"), after=("smoke", "load"), tier="slow", companion=True
                ),
            },
            tiers=("fast", "slow"),
            default_tier="fast",
        )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], ["smoke", "report"]),
        (["--no-tiers", "--include", "load"], ["load", "report"]),
        (["--exclude", "smoke"], []),
        (["-a", "--exclude", "report"], ["smoke", "load"]),
    ],
    ids=["tier", "no-tiers", "nothing-it-waits-for", "excluded"],
)
def test_a_companion_step_runs_whenever_a_step_it_waits_for_runs(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(ReportedBakebook(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


class UntieredCompanionBakebook(Bakebook):
    @stepped_command(help="Run the checks, then report them")
    def check(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps(
            {
                "smoke": Step(echo(self, "smoke"), tier="fast"),
                "load": Step(echo(self, "load"), tier="slow"),
                "report": Step(echo(self, "report"), after=("smoke", "load"), companion=True),
            },
            tiers=("fast", "slow"),
            default_tier="fast",
        )


@pytest.mark.parametrize(
    ("args", "expected"),
    [([], ["smoke", "report"]), (["--tier", "slow"], ["load", "report"])],
    ids=["default-tier", "other-tier"],
)
def test_a_companion_with_no_tier_runs_on_a_tiered_command(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(UntieredCompanionBakebook(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


def test_a_step_with_no_tier_on_a_tiered_command_is_still_refused() -> None:
    with pytest.raises(StepsError, match="Step 'load' has no tier"):
        Steps({"load": Step(lambda: None)}, tiers=("fast",), default_tier="fast").run_order()


class FailFastBakebook(Bakebook):
    @stepped_command(help="Run the checks, then report them")
    def check(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps(
            {
                "broken": Step(failing(1)),
                "fine": Step(echo(self, "fine")),
                "report": Step(echo(self, "report"), after=("broken", "fine"), companion=True),
                "tidy": Step(echo(self, "tidy"), after="report"),
            }
        )


def test_a_companion_still_runs_after_a_fail_fast_stop(real_ctx: Context) -> None:
    result = invoke(FailFastBakebook(), ["--fail-fast"], real_ctx)

    assert result.exit_code == 1
    assert commands_ran(result.output) == ["report"]


def test_an_init_step_cannot_be_a_companion() -> None:
    with pytest.raises(StepsError, match="companion="):
        InitStep(lambda: None, companion=True)
