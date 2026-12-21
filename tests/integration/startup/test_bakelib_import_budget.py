import sys
from pathlib import Path

import pytest

from tests.utils.misc import write_pyproject
from tests.utils.startup_trace import EAGER_IMPORTS, TracedRun, installed_command, run_traced

# below the bakefile, so the bakefile still has no project root
PYTHON_PROJECT_DIR = "python"

# loaded only by the tasks that need them (secrets, clean, locked or retried steps, gitignore)
BAKELIB_BLOCKLIST = [
    "filelock",
    "keyring",
    "pathspec",
    "tenacity",
    "yaml",
    "zerv",
    "urllib.request",
    "http.client",
]

# bakelib exports lazily, so the Spaces and Bakebooks a bakefile does not import stay unloaded
UNUSED_BY_COMMON_SPACES = [
    "bakelib.bakebooks.environ",
    "bakelib.bakebooks.meta",
    "bakelib.factories",
    "bakelib.spaces.dvc",
    "bakelib.spaces.misc",
    "bakelib.spaces.node",
]

COMMON_SPACES_BAKEFILE = """\
from bake import command, console
from bakelib import (
    CleanUtils,
    GitHubActionsSpace,
    PreCommitSpace,
    PythonLibSpace,
    RustLibSpace,
    SecretUtils,
)


class MyBakebook(PythonLibSpace, GitHubActionsSpace, PreCommitSpace):
    python_project_dir = "python"

    @command()
    def hello(self) -> None:
        console.echo("hello")


bakebook = MyBakebook()
"""


@pytest.fixture(scope="module")
def bakelib_help(tmp_path_factory: pytest.TempPathFactory) -> TracedRun:
    project = tmp_path_factory.mktemp("bakelib_project")
    (project / "bakefile.py").write_text(COMMON_SPACES_BAKEFILE)
    write_pyproject(project / PYTHON_PROJECT_DIR)
    # with no project root there is no project Python, so bake runs the bakefile in its own process
    run = run_traced([str(installed_command("bake")), "--help"], cwd=project, env=EAGER_IMPORTS)
    assert run.result.returncode == 0, run.result.stderr
    return run


def test_bakelib_help_loads_the_bakefile_in_process(bakelib_help: TracedRun) -> None:
    assert bakelib_help.one("handover")["mode"] == "in_process"
    assert Path(bakelib_help.one("command_start")["prefix"]) == Path(sys.prefix)
    assert "bakelib" in bakelib_help.one("command_start")["modules"]


@pytest.mark.parametrize("module", [*BAKELIB_BLOCKLIST, *UNUSED_BY_COMMON_SPACES])
def test_bakelib_help_does_not_load(bakelib_help: TracedRun, module: str) -> None:
    loaded = bakelib_help.one("command_start")["modules"]
    assert [name for name in loaded if name == module or name.startswith(f"{module}.")] == []
