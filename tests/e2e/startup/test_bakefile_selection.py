from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    MATRIX_BAKEFILE,
    STARTUP_BAKEFILE,
    RunCell,
    StartupSandbox,
    build_inline,
    build_project_level,
    script_env_of,
    ubuntu_only,
)
from tests.utils.startup_trace import TracedRun

PYTHON_SPACE_BAKEFILE = """\
from bake import console
from bakelib.spaces.python import PythonSpace

bakebook = PythonSpace()


@bakebook.command()
def hello():
    console.echo("Hello world!")
"""


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    project = build_project_level(sandbox, "project", bakefile=MATRIX_BAKEFILE)
    (project / "other.py").write_text(
        STARTUP_BAKEFILE.replace('greeting: str = "hi"', 'greeting: str = "other"'),
        encoding="utf-8",
    )
    return project


@pytest.fixture(scope="module")
def elsewhere(sandbox: StartupSandbox) -> Path:
    return build_inline(sandbox, sandbox.root / "elsewhere", bakefile=MATRIX_BAKEFILE)


@pytest.fixture(scope="module")
def global_bakefile(sandbox: StartupSandbox) -> Path:
    return build_inline(sandbox, sandbox.config_dir, bakefile=MATRIX_BAKEFILE)


def _ran(run: TracedRun, bakefile: Path, prefix: Path) -> None:
    assert run.result.returncode == 0, run.result.stderr
    resolved = run.one("resolved", "reinvoked")["bakefile"]
    assert Path(resolved).resolve() == bakefile.resolve()
    command_start = run.one("command_start", "reinvoked")
    assert Path(command_start["prefix"]).resolve() == prefix.resolve()
    assert len(run.subprocesses("reinvoke")) == 1


def test_chdir_picks_the_bakefile_in_that_folder(
    sandbox: StartupSandbox, project: Path, elsewhere: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "-C", str(elsewhere.parent), "hello"], cwd=project)

    _ran(run, elsewhere, script_env_of(sandbox, elsewhere))
    assert run.result.stdout.count("Hello world!") == 1


@ubuntu_only
def test_chdir_long_form_with_equals_picks_the_bakefile_in_that_folder(
    sandbox: StartupSandbox, project: Path, elsewhere: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", f"--chdir={elsewhere.parent}", "hello"], cwd=project)

    _ran(run, elsewhere, script_env_of(sandbox, elsewhere))
    assert run.result.stdout.count("Hello world!") == 1


def test_chdir_short_form_with_equals_keeps_the_equals_sign(
    project: Path, elsewhere: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", f"-C={elsewhere.parent}", "hello"], cwd=project)

    # click reads `-C=path` as the folder `=path`, so the run fails before any subprocess
    assert run.result.returncode == 1
    assert run.result.stderr.count(f"Directory not found: ={elsewhere.parent}") == 1
    assert run.subprocesses() == []
    assert run.roles == {"first"}


def test_file_name_picks_another_file_in_the_same_project(project: Path, run_cell: RunCell) -> None:
    run = run_cell(["bakefile", "--file-name", "other.py", "env", "greeting"], cwd=project)

    _ran(run, project / "other.py", project / ".venv")
    assert run.result.stdout.splitlines()[-1] == "other"
    assert run.result.stderr.count(f"Using: {project / 'other.py'}") == 1


def test_global_flag_picks_the_global_bakefile(
    sandbox: StartupSandbox, project: Path, global_bakefile: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "-g", "hello"], cwd=project)

    _ran(run, global_bakefile, script_env_of(sandbox, global_bakefile))
    assert run.result.stdout.count("Hello world!") == 1


def test_global_flag_loads_a_python_space_from_a_folder_without_pyproject(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    global_project = build_project_level(
        sandbox, "global-project", bakefile=PYTHON_SPACE_BAKEFILE, extras=("lib",)
    )
    empty = sandbox.root / "empty"
    empty.mkdir()

    run = run_cell(["bake", "-g", "hello"], cwd=empty, env={"BAKE_CONFIG_DIR": str(global_project)})

    _ran(run, global_project / "bakefile.py", global_project / ".venv")
    assert run.result.stdout.count("Hello world!") == 1


@ubuntu_only
def test_bakefile_global_flag_prints_the_global_path_once(
    sandbox: StartupSandbox, project: Path, global_bakefile: Path, run_cell: RunCell
) -> None:
    run = run_cell(["bakefile", "-g", "env", "greeting"], cwd=project)

    _ran(run, global_bakefile, script_env_of(sandbox, global_bakefile))
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(f"Using: {global_bakefile.resolve()}") == 1


@ubuntu_only
def test_no_local_bakefile_falls_back_to_the_global_one(
    sandbox: StartupSandbox, global_bakefile: Path, run_cell: RunCell
) -> None:
    unrelated = sandbox.root / "unrelated"
    unrelated.mkdir(exist_ok=True)

    run = run_cell(["bake", "hello"], cwd=unrelated)

    _ran(run, global_bakefile, script_env_of(sandbox, global_bakefile))
    assert run.result.stdout.count("Hello world!") == 1
