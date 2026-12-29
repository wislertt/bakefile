from pathlib import Path

import pytest

from bake import Context, context
from bake.steps.steps import StepFunction
from bakelib import PythonSpace, QuickTestSpace, TestStep, TestSteps
from tests.utils.misc import write_pyproject
from tests.utils.runs import Run
from tests.utils.stepped import commands_ran, echo, invoke

FULL = "--cov=src --cov-report=html --cov-report=term-missing --cov-report=xml"
QUICK = '-m "not slow"'


class QuickLastSpace(PythonSpace, QuickTestSpace): ...


class QuickFirstSpace(QuickTestSpace, PythonSpace): ...


@pytest.fixture
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Context:
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    for name in ("unit", "integration", "e2e"):
        (tmp_path / "tests" / name).mkdir(parents=True)
    return context(chdir=tmp_path, dry_run=True)


@pytest.mark.parametrize("space", [QuickLastSpace, QuickFirstSpace])
@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], [f"unit/ {QUICK}"]),
        (["-d", "5"], [f"unit/ {QUICK} --durations=5"]),
        (["--tier", "unit"], [f"unit/ {FULL}"]),
        (["--no-tiers", "--include", "pytest-unit"], [f"unit/ {FULL}"]),
        (["-s"], [f"unit/ {FULL}"]),
        (["-ss"], [f"unit/ {FULL}", f"integration/ {FULL}"]),
        (["-a"], [f"unit/ {FULL}", f"integration/ {FULL}", f"e2e/ {FULL}"]),
    ],
)
def test_the_unit_tests_run_once_and_quick_only_when_quick_is_the_one_tier_selected(
    space: type[QuickTestSpace], args: list[str], expected: list[str], ctx: Context, runs: list[Run]
) -> None:
    result = invoke(space(), ["test", *args], ctx)

    assert result.exit_code == 0, result.output
    assert [run.cmd.removeprefix("nice -n 19 ") for run in runs] == [
        f"uv run pytest tests/{command}" for command in expected
    ]


def test_a_project_with_no_unit_folder_has_no_quick_tests(
    tmp_path: Path, ctx: Context, runs: list[Run]
) -> None:
    (tmp_path / "tests" / "unit").rmdir()

    result = invoke(QuickLastSpace(), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert runs == []


class OwnTestsSpace(QuickTestSpace):
    quick_name: str = "suite"

    def _get_test_steps(self, **options: object) -> TestSteps:
        return (
            super()
            ._get_test_steps(**options)
            .add(
                {
                    "build": TestStep(
                        echo(self, "build"), tier=("unit", "integration"), at="prepare"
                    ),
                    "suite": TestStep(echo(self, "suite"), at="test"),
                    "slow-suite": TestStep(echo(self, "slow-suite"), tier="e2e", at="test"),
                }
            )
        )

    def _get_quick_tests(self, **options: object) -> dict[str, StepFunction]:
        return {
            **super()._get_quick_tests(**options),
            self.quick_name: echo(self, "quick-suite"),
        }


@pytest.mark.parametrize(
    ("args", "expected"), [([], ["build", "quick-suite"]), (["-s"], ["build", "suite"])]
)
def test_a_unit_step_with_no_quick_version_runs_as_it_is_in_a_quick_run(
    args: list[str], expected: list[str], real_ctx: Context
) -> None:
    result = invoke(OwnTestsSpace(), ["test", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


@pytest.mark.parametrize(
    ("quick_name", "error"),
    [
        ("siute", "No step named 'siute'. Did you mean 'suite'?"),
        ("slow-suite", "Step 'slow-suite' has a function for tier 'quick'"),
    ],
)
def test_a_quick_version_of_no_unit_step_is_an_error_that_names_it(
    quick_name: str, error: str, real_ctx: Context
) -> None:
    result = invoke(OwnTestsSpace(quick_name=quick_name), ["test"], real_ctx)

    assert result.exit_code == 2
    assert error in " ".join(result.output.split())
