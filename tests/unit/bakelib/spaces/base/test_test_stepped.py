import re

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import BaseSpace
from tests.utils.stepped import invoke


class NoTestsSpace(BaseSpace): ...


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
