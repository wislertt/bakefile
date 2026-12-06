import importlib.util
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from tests.utils.startup_trace import REPO_ROOT, TracedRun, installed_command, run_traced

BAKEFILE = """\
from bake import Bakebook, console

bakebook = Bakebook()


@bakebook.command()
def hello():
    console.echo("Hello launcher!")
"""

# uv would pick an active venv over the project's own .venv
_NO_ACTIVE_VENV = {"VIRTUAL_ENV": ""}


def _venv_python(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # a project .venv that reuses the repo's packages, so re-invocation needs no install
    project = tmp_path_factory.mktemp("launcher") / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text('[project]\nname = "p"\nversion = "0"\n')
    (project / "bakefile.py").write_text(BAKEFILE)
    venv = project / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    purelib = Path(sysconfig.get_path("purelib", vars={"base": str(venv), "platbase": str(venv)}))
    (purelib / "repo.pth").write_text(f"{sysconfig.get_path('purelib')}\n{REPO_ROOT / 'src'}\n")
    return project


@pytest.fixture(scope="module")
def reinvoked(project: Path) -> TracedRun:
    run = run_traced([str(installed_command("bake")), "hello"], cwd=project, env=_NO_ACTIVE_VENV)
    assert run.result.returncode == 0, run.result.stderr
    return run


_STDLIB_DIRS = {Path(sysconfig.get_path(key)).resolve() for key in ("stdlib", "platstdlib")}


def _is_stdlib(name: str) -> bool:
    top = name.partition(".")[0]
    if top in sys.stdlib_module_names or top in {"_bake_launcher", "__main__"}:
        return True
    # private helpers such as _sysconfigdata_* are not in stdlib_module_names
    spec = importlib.util.find_spec(top)
    origin = spec.origin if spec else None
    return origin is not None and Path(origin).resolve().parent in _STDLIB_DIRS


def _outside_stdlib(modules: list[str]) -> list[str]:
    return [name for name in modules if not _is_stdlib(name)]


def test_launcher_reinvokes_with_the_same_contract(reinvoked: TracedRun, project: Path) -> None:
    [argv] = reinvoked.subprocesses("reinvoke")

    assert argv == [str(_venv_python(project / ".venv")), "-P", "-m", "bake.cli.bake", "hello"]
    assert reinvoked.result.stdout.count("Hello launcher!") == 1
    assert reinvoked.one("launcher", "first")["path"] == "fast"


def test_launcher_first_process_loads_only_the_standard_library(reinvoked: TracedRun) -> None:
    handover = reinvoked.one("handover", "first")

    assert handover["mode"] == "reinvoke"
    assert _outside_stdlib(handover["modules"]) == []


def test_launcher_resolves_the_bakefile_in_the_first_process(
    reinvoked: TracedRun, project: Path
) -> None:
    resolved = reinvoked.one("resolved", "first")

    assert resolved["bakefile"] == str(project / "bakefile.py")
    assert len(reinvoked.uv_python_finds) == 1


def test_launcher_falls_back_to_bake_on_debug_verbosity(project: Path) -> None:
    run = run_traced(
        [str(installed_command("bake")), "-vv", "hello"], cwd=project, env=_NO_ACTIVE_VENV
    )

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello launcher!") == 1
    assert run.one("launcher", "first")["path"] == "fallback"
    assert "bake.cli.bake" in run.one("handover", "first")["modules"]
    assert len(run.subprocesses("reinvoke")) == 1
