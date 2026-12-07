import sys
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
import helpers
from bake import Bakebook, console


class Book(Bakebook):
    greeting: str = "hi"


bakebook = Book()


@bakebook.command()
def hello():
    console.echo("hello")


@bakebook.command()
def from_helper():
    console.echo(helpers.VALUE)


# registers its commands on bakebook at import
import extra_commands  # noqa: E402, F401
"""

HELPERS = 'VALUE = "from helpers"\n'

EXTRA_COMMANDS = """\
import os

from bakefile import bakebook
from bake import console

os.environ["EXTRA_COMMANDS_IMPORTED"] = "yes"


@bakebook.command()
def extra():
    console.echo(f"extra {os.environ['EXTRA_COMMANDS_IMPORTED']}")
"""

# this bake hello loads about 280 modules re-invoked and 300 in process, against 460 eager
MODULE_BUDGET = 320
LAZY_IMPORTS = sys.version_info >= (3, 15)
# uv would pick an active venv over the project's own .venv
_NO_ACTIVE_VENV = {"VIRTUAL_ENV": ""}


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_with_repo_venv(
        tmp_path_factory.mktemp("lazy") / "project",
        {"bakefile.py": BAKEFILE, "helpers.py": HELPERS, "extra_commands.py": EXTRA_COMMANDS},
    )


def _bake(project: Path, *args: str, env: dict[str, str] | None = None) -> TracedRun:
    run = run_traced(
        [str(installed_command("bake")), *args], cwd=project, env={**_NO_ACTIVE_VENV, **(env or {})}
    )
    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    return run


def _bake_in_process(project: Path, *args: str, env: dict[str, str] | None = None) -> TracedRun:
    # uv python find picks the active venv, the one running the tests and its bake
    run = run_traced(
        [str(installed_command("bake")), *args],
        cwd=project,
        env={"VIRTUAL_ENV": sys.prefix, **(env or {})},
    )
    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    return run


def _modules(run: TracedRun, role: str) -> list[str]:
    return run.one("command_start", role)["modules"]


@pytest.fixture(scope="module")
def reinvoked_hello(project: Path) -> TracedRun:
    return _bake(project, "hello")


@pytest.fixture(scope="module")
def reinvoked_hello_eager(project: Path) -> TracedRun:
    return _bake(project, "hello", env=EAGER_IMPORTS)


@pytest.mark.skipif(not LAZY_IMPORTS, reason="PEP 810 lazy imports need Python 3.15")
def test_reinvoked_bake_hello_stays_within_the_lazy_module_budget(
    reinvoked_hello: TracedRun,
) -> None:
    assert len(_modules(reinvoked_hello, "reinvoked")) <= MODULE_BUDGET


@pytest.mark.skipif(not LAZY_IMPORTS, reason="PEP 810 lazy imports need Python 3.15")
def test_python_lazy_imports_normal_forces_the_reinvoked_process_eager(
    reinvoked_hello: TracedRun, reinvoked_hello_eager: TracedRun
) -> None:
    lazy = _modules(reinvoked_hello, "reinvoked")
    assert len(_modules(reinvoked_hello_eager, "reinvoked")) > len(lazy) + 100


@pytest.mark.skipif(LAZY_IMPORTS, reason="lazy imports change the module list on 3.15+")
def test_reinvoked_process_loads_the_same_modules_before_python_3_15(
    reinvoked_hello: TracedRun, reinvoked_hello_eager: TracedRun
) -> None:
    assert _modules(reinvoked_hello, "reinvoked") == _modules(reinvoked_hello_eager, "reinvoked")


@pytest.mark.skipif(not LAZY_IMPORTS, reason="PEP 810 lazy imports need Python 3.15")
def test_in_process_bake_hello_stays_within_the_lazy_module_budget(project: Path) -> None:
    run = _bake_in_process(project, "hello")

    assert run.one("handover")["mode"] == "in_process"
    assert len(_modules(run, "first")) <= MODULE_BUDGET


@pytest.mark.parametrize("bake", [_bake, _bake_in_process])
def test_bakefile_sibling_import_used_only_in_a_task_stays_eager(bake, project: Path) -> None:
    run = bake(project, "from-helper")

    assert run.result.stdout.splitlines() == ["from helpers"]


@pytest.mark.parametrize("bake", [_bake, _bake_in_process])
def test_bakefile_sibling_module_registers_commands_at_import(bake, project: Path) -> None:
    run = bake(project, "extra")

    assert run.result.stdout.splitlines() == ["extra yes"]
