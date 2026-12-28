import importlib.metadata
import shutil
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

from _bake_launcher import lazy_imports
from tests.utils.names import canonical_name
from tests.utils.startup_trace import (
    EAGER_IMPORTS,
    LAZY_IMPORTS,
    NO_ACTIVE_VENV,
    REPO_ROOT,
    TracedRun,
    installed_command,
    needs_lazy_imports,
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


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_with_repo_venv(
        tmp_path_factory.mktemp("lazy") / "project",
        {"bakefile.py": BAKEFILE, "helpers.py": HELPERS, "extra_commands.py": EXTRA_COMMANDS},
    )


def _without_project(project: Path) -> Path:
    copy = project.with_name("no_project")
    if not copy.exists():
        shutil.copytree(project, copy, ignore=shutil.ignore_patterns(".venv", "pyproject.toml"))
    return copy


def _bake(
    project: Path, *args: str, in_process: bool = False, env: dict[str, str] | None = None
) -> TracedRun:
    # with no project root there is no project Python, so bake runs the bakefile in its own process
    cwd = _without_project(project) if in_process else project
    run = run_traced(
        [str(installed_command("bake")), *args], cwd=cwd, env={**NO_ACTIVE_VENV, **(env or {})}
    )
    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert run.one("handover", "first")["mode"] == ("in_process" if in_process else "reinvoke")
    return run


def _modules(run: TracedRun) -> list[str]:
    return run.one("command_start")["modules"]


@pytest.fixture(scope="module")
def reinvoked_hello(project: Path) -> TracedRun:
    return _bake(project, "hello")


@pytest.fixture(scope="module")
def reinvoked_hello_eager(project: Path) -> TracedRun:
    return _bake(project, "hello", env=EAGER_IMPORTS)


@needs_lazy_imports
def test_reinvoked_bake_hello_stays_within_the_lazy_module_budget(
    reinvoked_hello: TracedRun,
) -> None:
    assert len(_modules(reinvoked_hello)) <= MODULE_BUDGET


@needs_lazy_imports
def test_python_lazy_imports_normal_forces_the_reinvoked_process_eager(
    reinvoked_hello: TracedRun, reinvoked_hello_eager: TracedRun
) -> None:
    assert len(_modules(reinvoked_hello_eager)) > len(_modules(reinvoked_hello)) + 100


@pytest.mark.skipif(LAZY_IMPORTS, reason="lazy imports change the module list on 3.15+")
def test_reinvoked_process_loads_the_same_modules_before_python_3_15(
    reinvoked_hello: TracedRun, reinvoked_hello_eager: TracedRun
) -> None:
    assert _modules(reinvoked_hello) == _modules(reinvoked_hello_eager)


@needs_lazy_imports
def test_in_process_bake_hello_stays_within_the_lazy_module_budget(project: Path) -> None:
    run = _bake(project, "hello", in_process=True)

    assert len(_modules(run)) <= MODULE_BUDGET


# the bakefile behaves the same with lazy imports on and, on 3.15, forced off
_PROCESS_AND_MODE = [
    pytest.param(in_process, env, id=f"{process}-{mode}", marks=marks)
    for in_process, process in [(False, "reinvoked"), (True, "in_process")]
    for env, mode, marks in [({}, "default", ()), (EAGER_IMPORTS, "eager", needs_lazy_imports)]
]


@pytest.mark.parametrize(("in_process", "env"), _PROCESS_AND_MODE)
def test_bakefile_sibling_import_used_only_in_a_task_loads_with_the_bakefile(
    in_process: bool, env: dict[str, str], project: Path
) -> None:
    run = _bake(project, "from-helper", in_process=in_process, env=env)

    assert "helpers" in _modules(run)
    assert run.result.stdout.splitlines() == ["from helpers"]


@pytest.mark.parametrize(("in_process", "env"), _PROCESS_AND_MODE)
def test_bakefile_sibling_module_registers_commands_at_import(
    in_process: bool, env: dict[str, str], project: Path
) -> None:
    run = _bake(project, "extra", in_process=in_process, env=env)

    assert run.result.stdout.splitlines() == ["extra yes"]


# nothing imports tabnanny, so the sibling wins; calendar is already loaded on 3.12, secrets always
STDLIB_NAMED_BAKEFILE = """\
import os
import tabnanny

from bake import Bakebook, console

bakebook = Bakebook()


@bakebook.command()
def side_effect():
    console.echo(f"{tabnanny.ORIGIN} {os.environ.get('SIDE_EFFECT_RAN', 'no')}")
"""

STDLIB_NAMED_SIBLING = """\
import side_effect

ORIGIN = "sibling"
"""

SIDE_EFFECT = """\
import os

os.environ["SIDE_EFFECT_RAN"] = "yes"
"""


@pytest.fixture(scope="module")
def stdlib_named_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_with_repo_venv(
        tmp_path_factory.mktemp("lazy_stdlib_named") / "project",
        {
            "bakefile.py": STDLIB_NAMED_BAKEFILE,
            "tabnanny.py": STDLIB_NAMED_SIBLING,
            "side_effect.py": SIDE_EFFECT,
        },
    )


@pytest.mark.parametrize(("in_process", "env"), _PROCESS_AND_MODE)
def test_bakefile_sibling_named_like_a_stdlib_module_runs_its_imports_eagerly(
    in_process: bool, env: dict[str, str], stdlib_named_project: Path
) -> None:
    run = _bake(stdlib_named_project, "side-effect", in_process=in_process, env=env)

    assert run.result.stdout.splitlines() == ["sibling yes"]


# SteppedOptions first: reifying it loads the module that defines the decorator, never shadowing it
STEPPED_BAKEFILE = """\
from typing import Unpack

from bake import Bakebook, SteppedOptions, Step, Steps, stepped_command


class Book(Bakebook):
    @stepped_command(help="Ship it")
    def ship(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps({"compile": Step(lambda: None)})


bakebook = Book()
"""


@pytest.fixture(scope="module")
def stepped_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_with_repo_venv(
        tmp_path_factory.mktemp("lazy_stepped") / "project", {"bakefile.py": STEPPED_BAKEFILE}
    )


@pytest.mark.parametrize(("in_process", "env"), _PROCESS_AND_MODE)
def test_bakefile_imports_the_stepped_command_decorator_beside_its_options(
    in_process: bool, env: dict[str, str], stepped_project: Path
) -> None:
    run = _bake(stepped_project, "ship", "--plan", in_process=in_process, env=env)

    assert "compile" in run.result.stdout


RUN_BAKEFILE = """\
from bake import Bakebook, unwrap as public_unwrap
from bake.ui import run
from bake.utils import unwrap

bakebook = Bakebook()


@bakebook.command()
def greet():
    run(unwrap(public_unwrap("echo hi")))
"""


@pytest.fixture(scope="module")
def run_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_with_repo_venv(
        tmp_path_factory.mktemp("lazy_run") / "project", {"bakefile.py": RUN_BAKEFILE}
    )


@pytest.mark.parametrize(("in_process", "env"), _PROCESS_AND_MODE)
def test_bakefile_calls_the_functions_that_share_a_name_with_their_module(
    in_process: bool, env: dict[str, str], run_project: Path
) -> None:
    run = _bake(run_project, "greet", in_process=in_process, env=env)

    assert run.result.stdout.splitlines() == ["hi"]


MARKER = "# pre-3.15-lazy"


def _python_floor() -> tuple[int, int]:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirement = SpecifierSet(pyproject["project"]["requires-python"])
    return next((3, minor) for minor in range(11, 100) if requirement.contains(f"3.{minor}.0"))


def _marked_places() -> list[str]:
    return [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
        for path in sorted((REPO_ROOT / "src").rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if line.rstrip().endswith(MARKER)
    ]


def test_hand_written_laziness_is_marked() -> None:
    assert len(_marked_places()) >= 3


def test_hand_written_laziness_goes_once_python_3_15_is_the_floor() -> None:
    if _python_floor() < (3, 15):
        pytest.skip(
            "requires-python is below 3.15, so 3.11 to 3.14 still need the hand-written cuts"
        )
    pytest.fail(
        "requires-python reaches 3.15, so lazy imports cover every target: move these imports "
        "back to the top of their modules and drop their marker\n" + "\n".join(_marked_places())
    )


def _base_dependencies() -> set[str]:
    found: set[str] = set()
    todo = [r for r in importlib.metadata.requires("bakefile") or [] if "extra" not in r]
    while todo:
        requirement = Requirement(todo.pop())
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        if requirement.name in found:
            continue
        found.add(requirement.name)
        try:
            todo += importlib.metadata.requires(requirement.name) or []
        except importlib.metadata.PackageNotFoundError:
            continue
    return found


def test_allowlist_names_every_installed_base_dependency_of_bakefile() -> None:
    dependencies = {canonical_name(name) for name in _base_dependencies()}
    import_names = {
        top
        for top, dists in importlib.metadata.packages_distributions().items()
        if not top.startswith("_") and any(canonical_name(d) in dependencies for d in dists)
    }

    assert import_names
    assert sorted(import_names - lazy_imports.PACKAGES) == []
