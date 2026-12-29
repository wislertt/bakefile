from functools import partial
from pathlib import Path
from typing import Any

import pytest

from bake import Context, StepFunction, context
from bakelib import PythonSpace, QuickTestSpace, TestStep, TestSteps, TestTier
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


class OwnOptionsSpace(QuickLastSpace):
    own_options: dict[str, Any]

    def _pytest_step(self, tests_paths: str, *, tier: TestTier, **test_options: Any) -> TestStep:
        return super()._pytest_step(tests_paths, tier=tier, **self.own_options, **test_options)


@pytest.mark.parametrize(
    ("own_options", "expected"),
    [
        ({"extra_args": "-x"}, f"{QUICK} -x"),
        ({"coverage_report": True}, QUICK),
        ({"markers": "not cloud or fake"}, '-m "(not cloud or fake) and not slow"'),
    ],
    ids=["extra-args", "coverage", "markers"],
)
def test_quick_keeps_the_pytest_options_of_the_repo(
    own_options: dict[str, Any], expected: str, ctx: Context, runs: list[Run]
) -> None:
    result = invoke(OwnOptionsSpace(own_options=own_options), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert [run.cmd.removeprefix("nice -n 19 ") for run in runs] == [
        f"uv run pytest tests/unit/ {expected}"
    ]


class OwnFunctionSpace(QuickLastSpace):
    def _pytest_step(self, tests_paths: str, *, tier: TestTier, **_: Any) -> TestStep:
        return TestStep(partial(self.ctx.run, f"own {tests_paths}"), tier=tier, at="test")


def test_a_pytest_step_with_its_own_function_runs_as_it_is_in_a_quick_run(
    ctx: Context, runs: list[Run]
) -> None:
    result = invoke(OwnFunctionSpace(), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert [run.cmd for run in runs] == ["own tests/unit/"]


class ReplacedStepSpace(QuickLastSpace):
    def _get_test_steps(self, **options: object) -> TestSteps:
        own = self._pytest_step(
            "tests/ more/", tier="unit", extra_args="--ignore=tests/e2e", markers="not cloud"
        )
        return super()._get_test_steps(**options).replace("pytest-unit", own)


def test_a_replaced_pytest_step_keeps_its_folders_and_options_in_a_quick_run(
    ctx: Context, runs: list[Run]
) -> None:
    result = invoke(ReplacedStepSpace(), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert [run.cmd.removeprefix("nice -n 19 ") for run in runs] == [
        'uv run pytest tests/ more/ -m "(not cloud) and not slow" --ignore=tests/e2e'
    ]


class RemovedStepSpace(QuickLastSpace):
    def _get_test_steps(self, **options: object) -> TestSteps:
        return super()._get_test_steps(**options).remove("pytest-unit")


class MovedStepSpace(QuickLastSpace):
    def _get_test_steps(self, **options: object) -> TestSteps:
        return super()._get_test_steps(**options).replace("pytest-unit", tier="integration")


@pytest.mark.parametrize("space", [RemovedStepSpace, MovedStepSpace])
def test_a_bakebook_with_no_pytest_step_in_the_unit_tier_has_no_quick_tests(
    space: type[QuickTestSpace], ctx: Context, runs: list[Run]
) -> None:
    result = invoke(space(), ["test"], ctx)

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
                    "suite": TestStep(
                        echo(self, "suite"),
                        tier=("unit", "integration"),
                        at="test",
                        run_by_tier={"integration": echo(self, "integration-suite")},
                    ),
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


def test_a_quick_version_keeps_the_versions_the_step_has_for_other_tiers(
    real_ctx: Context,
) -> None:
    result = invoke(OwnTestsSpace(), ["test", "--tier", "integration"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "integration-suite"]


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
