from pathlib import Path

import pytest

from tests.utils.startup_e2e import RunCell, StartupSandbox, build_project_level


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project")


def test_bake_runs_a_healthy_project_level_bakefile(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bake", "hello"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert run.one("resolved", "reinvoked")["bakefile"] == str(project / "bakefile.py")
    command_start = run.one("command_start")
    assert command_start["role"] == "reinvoked"
    assert Path(command_start["prefix"]).resolve() == (project / ".venv").resolve()
    assert len(run.uv_python_finds) == 1
    assert len(run.subprocesses("reinvoke")) == 1
    assert len(run.subprocesses()) == 2


def test_bakefile_runs_a_healthy_project_level_bakefile(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bakefile", "env", "greeting"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(f"Using: {project / 'bakefile.py'}") == 1
    command_start = run.one("command_start", "reinvoked")
    assert Path(command_start["prefix"]).resolve() == (project / ".venv").resolve()
    # the bakefile app starts in the first process; env re-invokes when it needs the bakebook
    assert [line["role"] for line in run.events("command_start")] == ["first", "reinvoked"]
    assert len(run.uv_python_finds) == 1
    assert len(run.subprocesses("reinvoke")) == 1
    assert len(run.subprocesses()) == 2
