from typing import Unpack

import pytest

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from tests.utils.stepped import commands_ran, echo, invoke

TIERS = ("unit", "integration", "e2e")


class SuitesBakebook(Bakebook):
    @stepped_command(help="Run the suites")
    def check(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_check_steps()

    def _get_check_steps(self) -> Steps[Step]:
        return Steps(
            {
                "build": Step(echo(self, "build"), at="prepare", tier=("integration", "e2e")),
                "unit": Step(echo(self, "unit"), at="run", tier="unit"),
                "integration": Step(echo(self, "integration"), at="run", tier="integration"),
                "e2e": Step(echo(self, "e2e"), at="run", tier="e2e"),
            },
            phases=("prepare", "run"),
            tiers=TIERS,
            default_tier="unit",
        )


def test_a_step_with_a_function_for_a_tier_can_be_hashed() -> None:
    step = Step(print, tier="unit", run_by_tier={"unit": print})

    assert {step: "found"}[step] == "found"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], ["unit"]),
        (["-s"], ["build", "unit", "integration"]),
        (["--tier", "integration"], ["build", "integration"]),
        (["--tier", "e2e"], ["build", "e2e"]),
        (["--tier", "unit"], ["unit"]),
        (["-a"], ["build", "unit", "integration", "e2e"]),
        (["-s", "-f"], ["unit"]),
    ],
    ids=["default", "slow", "integration", "e2e", "unit", "all", "cancel"],
)
def test_a_step_with_several_tiers_runs_when_any_of_them_is_selected(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(SuitesBakebook(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--include", "build"], ["build", "unit"]),
        (["-s", "--exclude", "build"], ["unit", "integration"]),
        (["--no-tiers", "--include", "build"], ["build"]),
    ],
    ids=["include", "exclude", "no-tiers"],
)
def test_include_and_exclude_pick_a_step_with_several_tiers_as_any_other(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(SuitesBakebook(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


def test_plan_joins_a_step_tiers_with_commas_and_lines_up(real_ctx: Context) -> None:
    result = invoke(SuitesBakebook(), ["--plan", "--tier", "e2e"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "TIERS  ○ unit  ○ integration  ● e2e",
        "",
        "PHASE      STEP         TIER              WAITS FOR  SELECTED",
        "prepare    build        integration, e2e  -          yes",
        "run        unit         unit              -          no",
        "           integration  integration       -          no",
        "           e2e          e2e               -          yes",
    ]


class MisspeltBakebook(SuitesBakebook):
    def _get_check_steps(self) -> Steps[Step]:
        return super()._get_check_steps().replace("build", tier=("integration", "e2r"))


def test_a_misspelt_tier_among_several_fails_with_the_hint(real_ctx: Context) -> None:
    result = invoke(MisspeltBakebook(), [], real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert (
        "Step 'build' has tier 'e2r', which is no tier. Did you mean 'e2e'? "
        "Tiers: unit, integration, e2e."
    ) in " ".join(result.output.split())


class EverySuiteBakebook(SuitesBakebook):
    def _get_check_steps(self) -> Steps[Step]:
        return super()._get_check_steps().replace("build", tier=TIERS)


def test_replace_gives_a_step_several_tiers(real_ctx: Context) -> None:
    result = invoke(EverySuiteBakebook(), [], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "unit"]


class JoinedBakebook(SuitesBakebook):
    @stepped_command(help="Lint")
    def lint(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps(
            {"ruff": Step(echo(self, "ruff"), tier="unit")}, tiers=TIERS, default_tier="unit"
        )

    @stepped_command(help="Check, then lint")
    def ci(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.check(), self.lint())


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--tier", "integration"], ["build", "integration"]),
        (["--tier", "unit"], ["unit", "ruff"]),
    ],
    ids=["integration", "unit"],
)
def test_a_join_keeps_a_member_step_with_several_tiers(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(JoinedBakebook(), ["ci", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


def test_plan_of_a_join_shows_a_member_step_with_several_tiers(real_ctx: Context) -> None:
    result = invoke(JoinedBakebook(), ["ci", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "check:prepare    build        integration, e2e  -          no" in result.output
