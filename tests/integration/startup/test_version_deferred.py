import sys
from pathlib import Path

import pytest

from tests.utils.startup_trace import EAGER_IMPORTS, installed_command, run_traced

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
    (project / "pyproject.toml").write_text('[project]\nname = "fixture"\nversion = "0.0.0"\n')
    (project / "bakefile.py").write_text(BAKEFILES[request.param])
    return project


@pytest.mark.parametrize("args", [["hello"], ["--help"]], ids=["hello", "help"])
def test_bake_without_version_does_not_read_dist_metadata(project: Path, args: list[str]) -> None:
    # uv python find picks the active venv, so bake runs the bakefile in its own process
    run = run_traced(
        [str(installed_command("bake")), *args],
        cwd=project,
        env={"VIRTUAL_ENV": sys.prefix, **EAGER_IMPORTS},
    )
    assert run.result.returncode == 0, run.result.stderr
    assert run.one("handover")["mode"] == "in_process"
    assert DIST_METADATA not in run.one("command_start")["modules"]
