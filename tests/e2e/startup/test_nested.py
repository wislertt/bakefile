from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    MATRIX_BAKEFILE,
    NESTED_BAKE_ENV,
    RunCell,
    StartupSandbox,
    build_project_level,
    ubuntu_only,
)
from tests.utils.startup_trace import TracedRun


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project", bakefile=MATRIX_BAKEFILE)


@pytest.fixture
def nested_bake(sandbox: StartupSandbox) -> dict[str, str]:
    return {NESTED_BAKE_ENV: str(sandbox.bakefile.command("bake"))}


def _pids(run: TracedRun, role: str) -> set[int]:
    return {line["pid"] for line in run.lines if line["role"] == role}


def _both_bakes_detected_their_own_python(run: TracedRun, project: Path) -> None:
    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello nested!") == 1
    # the outer bake and the nested one each start as a first process and re-invoke once
    assert len(_pids(run, "first")) == 2
    assert len(_pids(run, "reinvoked")) == 2
    assert len(run.uv_python_finds) == 2
    assert len(run.subprocesses("reinvoke")) == 2
    starts = run.events("command_start")
    assert [line["role"] for line in starts] == ["reinvoked", "reinvoked"]
    venv = (project / ".venv").resolve()
    assert [Path(line["prefix"]).resolve() for line in starts] == [venv, venv]


def test_a_nested_bake_from_a_raw_subprocess_does_not_inherit_the_marker(
    project: Path, run_cell: RunCell, nested_bake: dict[str, str]
) -> None:
    run = run_cell(["bake", "nested", "--raw"], cwd=project, env=nested_bake)

    _both_bakes_detected_their_own_python(run, project)


@ubuntu_only
def test_a_nested_bake_from_ctx_run_detects_its_own_python(
    project: Path, run_cell: RunCell, nested_bake: dict[str, str]
) -> None:
    run = run_cell(["bake", "nested"], cwd=project, env=nested_bake)

    _both_bakes_detected_their_own_python(run, project)
