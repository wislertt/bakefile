import sys
from pathlib import Path

import pytest

from tests.utils.startup_trace import EAGER_IMPORTS, TracedRun, installed_command, run_traced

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
# yaml), ruff and ty (lint), the sample bakefile (init)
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
    "lint": (["lint"], [BAKEBOOK, YAML, SAMPLES]),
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
    (project / "pyproject.toml").write_text('[project]\nname = "fixture"\nversion = "0.0.0"\n')
    (project / "bakefile.py").write_text(BAKEFILE)
    return project


def _run(args: list[str], cwd: Path, returncode: int = 0) -> TracedRun:
    # uv python find picks the active venv, so every command runs in this one process
    run = run_traced(
        [str(installed_command("bakefile")), *args],
        cwd=cwd,
        env={"VIRTUAL_ENV": sys.prefix, **EAGER_IMPORTS},
    )
    assert run.result.returncode == returncode, run.result.stdout + run.result.stderr
    return run


def _loaded(run: TracedRun, module: str) -> list[str]:
    modules = run.one("command_end")["modules"]
    return [name for name in modules if name == module or name.startswith(f"{module}.")]


@pytest.mark.parametrize("case", CASES)
def test_bakefile_command_import_budget(case: str, project: Path, tmp_path: Path) -> None:
    args, blocklist = CASES[case]
    # bakefile run prints its own help and exits 1
    returncode = 1 if case == "run-help" else 0
    run = _run(args, cwd=tmp_path if args[0] == "init" else project, returncode=returncode)

    assert run.roles == {"first"}
    assert [name for module in blocklist for name in _loaded(run, module)] == []


@pytest.mark.parametrize("args", [["env", "greeting"], ["export"]])
def test_bakefile_commands_that_load_the_bakebook_load_bakelib(
    args: list[str], project: Path
) -> None:
    assert _loaded(_run(args, cwd=project), BAKEBOOK) != []


def test_bakefile_lint_loads_the_linters(project: Path) -> None:
    run = _run(["lint"], cwd=project)

    assert all(_loaded(run, linter) for linter in LINTERS)
