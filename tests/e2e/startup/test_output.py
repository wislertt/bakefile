from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from tests.utils.startup_e2e import MATRIX_BAKEFILE, RunCell, StartupSandbox, build_project_level


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project", bakefile=MATRIX_BAKEFILE)


def test_a_crashing_task_prints_a_rich_traceback(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bake", "crash"], cwd=project)

    assert run.result.returncode == 1
    err = strip_ansi(run.result.stderr)
    assert err.count("Traceback (most recent call last)") == 1
    # Windows pipes: an ASCII box where "╭" cannot be encoded, a square one on 3.15's UTF-8
    assert "╭" in err or "┌" in err or "+---" in err
    assert "RuntimeError: crashing on purpose" in err
    assert "Traceback" not in run.result.stdout
    assert len(run.subprocesses("reinvoke")) == 1


def test_a_silent_run_prints_no_log_lines(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bake", "log-lines"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert "warning line" not in run.result.stderr
    assert "info line" not in run.result.stderr


def test_a_verbose_run_prints_log_lines_in_the_pretty_format(
    project: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "-vv", "log-lines"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    err = strip_ansi(run.result.stderr)
    assert "| WARNING  | app.tasks:log_lines:" in err
    assert "| INFO     | bakefile:log_lines:" in err
    assert err.count("stdlib warning line") == 1
    assert err.count("loguru info line") == 1
