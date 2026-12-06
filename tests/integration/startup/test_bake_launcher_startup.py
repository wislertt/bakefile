import importlib.util
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from tests.utils.startup_trace import REPO_ROOT, TracedRun, installed_command, run_traced

BAKEFILE = """\
from bake import Bakebook, console


class Book(Bakebook):
    greeting: str = "hi"


bakebook = Book()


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
# site imports these before the launcher runs; a distro Python (Debian, Ubuntu) ships sitecustomize
_SITE_HOOKS = {"sitecustomize", "usercustomize"}


def _is_stdlib(name: str) -> bool:
    top = name.partition(".")[0]
    if top in sys.stdlib_module_names or top in {"_bake_launcher", "__main__", *_SITE_HOOKS}:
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


def test_launcher_first_process_loads_no_logging_without_verbose(reinvoked: TracedRun) -> None:
    modules = reinvoked.one("handover", "first")["modules"]

    assert [name for name in modules if name.partition(".")[0] == "logging"] == []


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


# the launcher entry run by the project's own interpreter, as a `bakefile` wrapper in .venv would
_BAKEFILE_IN_VENV = "import sys; from _bake_launcher.cli import bakefile; sys.exit(bakefile())"


def _using(project: Path) -> str:
    return f"Using: {project / 'bakefile.py'}"


@pytest.fixture(scope="module")
def bakefile_env(project: Path) -> TracedRun:
    run = run_traced(
        [str(installed_command("bakefile")), "env", "greeting"], cwd=project, env=_NO_ACTIVE_VENV
    )
    assert run.result.returncode == 0, run.result.stderr
    return run


def test_bakefile_env_reinvokes_the_bakefile_cli(bakefile_env: TracedRun, project: Path) -> None:
    [argv] = bakefile_env.subprocesses("reinvoke")

    python = str(_venv_python(project / ".venv"))
    assert argv == [python, "-P", "-m", "bake.cli.bakefile", "env", "greeting"]
    assert bakefile_env.result.stdout.splitlines() == ["hi"]
    assert bakefile_env.one("launcher", "first")["path"] == "fast"
    assert [line["role"] for line in bakefile_env.events("command_start")] == ["reinvoked"]


def test_bakefile_env_prints_using_once_from_the_first_process(
    bakefile_env: TracedRun, project: Path
) -> None:
    assert bakefile_env.result.stderr.splitlines() == [_using(project)]


def test_bakefile_env_first_process_loads_only_the_standard_library(
    bakefile_env: TracedRun,
) -> None:
    handover = bakefile_env.one("handover", "first")

    assert handover["mode"] == "reinvoke"
    assert _outside_stdlib(handover["modules"]) == []
    assert len(bakefile_env.uv_python_finds) == 1


def test_bf_is_the_same_launcher(bakefile_env: TracedRun, project: Path) -> None:
    run = run_traced(
        [str(installed_command("bf")), "env", "greeting"], cwd=project, env=_NO_ACTIVE_VENV
    )

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout == bakefile_env.result.stdout
    assert run.result.stderr == bakefile_env.result.stderr
    assert run.subprocesses("reinvoke") == bakefile_env.subprocesses("reinvoke")


def test_bakefile_export_reinvokes_the_bakefile_cli(project: Path) -> None:
    run = run_traced(
        [str(installed_command("bakefile")), "export", "-f", "json"],
        cwd=project,
        env=_NO_ACTIVE_VENV,
    )

    assert run.result.returncode == 0, run.result.stderr
    assert '"greeting"' in run.result.stdout
    assert run.result.stderr.count(_using(project)) == 1
    [argv] = run.subprocesses("reinvoke")
    assert argv[2:] == ["-m", "bake.cli.bakefile", "export", "-f", "json"]
    assert _outside_stdlib(run.one("handover", "first")["modules"]) == []


def test_bakefile_falls_back_to_bake_on_debug_verbosity(project: Path) -> None:
    run = run_traced(
        [str(installed_command("bakefile")), "-vv", "env", "greeting"],
        cwd=project,
        env=_NO_ACTIVE_VENV,
    )

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(_using(project)) == 1
    assert run.one("launcher", "first")["path"] == "fallback"
    assert len(run.subprocesses("reinvoke")) == 1


def test_bakefile_env_in_the_target_python_runs_in_one_process(project: Path) -> None:
    python = str(_venv_python(project / ".venv"))
    run = run_traced(
        [python, "-c", _BAKEFILE_IN_VENV, "env", "greeting"], cwd=project, env=_NO_ACTIVE_VENV
    )

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines() == ["hi"]
    assert run.result.stderr.count(_using(project)) == 1
    assert run.roles == {"first"}
    assert run.one("handover")["mode"] == "in_process"
    assert len(run.uv_python_finds) == 1


def test_bakefile_command_without_a_bakebook_runs_in_one_process(project: Path) -> None:
    run = run_traced(
        [str(installed_command("bakefile")), "which"], cwd=project, env=_NO_ACTIVE_VENV
    )

    assert run.result.returncode == 0, run.result.stderr
    assert run.roles == {"first"}
    assert run.subprocesses("reinvoke") == []
    assert run.one("launcher")["path"] == "fast"
    command_start = run.one("command_start")
    assert command_start["python"] == sys.executable
    assert "bake.cli.bakefile" in command_start["modules"]


def test_bakefile_which_reads_the_target_version_without_starting_bake(project: Path) -> None:
    run = run_traced(
        [str(installed_command("bakefile")), "which"], cwd=project, env=_NO_ACTIVE_VENV
    )

    assert run.result.returncode == 0, run.result.stderr
    assert "unable to query" not in run.result.stdout
    assert len({line["pid"] for line in run.lines}) == 1
