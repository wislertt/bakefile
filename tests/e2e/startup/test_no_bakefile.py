from pathlib import Path

import pytest

from tests.utils.startup_e2e import RunCell, StartupSandbox
from tests.utils.startup_trace import TracedRun


@pytest.fixture(scope="module")
def empty(sandbox: StartupSandbox) -> Path:
    empty = sandbox.root / "empty"
    empty.mkdir()
    return empty


def _stayed_in_one_process(run: TracedRun) -> None:
    assert run.roles == {"first"}
    assert run.subprocesses() == []


def test_bake_command_without_a_bakefile_fails_once(empty: Path, run_cell: RunCell) -> None:
    run = run_cell(["bake", "hello"], cwd=empty)

    assert run.result.returncode == 1
    assert run.result.stderr.count("bakefile.py not found.") == 1
    assert run.result.stderr.count("Global:") == 1
    _stayed_in_one_process(run)


def test_bare_bake_without_a_bakefile_warns_once_and_shows_help(
    empty: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake"], cwd=empty)

    assert run.result.returncode == 1
    assert run.result.stderr.count("Bakebook `bakebook` not found in `bakefile.py`") == 1
    assert run.result.stdout.count("bakefile.py not found.") == 1
    assert "Usage:" in run.result.stdout
    _stayed_in_one_process(run)


def test_bake_global_without_a_global_bakefile_fails_once(empty: Path, run_cell: RunCell) -> None:
    run = run_cell(["bake", "-g", "hello"], cwd=empty)

    assert run.result.returncode == 1
    assert run.result.stderr.count("Global bakefile.py not found") == 1
    _stayed_in_one_process(run)


def test_bakefile_env_without_a_bakefile_fails_once(empty: Path, run_cell: RunCell) -> None:
    run = run_cell(["bakefile", "env", "greeting"], cwd=empty)

    assert run.result.returncode == 1
    assert run.result.stderr.count("bakefile.py not found.") == 1
    assert "Using:" not in run.result.stderr
    _stayed_in_one_process(run)


def test_bakefile_which_without_a_bakefile_explains(empty: Path, run_cell: RunCell) -> None:
    run = run_cell(["bakefile", "which"], cwd=empty)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("No bakefile.py found here.") == 1
    _stayed_in_one_process(run)
