import re
import subprocess
import threading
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
TIMES = '--junitxml="times.xml" -o junit_duration_report=total'


class QuickLastSpace(PythonSpace, QuickTestSpace): ...


class QuickFirstSpace(QuickTestSpace, PythonSpace): ...


def pytest_commands(runs: list[Run]) -> list[str]:
    commands = [run.cmd.removeprefix("nice -n 19 ") for run in runs]
    return [re.sub(r'(--junitxml=")[^"]+/(times.xml")', r"\1\2", command) for command in commands]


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
        ([], [f"unit/ {QUICK} {TIMES}"]),
        (["-d", "5"], [f"unit/ {QUICK} --durations=5 {TIMES}"]),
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
    assert pytest_commands(runs) == [f"uv run pytest tests/{command}" for command in expected]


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
        ({"extra_args": "-x"}, f"{QUICK} {TIMES} -x"),
        ({"coverage_report": True}, f"{QUICK} {TIMES}"),
        ({"markers": "not cloud or fake"}, f'-m "(not cloud or fake) and not slow" {TIMES}'),
    ],
    ids=["extra-args", "coverage", "markers"],
)
def test_quick_keeps_the_pytest_options_of_the_repo(
    own_options: dict[str, Any], expected: str, ctx: Context, runs: list[Run]
) -> None:
    result = invoke(OwnOptionsSpace(own_options=own_options), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert pytest_commands(runs) == [f"uv run pytest tests/unit/ {expected}"]


def timed_case(classname: str, name: str, seconds: float) -> str:
    return f'<testcase classname="{classname}" name="{name}" time="{seconds}" />'


TIMED = "".join(
    [
        timed_case("tests.unit.test_a", "test_cases[x]", 0.3),
        timed_case("tests.unit.test_a", "test_at_the_limit", 0.5),
        timed_case("tests.unit.test_a.TestB", "test_one", 1.25),
        timed_case("tests.unit.test_a", "test_cases[[y]-z]", 0.3),
        timed_case("elsewhere.test_c", "test_slowest", 2),
        timed_case("tests.unit.test_a", "test_fast", 0.01),
    ]
)
REPORT = f"<testsuites><testsuite>{TIMED}</testsuite></testsuites>"


def write_times(monkeypatch: pytest.MonkeyPatch, report: str, returncode: int = 0) -> None:
    def run(self: Context, cmd: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self, kwargs
        found = re.search(r'--junitxml="([^"]+)"', cmd)
        if found:
            Path(found[1]).write_text(report, encoding="utf-8")
        if returncode:
            raise subprocess.CalledProcessError(returncode, cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(Context, "run", run)


@pytest.mark.parametrize("returncode", [0, 1])
def test_a_quick_run_names_the_tests_over_the_limit_slowest_first(
    returncode: int, ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_times(monkeypatch, REPORT, returncode)
    Path("tests/unit/test_a.py").touch()

    result = invoke(QuickLastSpace(), ["test"], ctx)

    assert result.exit_code == returncode
    lines = [line.strip() for line in result.output.splitlines()]
    start = next(i for i, line in enumerate(lines) if "over the quick limit" in line)
    assert lines[start : start + 4] == [
        "! pytest-unit has 3 tests over the quick limit of 0.5s."
        " Make them faster or mark them slow:",
        "2.00s  1 case   elsewhere.test_c.test_slowest",
        "1.25s  1 case   tests/unit/test_a.py::TestB::test_one",
        "0.60s  2 cases  tests/unit/test_a.py::test_cases",
    ]


@pytest.mark.parametrize(
    ("limit", "args", "report"),
    [
        (0.5, ["--tier", "unit"], REPORT),
        (3, [], REPORT),
        (None, [], REPORT),
        (0.5, [], "<testsuites><testsuite>"),
    ],
    ids=["full-run", "all-under-the-limit", "turned-off", "report-cut-short"],
)
def test_a_run_with_no_test_over_the_limit_says_nothing_of_it(
    limit: float | None,
    args: list[str],
    report: str,
    ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_times(monkeypatch, report)

    result = invoke(QuickLastSpace(quick_test_limit=limit), ["test", *args], ctx)

    assert result.exit_code == 0, result.output
    assert "quick limit" not in result.output


def test_a_long_list_names_the_20_slowest_and_counts_the_rest(
    ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = "".join(timed_case("test_a", f"test_{n}", n) for n in range(1, 24))
    write_times(monkeypatch, f"<testsuites>{cases}</testsuites>")

    result = invoke(QuickLastSpace(), ["test"], ctx)

    assert "! pytest-unit has 23 tests over the quick limit" in result.output
    named = re.findall(r"test_a\.test_(\d+)$", result.output, re.MULTILINE)
    assert named == [str(n) for n in range(23, 3, -1)]
    assert "\n  and 3 more\n" in result.output


def test_a_quick_run_with_the_limit_off_writes_no_report(ctx: Context, runs: list[Run]) -> None:
    result = invoke(QuickLastSpace(quick_test_limit=None), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert pytest_commands(runs) == [f"uv run pytest tests/unit/ {QUICK}"]


class OwnStepsSpace(QuickLastSpace):
    def _own_step(self, **options: Any) -> TestStep:
        return self._pytest_step("python/tests", tier="unit", **options)

    def _get_test_steps(self, **options: object) -> TestSteps:
        steps = super()._get_test_steps(**options).remove("pytest-unit")
        return steps.add(
            {
                "package": self._own_step(**options),
                "scripts": self._pytest_step("scripts/tests", tier="unit", coverage_report=False),
                "own-command": TestStep(
                    lambda: self._python_run("uv run pytest own/"), tier="unit", at="test"
                ),
            }
        )

    def _get_quick_tests(self, **options: Any) -> dict[str, StepFunction]:
        quick = self._own_step(markers="not slow", coverage_report=False, **options)
        return {**super()._get_quick_tests(**options), "package": quick.run}


class OnlyDurationsSpace(QuickLastSpace):
    def _get_quick_tests(self, durations: int | None = None) -> dict[str, StepFunction]:  # ty: ignore[incompatible-method-override]
        return super()._get_quick_tests(durations=durations)


@pytest.mark.parametrize(("limit", "times"), [(0.5, f" {TIMES}"), (None, "")])
def test_every_pytest_step_of_a_quick_run_is_timed_whatever_its_name(
    limit: float | None, times: str, ctx: Context, runs: list[Run]
) -> None:
    result = invoke(OwnStepsSpace(quick_test_limit=limit), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert pytest_commands(runs) == [
        f"uv run pytest python/tests {QUICK}{times}",
        f"uv run pytest scripts/tests{times}",
        "uv run pytest own/",
    ]


def test_a_full_run_times_no_step(ctx: Context, runs: list[Run]) -> None:
    result = invoke(OwnStepsSpace(), ["test", "--tier", "unit"], ctx)

    assert result.exit_code == 0, result.output
    assert pytest_commands(runs) == [
        f"uv run pytest python/tests {FULL}",
        "uv run pytest scripts/tests",
        "uv run pytest own/",
    ]


@pytest.mark.parametrize("limit", [0.5, None])
def test_quick_tests_of_a_bakebook_may_take_only_the_options_of_the_test_command(
    limit: float | None, ctx: Context, runs: list[Run]
) -> None:
    result = invoke(OnlyDurationsSpace(quick_test_limit=limit), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert len(runs) == 1


class ParallelStepsSpace(OwnStepsSpace):
    def _get_test_steps(self, **options: object) -> TestSteps:
        steps = super()._get_test_steps(**options).remove("own-command")
        for name in ("package", "scripts"):
            steps.replace(name, parallel=True)
        return steps


@pytest.mark.parametrize("space", [OwnStepsSpace, ParallelStepsSpace])
def test_each_step_of_a_quick_run_names_its_own_slow_tests(
    space: type[OwnStepsSpace], ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = ctx
    reports: set[str] = set()
    both_wrote = threading.Barrier(2 if space is ParallelStepsSpace else 1)

    def run(self: Context, cmd: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self, kwargs
        found = re.search(r'pytest (\w+)/tests .*--junitxml="([^"]+)"', cmd)
        if found:
            case = timed_case(f"{found[1]}.tests.test_a", "test_slow", 1)
            Path(found[2]).write_text(f"<testsuites>{case}</testsuites>", encoding="utf-8")
            reports.add(found[2])
            both_wrote.wait(timeout=10)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(Context, "run", run)

    # a dry run would run the parallel steps one by one
    result = invoke(space(), ["test"], context(chdir=Path.cwd(), dry_run=False))

    assert result.exit_code == 0, result.output
    assert len(reports) == 2
    for name, folder in (("package", "python"), ("scripts", "scripts")):
        warning = (
            f"! {name} has 1 test over the quick limit of 0.5s. Make it faster or mark it slow:\n"
            f"  1.00s  1 case  {folder}.tests.test_a.test_slow\n"
        )
        assert warning in result.output


@pytest.mark.parametrize("off", ["-p no:junitxml", "-pno:junitxml"])
def test_a_step_that_turns_the_junit_report_off_is_not_timed(
    off: str, ctx: Context, runs: list[Run]
) -> None:
    class NoReportSpace(QuickLastSpace):
        def _pytest_step(self, tests_paths: str, *, tier: TestTier, **options: Any) -> TestStep:
            return super()._pytest_step(tests_paths, tier=tier, extra_args=off, **options)

    result = invoke(NoReportSpace(), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert pytest_commands(runs) == [f"uv run pytest tests/unit/ {QUICK} {off}"]


def test_a_step_without_extra_args_runs(ctx: Context, runs: list[Run]) -> None:
    class NoArgsSpace(QuickLastSpace):
        def _pytest_step(self, tests_paths: str, *, tier: TestTier, **options: Any) -> TestStep:
            return super()._pytest_step(tests_paths, tier=tier, extra_args=None, **options)

    result = invoke(NoArgsSpace(), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert len(pytest_commands(runs)) == 1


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
    assert pytest_commands(runs) == [
        f'uv run pytest tests/ more/ -m "(not cloud) and not slow" {TIMES} --ignore=tests/e2e'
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
