import io
from pathlib import Path

import pytest

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib import PythonSpace, TestTier
from tests.utils.misc import write_pyproject
from tests.utils.runs import Run
from tests.utils.stepped import invoke

COVERAGE = "--cov=src --cov-report=html --cov-report=term-missing --cov-report=xml"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    return tmp_path


@pytest.fixture
def ctx(project: Path) -> Context:
    return context(chdir=project, dry_run=True)


def _folders(project: Path, *names: str) -> None:
    for name in names:
        (project / "tests" / name).mkdir(parents=True)


def _pytest_ran(runs: list[Run]) -> list[str]:
    # off CI the command runs under nice, which has its own test
    return [run.cmd.removeprefix("nice -n 19 ") for run in runs if "uv run pytest" in run.cmd]


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], ["tests/unit/"]),
        (["-s"], ["tests/unit/", "tests/integration/"]),
        (["-a"], ["tests/unit/", "tests/integration/", "tests/e2e/"]),
        (["--tier", "integration"], ["tests/integration/"]),
        (["--tier", "e2e"], ["tests/e2e/"]),
    ],
)
def test_test_runs_pytest_on_the_folders_of_the_selected_tiers(
    args: list[str], expected: list[str], project: Path, ctx: Context, runs: list[Run]
) -> None:
    _folders(project, "unit", "integration", "e2e")

    result = invoke(PythonSpace(), ["test", *args], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [f"uv run pytest {path} {COVERAGE}" for path in expected]


def test_test_passes_durations_to_pytest(project: Path, ctx: Context, runs: list[Run]) -> None:
    _folders(project, "unit")

    result = invoke(PythonSpace(), ["test", "--durations", "5"], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [f"uv run pytest tests/unit/ {COVERAGE} --durations=5"]


def test_a_missing_test_folder_adds_no_step(project: Path, ctx: Context) -> None:
    _folders(project, "unit", "e2e")

    result = invoke(PythonSpace(), ["test", "--plan"], ctx)

    assert result.exit_code == 0, result.output
    assert "pytest-unit" in result.output
    assert "pytest-e2e" in result.output
    assert "pytest-integration" not in result.output


def test_test_runs_tests_folder_when_there_is_no_unit_folder(
    project: Path, ctx: Context, runs: list[Run]
) -> None:
    (project / "tests").mkdir()

    result = invoke(PythonSpace(), ["test"], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [f"uv run pytest tests/ {COVERAGE}"]


def test_a_tier_folder_without_a_unit_folder_adds_no_unit_step(
    project: Path, ctx: Context, runs: list[Run]
) -> None:
    _folders(project, "integration")

    result = invoke(PythonSpace(), ["test", "-a"], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [f"uv run pytest tests/integration/ {COVERAGE}"]


class OwnLayoutSpace(PythonSpace):
    def _get_test_folders(self) -> dict[TestTier, str]:
        return {"unit": "test/fast/", "e2e": "test/slow/"}


def test_an_overridden_folder_map_runs_pytest_on_its_folders(
    project: Path, ctx: Context, runs: list[Run]
) -> None:
    for name in ("fast", "slow"):
        (project / "test" / name).mkdir(parents=True)

    result = invoke(OwnLayoutSpace(), ["test", "-a"], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [
        f"uv run pytest test/fast/ {COVERAGE}",
        f"uv run pytest test/slow/ {COVERAGE}",
    ]


@pytest.mark.parametrize(("folders", "args"), [((), []), (("unit",), ["--tier", "integration"])])
def test_test_with_no_suite_to_run_says_nothing_to_run_and_exits_0(
    folders: tuple[str, ...], args: list[str], project: Path, ctx: Context, runs: list[Run]
) -> None:
    _folders(project, *folders)

    result = invoke(PythonSpace(), ["test", *args], ctx)

    assert result.exit_code == 0, result.output
    assert "Nothing to run: no step of test is selected." in strip_ansi(result.output)
    assert runs == []


@pytest.mark.usefixtures("runs")
def test_a_passing_pytest_step_keeps_its_output(
    project: Path, real_ctx: Context, terminal: io.StringIO
) -> None:
    _folders(project, "unit")

    result = invoke(PythonSpace(), ["test"], real_ctx)

    assert result.exit_code == 0, result.output
    assert strip_ansi(terminal.getvalue()).splitlines()[:2] == ["test", "● pytest-unit"]


@pytest.mark.parametrize(
    ("shortcut", "expected"),
    [
        ("test-integration", ["tests/integration/"]),
        ("test-e2e", ["tests/e2e/"]),
        ("test-all", ["tests/unit/", "tests/integration/", "tests/e2e/"]),
    ],
)
def test_a_shortcut_runs_pytest_on_the_folders_of_its_tiers(
    shortcut: str, expected: list[str], project: Path, ctx: Context, runs: list[Run]
) -> None:
    _folders(project, "unit", "integration", "e2e")

    result = invoke(PythonSpace(), [shortcut], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [f"uv run pytest {path} {COVERAGE}" for path in expected]


def test_a_shortcut_passes_durations_to_pytest(
    project: Path, ctx: Context, runs: list[Run]
) -> None:
    _folders(project, "unit", "integration")

    result = invoke(PythonSpace(), ["test-integration", "-d", "5"], ctx)

    assert result.exit_code == 0, result.output
    assert _pytest_ran(runs) == [f"uv run pytest tests/integration/ {COVERAGE} --durations=5"]


def test_a_shortcut_plan_shows_its_tier_selected_and_runs_nothing(
    project: Path, ctx: Context, runs: list[Run]
) -> None:
    _folders(project, "unit", "integration")

    result = invoke(PythonSpace(), ["test-integration", "--plan"], ctx)

    assert result.exit_code == 0, result.output
    lines = strip_ansi(result.output).splitlines()
    assert lines[0].split() == ["TIERS", "○", "unit", "●", "integration", "○", "e2e"]
    assert "pytest-integration" in result.output
    assert runs == []
