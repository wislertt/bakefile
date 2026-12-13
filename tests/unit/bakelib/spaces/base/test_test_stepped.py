import re

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import BaseSpace, TestStep, TestSteps
from tests.utils.stepped import commands_ran, echo, invoke


class NoTestsSpace(BaseSpace): ...


class BuildForSlowSuitesSpace(BaseSpace):
    def _get_test_steps(self, **options: object) -> TestSteps:
        return (
            super()
            ._get_test_steps(**options)
            .add(
                {
                    "build": TestStep(
                        echo(self, "build"), tier=("integration", "e2e"), at="prepare"
                    ),
                    "unit": TestStep(echo(self, "unit"), at="test"),
                    "e2e": TestStep(echo(self, "e2e"), tier="e2e", at="test"),
                }
            )
        )


@pytest.mark.parametrize(
    ("args", "expected"),
    [([], ["unit"]), (["--tier", "e2e"], ["build", "e2e"]), (["-s"], ["build", "unit"])],
)
def test_a_prepare_step_tagged_with_several_tiers_runs_when_any_of_them_is_selected(
    args: list[str], expected: list[str], real_ctx: Context
) -> None:
    result = invoke(BuildForSlowSuitesSpace(), ["test", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


def test_test_with_no_steps_says_nothing_to_run_and_exits_0(real_ctx: Context) -> None:
    result = invoke(NoTestsSpace(), ["test"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "Nothing to run: no step of test is selected." in strip_ansi(result.output)


def test_test_plan_lists_the_unit_integration_and_e2e_tiers(real_ctx: Context) -> None:
    result = invoke(NoTestsSpace(), ["test", "--plan"], real_ctx)

    assert result.exit_code == 0
    assert strip_ansi(result.output).splitlines()[0].split() == [
        "TIERS",
        "●",
        "unit",
        "○",
        "integration",
        "○",
        "e2e",
    ]


@pytest.mark.parametrize("shortcut", ["test-integration", "test-e2e", "test-all"])
def test_a_shortcut_with_no_steps_says_nothing_to_run_and_exits_0(
    shortcut: str, real_ctx: Context
) -> None:
    result = invoke(NoTestsSpace(), [shortcut], real_ctx)

    assert result.exit_code == 0, result.output
    assert "Nothing to run: no step of test is selected." in strip_ansi(result.output)


@pytest.mark.parametrize("shortcut", ["test-integration", "test-e2e", "test-all"])
def test_a_shortcut_help_lists_only_plan_and_durations_and_names_bake_test(
    shortcut: str, real_ctx: Context
) -> None:
    result = invoke(NoTestsSpace(), [shortcut, "--help"], real_ctx)

    text = strip_ansi(result.output)
    options = re.findall(r"^│\s+(?:-\w,\s+)?(--[\w-]+)", text, re.MULTILINE)
    assert result.exit_code == 0, result.output
    assert sorted(options) == ["--durations", "--help", "--plan"]
    assert "use bake test for other flags" in " ".join(text.split())
