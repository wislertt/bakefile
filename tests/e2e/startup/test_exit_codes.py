import sys
from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    MATRIX_BAKEFILE,
    RunCell,
    StartupSandbox,
    build_project_level,
    interrupt_cell,
    ubuntu_only,
    venv_command,
)

posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="no reliable way to send Ctrl+C to a process group"
)


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project", bakefile=MATRIX_BAKEFILE)


def test_a_failing_task_exit_code_passes_through_re_invocation(
    project: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "fail", "--code", "3"], cwd=project)

    assert run.result.returncode == 3
    # a task that failed is never run again
    assert run.result.stdout.count("failing on purpose") == 1
    assert len(run.subprocesses("reinvoke")) == 1
    # the probe tells a failing task from a broken environment
    assert len(run.subprocesses("probe")) == 1
    assert "Re-syncing" not in run.result.stderr
    assert "Re-invoked CLI failed" not in run.result.stderr


@ubuntu_only
def test_a_failing_task_exit_code_passes_through_in_one_process(
    project: Path, run_cell: RunCell
) -> None:
    run = run_cell([venv_command(project, "bake"), "fail", "--code", "4"], cwd=project)

    assert run.result.returncode == 4
    assert run.result.stdout.count("failing on purpose") == 1
    assert run.roles == {"first"}


@pytest.mark.usefixtures("default_sigint")
@posix_only
def test_ctrl_c_exits_130_through_re_invocation(sandbox: StartupSandbox, project: Path) -> None:
    run = interrupt_cell(["bake", "sleepy"], cwd=project, sandbox=sandbox, ready="sleepy is ready")

    assert run.result.returncode == 130, run.result.stderr
    assert run.result.stdout.count("sleepy is ready") == 1
    assert len(run.subprocesses("reinvoke")) == 1
    assert "Re-syncing" not in run.result.stderr


@pytest.mark.usefixtures("default_sigint")
@ubuntu_only
@posix_only
def test_ctrl_c_exits_130_in_one_process(sandbox: StartupSandbox, project: Path) -> None:
    run = interrupt_cell(
        [venv_command(project, "bake"), "sleepy"],
        cwd=project,
        sandbox=sandbox,
        ready="sleepy is ready",
    )

    assert run.result.returncode == 130, run.result.stderr
    assert run.roles == {"first"}
