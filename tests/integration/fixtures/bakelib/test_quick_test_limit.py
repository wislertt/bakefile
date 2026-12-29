import sys
from pathlib import Path

import pytest

from bake import context
from bakelib import PythonSpace, QuickTestSpace, TestStep, TestTier
from tests.utils.misc import write_pyproject
from tests.utils.stepped import invoke

TESTS = """\
import os
import time
from pathlib import Path

import pytest


@pytest.fixture
def slow_setup():
    time.sleep(0.2)


@pytest.mark.usefixtures("slow_setup")
@pytest.mark.parametrize("n", range(4))
def test_spread(n):
    Path(f"{os.environ['PYTEST_XDIST_WORKER']}.ran").touch()


def test_fast():
    pass
"""


class TwoWorkersSpace(PythonSpace, QuickTestSpace):
    def _pytest_step(self, tests_paths: str, *, tier: TestTier, **options: object) -> TestStep:
        return super()._pytest_step(tests_paths, tier=tier, extra_args="-n 2", **options)


def test_the_cases_of_one_function_add_up_across_workers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    write_pyproject(tmp_path)
    # leaves the slow setup out of the report, unless the quick run asks for all of it
    (tmp_path / "pytest.ini").write_text("[pytest]\njunit_duration_report = call\n")
    unit = tmp_path / "tests" / "unit"
    unit.mkdir(parents=True)
    (unit / "test_a.py").write_text(TESTS)
    monkeypatch.chdir(tmp_path)
    # uv run takes the pytest of this environment instead of syncing one for the project
    monkeypatch.setenv("UV_NO_PROJECT", "1")
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)

    result = invoke(TwoWorkersSpace(), ["test"], context(chdir=tmp_path, dry_run=False))

    output = result.output + "".join(capfd.readouterr())
    assert result.exit_code == 0, output
    assert sorted(path.name for path in tmp_path.glob("*.ran")) == ["gw0.ran", "gw1.ran"]
    assert "pytest-unit has 1 test over the quick limit of 0.5s" in output
    assert "s  4 cases  tests/unit/test_a.py::test_spread" in output
