import shutil
from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    MANY_SCRIPT_ENVS_WARNING,
    MATRIX_BAKEFILE,
    RunCell,
    StartupSandbox,
    build_project_level,
    drop_package,
    echoed,
    gut,
    many_script_envs,
    ubuntu_only,
    venv_command,
)

USES_INICONFIG = f"import iniconfig\n\n{MATRIX_BAKEFILE}"
IMPORT_RETRY_SYNC = echoed("uv sync --frozen --inexact --all-groups --all-extras")


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project", bakefile=MATRIX_BAKEFILE)


def _prefix(run_prefix: str) -> Path:
    return Path(run_prefix).resolve()


def test_bake_warns_once_about_many_script_envs(
    sandbox: StartupSandbox, project: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "hello"], cwd=project, env=many_script_envs(sandbox))

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stderr.count(MANY_SCRIPT_ENVS_WARNING) == 1
    assert run.result.stdout.count("Hello world!") == 1
    assert len(run.subprocesses("reinvoke")) == 1


@ubuntu_only
def test_bakefile_warns_once_and_prints_using_once(
    sandbox: StartupSandbox, project: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bakefile", "env", "greeting"], cwd=project, env=many_script_envs(sandbox))

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stderr.count(MANY_SCRIPT_ENVS_WARNING) == 1
    assert run.result.stderr.count(f"Using: {project / 'bakefile.py'}") == 1
    assert run.result.stdout.splitlines()[-1] == "hi"


def test_bake_inside_the_project_venv_runs_in_one_process(project: Path, run_cell: RunCell) -> None:
    run = run_cell([venv_command(project, "bake"), "hello"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert run.roles == {"first"}
    assert run.one("handover")["mode"] == "in_process"
    assert _prefix(run.one("command_start")["prefix"]) == (project / ".venv").resolve()
    assert run.subprocesses("reinvoke") == []
    assert len(run.uv_python_finds) == 1


def test_bakefile_inside_the_project_venv_runs_in_one_process(
    project: Path, run_cell: RunCell
) -> None:
    run = run_cell([venv_command(project, "bakefile"), "env", "greeting"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(f"Using: {project / 'bakefile.py'}") == 1
    assert run.roles == {"first"}
    assert run.one("handover")["mode"] == "in_process"
    assert run.subprocesses("reinvoke") == []
    assert len(run.uv_python_finds) == 1


@ubuntu_only
def test_bf_is_bakefile(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bf", "env", "greeting"], cwd=project)
    bakefile = run_cell(["bakefile", "env", "greeting"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(f"Using: {project / 'bakefile.py'}") == 1
    command_start = run.one("command_start", "reinvoked")
    assert _prefix(command_start["prefix"]) == (project / ".venv").resolve()
    assert len(run.subprocesses("reinvoke")) == 1
    assert (run.result.stdout, run.result.stderr) == (
        bakefile.result.stdout,
        bakefile.result.stderr,
    )
    assert run.subprocesses() == bakefile.subprocesses()


@ubuntu_only
def test_bakefile_export_prints_using_once(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bakefile", "export", "--format", "json"], cwd=project)

    assert run.result.returncode == 0, run.result.stderr
    assert '"greeting"' in run.result.stdout
    assert run.result.stderr.count(f"Using: {project / 'bakefile.py'}") == 1
    command_start = run.one("command_start", "reinvoked")
    assert _prefix(command_start["prefix"]) == (project / ".venv").resolve()


@ubuntu_only
def test_bake_builds_a_fresh_project_venv(sandbox: StartupSandbox, run_cell: RunCell) -> None:
    fresh = build_project_level(sandbox, "fresh", bakefile=MATRIX_BAKEFILE)
    shutil.rmtree(fresh / ".venv")

    run = run_cell(["bake", "hello"], cwd=fresh)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert _prefix(run.one("command_start", "reinvoked")["prefix"]) == (fresh / ".venv").resolve()
    uv_commands = [argv[1:3] for argv in run.subprocesses("uv")]
    assert uv_commands == [["python", "find"], ["sync", "--frozen"], ["python", "find"]]
    assert len(run.subprocesses("reinvoke")) == 1


@ubuntu_only
def test_bake_reports_a_gutted_project_venv(sandbox: StartupSandbox, run_cell: RunCell) -> None:
    gutted = build_project_level(sandbox, "gutted", bakefile=MATRIX_BAKEFILE)
    gut(gutted / ".venv")

    run = run_cell(["bake", "hello"], cwd=gutted)

    # a project venv is the user's to sync, so bake reports it instead of re-syncing it
    assert run.result.returncode == 1
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count("Re-invoked CLI failed") == 1
    assert "Re-syncing" not in run.result.stderr
    assert len(run.subprocesses("reinvoke")) == 1
    assert len(run.subprocesses("probe")) == 1


@ubuntu_only
def test_bake_heals_a_project_venv_missing_a_dependency(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    missing = build_project_level(sandbox, "missing", bakefile=USES_INICONFIG)
    sandbox.run(["uv", "add", "iniconfig"], cwd=missing)
    drop_package(missing / ".venv", "iniconfig")

    run = run_cell(["bake", "hello"], cwd=missing)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert run.result.stderr.count(IMPORT_RETRY_SYNC) == 1
    assert len(run.subprocesses("reinvoke")) == 1


@ubuntu_only
def test_bake_reports_a_project_lock_behind_pyproject(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    stale = build_project_level(sandbox, "stale", bakefile=USES_INICONFIG)
    pyproject = stale / "pyproject.toml"
    # a dependency added to pyproject.toml by hand, without `uv lock`
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8").replace(
            "dependencies = [\n", 'dependencies = [\n    "iniconfig",\n'
        ),
        encoding="utf-8",
    )
    assert "iniconfig" in pyproject.read_text(encoding="utf-8")

    run = run_cell(["bake", "hello"], cwd=stale)

    # today the frozen re-sync keeps the stale lock, so the run fails once, with one clear error
    assert run.result.returncode == 1
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count(IMPORT_RETRY_SYNC) == 1
    assert run.result.stderr.count("Failed to load bakebook after dependency sync") == 1
    assert len(run.subprocesses("reinvoke")) == 1
