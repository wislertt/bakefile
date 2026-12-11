from pathlib import Path

import pytest

from tests.utils.startup_trace import (
    EAGER_IMPORTS,
    TracedRun,
    installed_command,
    project_with_repo_venv,
    run_traced,
)

BAKEFILE = """\
import bakelib
from bake import Bakebook, console

__all__ = ["bakebook", "bakelib"]


class Book(Bakebook):
    greeting: str = "hi"


bakebook = Book()


@bakebook.command()
def hello() -> None:
    console.echo("hello")
"""

# each loaded only by the command that needs it: the bakebook (env, export), yaml (export -f
# yaml), the sample bakefile (init); ruff and ty run through uv, so no command loads them
BAKEBOOK = "bakelib"
YAML = "yaml"
LINTERS = ["ruff", "ty"]
SAMPLES = "bake.samples"
EVERY_HEAVY = [BAKEBOOK, YAML, *LINTERS, SAMPLES]

CASES: dict[str, tuple[list[str], list[str]]] = {
    "help": (["--help"], EVERY_HEAVY),
    "which": (["which"], EVERY_HEAVY),
    "find-python": (["find-python"], EVERY_HEAVY),
    "init": (["init"], [BAKEBOOK, YAML, *LINTERS]),
    "init-help": (["init", "--help"], EVERY_HEAVY),
    "add-inline-help": (["add-inline", "--help"], EVERY_HEAVY),
    "lint": (["lint"], EVERY_HEAVY),
    "lint-help": (["lint", "--help"], EVERY_HEAVY),
    "venv-help": (["venv", "--help"], EVERY_HEAVY),
    "export": (["export"], [YAML, *LINTERS, SAMPLES]),
    "export-help": (["export", "--help"], EVERY_HEAVY),
    "env": (["env", "greeting"], [YAML, *LINTERS, SAMPLES]),
    "env-help": (["env", "--help"], EVERY_HEAVY),
    "sync-help": (["sync", "--help"], EVERY_HEAVY),
    "lock-help": (["lock", "--help"], EVERY_HEAVY),
    "add-help": (["add", "--help"], EVERY_HEAVY),
    "pip-help": (["pip", "--help"], EVERY_HEAVY),
    "run-help": (["run", "--help"], EVERY_HEAVY),
}


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    project = tmp_path_factory.mktemp("bakefile_budget")
    (project / "bakefile.py").write_text(BAKEFILE)
    return project


# find-python and lint need a project Python; neither re-invokes, so the run stays one process
@pytest.fixture(scope="module")
def python_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_with_repo_venv(
        tmp_path_factory.mktemp("bakefile_python_project") / "project", {"bakefile.py": BAKEFILE}
    )


def _run(args: list[str], cwd: Path, returncode: int = 0) -> TracedRun:
    # with no project root there is no project Python, so every command runs in this one process
    run = run_traced([str(installed_command("bakefile")), *args], cwd=cwd, env=EAGER_IMPORTS)
    assert run.result.returncode == returncode, run.result.stdout + run.result.stderr
    return run


def _loaded(run: TracedRun, module: str) -> list[str]:
    modules = run.one("command_end")["modules"]
    return [name for name in modules if name == module or name.startswith(f"{module}.")]


@pytest.mark.parametrize("case", CASES)
def test_bakefile_command_import_budget(
    case: str, project: Path, python_project: Path, tmp_path: Path
) -> None:
    args, blocklist = CASES[case]
    # bakefile run prints its own help and exits 1
    returncode = 1 if case == "run-help" else 0
    cwd = {"init": tmp_path, "find-python": python_project, "lint": python_project}
    run = _run(args, cwd=cwd.get(args[0], project), returncode=returncode)

    assert run.roles == {"first"}
    assert [name for module in blocklist for name in _loaded(run, module)] == []


@pytest.mark.parametrize("args", [["env", "greeting"], ["export"]])
def test_bakefile_commands_that_load_the_bakebook_load_bakelib(
    args: list[str], project: Path
) -> None:
    assert _loaded(_run(args, cwd=project), BAKEBOOK) != []
