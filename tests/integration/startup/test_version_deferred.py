from pathlib import Path

import pytest

from tests.utils.misc import write_pyproject
from tests.utils.startup_trace import EAGER_IMPORTS, installed_command, run_traced

# below the bakefile, so the bakefile still has no project root
PYTHON_PROJECT_DIR = "python"

PLAIN_BAKEFILE = """\
from bake import Bakebook, console

bakebook = Bakebook()


@bakebook.command()
def hello() -> None:
    console.echo("hello")
"""

BAKELIB_BAKEFILE = """\
from bake import command, console
from bakelib import PythonLibSpace


class MyBakebook(PythonLibSpace):
    python_project_dir = "python"

    @command()
    def hello(self) -> None:
        console.echo("hello")


bakebook = MyBakebook()
"""

BAKEFILES = {"plain": PLAIN_BAKEFILE, "bakelib": BAKELIB_BAKEFILE}

# parses METADATA only when a version is read; importlib.metadata itself loads early via pydantic
DIST_METADATA = "email.parser"


@pytest.fixture(scope="module", params=list(BAKEFILES))
def project(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    project = tmp_path_factory.mktemp(f"version_{request.param}")
    (project / "bakefile.py").write_text(BAKEFILES[request.param])
    write_pyproject(project / PYTHON_PROJECT_DIR)
    return project


@pytest.mark.parametrize("args", [["hello"], ["--help"]], ids=["hello", "help"])
def test_bake_without_version_does_not_read_dist_metadata(project: Path, args: list[str]) -> None:
    # with no project root there is no project Python, so bake runs the bakefile in its own process
    run = run_traced([str(installed_command("bake")), *args], cwd=project, env=EAGER_IMPORTS)
    assert run.result.returncode == 0, run.result.stderr
    assert run.one("handover")["mode"] == "in_process"
    assert DIST_METADATA not in run.one("command_start")["modules"]
