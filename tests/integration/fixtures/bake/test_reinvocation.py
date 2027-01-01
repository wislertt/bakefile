import json
import shutil
import sys
import sysconfig
import textwrap
from pathlib import Path

import pytest

from bake.ui import run
from bake.ui.logger import find_log, has_messages_in_logs, parse_pretty_log, strip_ansi
from bake.ui.look import ASCII_MARKS, UNICODE_MARKS
from bake.utils import ENV__BAKE_PROJECT_SYNCED, ENV__BAKE_REINVOKED
from tests.utils.startup_trace import (
    NO_ACTIVE_VENV,
    REPO_ROOT,
    installed_command,
    project_with_repo_venv,
    run_traced,
    venv_python,
)


def test_reinvocation_actually_switches_python(
    uv_project_folder_with_deps: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reinvoking_msg = "Re-invoking with detected Python:"
    _marker_set_msg = "Re-invocation marker set, skipping Python check"

    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    result = run(["bake", "-vvv", "test-dep"], cwd=uv_project_folder_with_deps, capture_output=True)
    assert result.returncode == 0
    assert "0 -> 1 -> 2" in strip_ansi(result.stdout).strip()

    logs = parse_pretty_log(result.stderr)
    assert has_messages_in_logs(
        logs,
        [_reinvoking_msg, _marker_set_msg],
    )

    reinvoking_msg = find_log(logs, _reinvoking_msg)
    reinvoked_msg = find_log(logs, _marker_set_msg)

    # Verify that the reinvoked process is using the target Python we switched to
    assert reinvoked_msg["sys.executable"] == reinvoking_msg["target_python"]

    result = run(
        ["bakefile", "-vvv"], check=False, cwd=uv_project_folder_with_deps, capture_output=True
    )
    # Exit code 1 because no subcommand provided (shows help)
    assert result.returncode == 1
    logs = parse_pretty_log(result.stderr)
    resolved_bakefile_msg = find_log(logs, "Resolve bakefile path:")
    bakefile_path = Path(resolved_bakefile_msg["bakefile_path"])
    assert "--chdir" in result.stdout and "-C" in result.stdout
    assert bakefile_path.exists()
    assert bakefile_path.is_file()
    assert uv_project_folder_with_deps.as_posix() in bakefile_path.as_posix()


def test_reinvocation_self_heals_corrupted_script_env(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A gutted script env (interpreter present, packages gone) must self-heal
    instead of failing forever with ModuleNotFoundError."""
    _ = isolate_virtual_env
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    uv_cache = tmp_path / "uv-cache"
    monkeypatch.setenv("UV_CACHE_DIR", str(uv_cache))

    # sys.executable is the repo venv Python; reinvoke must switch to the script env.
    # (PATH `bake` may be a released install without the code under test.)
    def run_bake():
        return run(
            [sys.executable, "-m", "bake.cli.bake", "-vvv", "--help"],
            cwd=empty_project_folder,
            capture_output=True,
        )

    # First run creates the script env and the frozen lock
    result = run_bake()
    assert result.returncode == 0
    env_dirs = list((uv_cache / "environments-v2").glob("bakefile-*"))
    assert env_dirs, "expected uv script env under isolated cache"
    # POSIX: <env>/lib/python3.X/site-packages; Windows: <env>/Lib/site-packages
    site_packages = next(
        candidate
        for pattern in ("lib/python*/site-packages", "Lib/site-packages")
        for candidate in env_dirs[0].glob(pattern)
    )
    assert (empty_project_folder / "bakefile.py.lock").exists()

    # Gut the env: keep the interpreter, drop every installed package
    site_packages.rename(site_packages.with_name("site-packages.corrupt"))

    # uv's own sync refills it before the switch, so the run never meets the broken env
    result = run_bake()
    assert result.returncode == 0
    assert "is broken" not in strip_ansi(result.stderr)
    assert (site_packages / "bake").is_dir()


def test_reinvocation_heals_a_script_env_missing_a_dependency(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolate_virtual_env
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    uv_cache = tmp_path / "uv-cache"
    monkeypatch.setenv("UV_CACHE_DIR", str(uv_cache))

    def run_bake():
        return run(
            [sys.executable, "-m", "bake.cli.bake", "--help"],
            cwd=empty_project_folder,
            capture_output=True,
            check=False,
        )

    assert run_bake().returncode == 0
    env_dir = next((uv_cache / "environments-v2").glob("bakefile-*"))
    site_packages = next(
        candidate
        for pattern in ("lib/python*/site-packages", "Lib/site-packages")
        for candidate in env_dir.glob(pattern)
    )
    # the dist-info stays, so uv sync trusts it and the run fails on import
    shutil.rmtree(site_packages / "rich")

    result = run_bake()
    assert result.returncode == 0
    err = strip_ansi(result.stderr)
    assert "cannot import bake.cli.bake). Re-syncing." in err
    assert "Re-invoked CLI failed" not in err

    result = run_bake()
    assert result.returncode == 0
    assert "Re-syncing" not in strip_ansi(result.stderr)


def test_reinvocation_keeps_invocation_dir_from_subfolder(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolate_virtual_env
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    bakefile_path = empty_project_folder / "bakefile.py"
    bakefile_path.write_text(
        bakefile_path.read_text()
        + textwrap.dedent("""

            from pathlib import Path

            from bake import Context


            @bakebook.command()
            def identity(ctx: Context) -> None:
                print(f"cwd={Path.cwd()}")
                print(f"invocation_dir={ctx.invocation_dir}")
        """)
    )
    nested = empty_project_folder / "a" / "b"
    nested.mkdir(parents=True)

    result = run(
        [sys.executable, "-m", "bake.cli.bake", "-vvv", "identity"],
        cwd=nested,
        capture_output=True,
    )

    assert result.returncode == 0, result.stderr
    logs = parse_pretty_log(result.stderr)
    assert has_messages_in_logs(logs, ["Re-invoking with detected Python:"])
    out = strip_ansi(result.stdout)
    assert f"cwd={empty_project_folder.resolve()}" in out
    assert f"invocation_dir={nested.resolve()}" in out


def test_reinvocation_runs_global_bakefile_from_unrelated_dir(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    _ = isolate_virtual_env
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    monkeypatch.setenv("BAKE_CONFIG_DIR", str(empty_project_folder))
    bakefile_path = empty_project_folder / "bakefile.py"
    bakefile_path.write_text(
        bakefile_path.read_text()
        + textwrap.dedent("""

            from pathlib import Path

            from bake import Context


            @bakebook.command()
            def identity(ctx: Context) -> None:
                print(f"file={__file__}")
                print(f"cwd={Path.cwd()}")
                print(f"invocation_dir={ctx.invocation_dir}")
        """)
    )
    unrelated = tmp_path_factory.mktemp("unrelated")

    result = run(
        [sys.executable, "-m", "bake.cli.bake", "-vvv", "-g", "identity"],
        cwd=unrelated,
        capture_output=True,
    )

    assert result.returncode == 0, result.stderr
    logs = parse_pretty_log(result.stderr)
    assert has_messages_in_logs(logs, ["Re-invoking with detected Python:"])
    out = strip_ansi(result.stdout)
    assert f"file={bakefile_path.resolve()}" in out
    assert f"cwd={empty_project_folder.resolve()}" in out
    assert f"invocation_dir={unrelated.resolve()}" in out


@pytest.mark.parametrize("use_global", [True, False], ids=["global", "subfolder"])
def test_reinvocation_ignores_cwd_package_shadowing_bakefile_namespace_import(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    use_global: bool,
) -> None:
    _ = isolate_virtual_env
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    bakefile_path = empty_project_folder / "bakefile.py"
    # Namespace package (no __init__.py) beside the bakefile
    namespace_dir = empty_project_folder / "src" / "python"
    namespace_dir.mkdir(parents=True)
    (namespace_dir / "x.py").write_text(
        textwrap.dedent("""
            import json
            import sys

            from bake import Bakebook, Context

            bakebook = Bakebook()


            @bakebook.command()
            def identity(ctx: Context) -> None:
                print(f"invocation_dir={ctx.invocation_dir}")
                print(f"sys_path={json.dumps(sys.path)}")
        """)
    )
    header, _ = bakefile_path.read_text().split("# ///\n", 1)
    bakefile_path.write_text(header + "# ///\n\nfrom src.python.x import bakebook\n")

    if use_global:
        monkeypatch.setenv("BAKE_CONFIG_DIR", str(empty_project_folder))
        cwd = tmp_path_factory.mktemp("unrelated")
        args = ["-g", "identity"]
    else:
        cwd = empty_project_folder / "sub"
        args = ["identity"]
    # Regular package in cwd that would shadow the bakefile's namespace `src`
    (cwd / "src").mkdir(parents=True)
    (cwd / "src" / "__init__.py").write_text("")

    result = run(
        [sys.executable, "-m", "bake.cli.bake", "-vvv", *args],
        cwd=cwd,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    logs = parse_pretty_log(result.stderr)
    assert has_messages_in_logs(logs, ["Re-invoking with detected Python:"])
    out = strip_ansi(result.stdout)
    assert f"invocation_dir={cwd.resolve()}" in out
    sys_path_line = next(line for line in out.splitlines() if line.startswith("sys_path="))
    sys_path = json.loads(sys_path_line.removeprefix("sys_path="))
    # "" means the process cwd, which is the bakefile dir by the time the command runs
    assert "" not in sys_path
    assert cwd.resolve() not in [Path(entry).resolve() for entry in sys_path]


def test_reinvocation_traces_both_processes(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolate_virtual_env
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "uv-cache"))

    traced = run_traced([str(installed_command("bake")), "--help"], cwd=empty_project_folder)

    assert traced.result.returncode == 0, traced.result.stderr
    assert traced.roles == {"first", "reinvoked"}
    assert len(traced.subprocesses("reinvoke")) == 1
    assert traced.one("handover", role="first")["mode"] == "reinvoke"
    assert traced.events("command_start", role="first") == []
    assert traced.one("command_start", role="reinvoked")["prefix"] != sys.prefix
    resolved = traced.one("resolved", role="reinvoked")
    assert Path(resolved["bakefile"]).resolve() == (empty_project_folder / "bakefile.py").resolve()


def test_nested_bake_in_another_bakefile_dir_switches_to_its_own_python(
    empty_project_folder: Path,
    isolate_virtual_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = isolate_virtual_env
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    bakefile_path = empty_project_folder / "bakefile.py"
    base = bakefile_path.read_text()
    inner = empty_project_folder / "inner"
    inner.mkdir()
    (inner / "bakefile.py").write_text(
        base
        + textwrap.dedent("""

            import sys


            @bakebook.command()
            def where() -> None:
                print(f"inner={sys.executable}")
        """)
    )
    # uv keys script envs by their dependencies, so a different list gets its own Python
    run(["bakefile", "add", "rich"], cwd=inner)
    # a raw subprocess inherits os.environ as is, unlike ctx.run which strips _BAKE_*
    bakefile_path.write_text(
        base
        + textwrap.dedent("""

            import subprocess
            import sys


            @bakebook.command()
            def nested() -> None:
                print(f"outer={sys.executable}", flush=True)
                subprocess.run(
                    [sys.executable, "-m", "bake.cli.bake", "where"], cwd="inner", check=True
                )
        """)
    )

    result = run(
        [sys.executable, "-m", "bake.cli.bake", "nested"],
        cwd=empty_project_folder,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    lines = strip_ansi(result.stdout).splitlines()
    outer = next(line for line in lines if line.startswith("outer=")).removeprefix("outer=")
    inner_python = next(line for line in lines if line.startswith("inner=")).removeprefix("inner=")
    assert outer != sys.executable
    assert inner_python not in (outer, sys.executable)


_TOOLKIT_PYPROJECT = """\
[project]
name = "toolkit"
version = "{version}"
requires-python = ">=3.11"

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"
"""

_USES_TOOLKIT = """\
from bake import Bakebook, console
from toolkit import added_in_2

bakebook = Bakebook()


@bakebook.command()
def hello():
    console.echo(f"toolkit={added_in_2}")
"""


def _write_toolkit(project: Path, version: str, code: str) -> None:
    package = project / "toolkit" / "src" / "toolkit"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text(code)
    (project / "toolkit" / "pyproject.toml").write_text(_TOOLKIT_PYPROJECT.format(version=version))


@pytest.fixture
def upgraded_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, value in {"UV_OFFLINE": "1", **NO_ACTIVE_VENV}.items():
        monkeypatch.setenv(name, value)
    project = project_with_repo_venv(tmp_path / "project", {"bakefile.py": _USES_TOOLKIT})
    (project / "pyproject.toml").write_text(
        '[project]\nname = "p"\nversion = "0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["toolkit"]\n\n[tool.uv.sources]\ntoolkit = { path = "toolkit" }\n'
    )
    _write_toolkit(project, "1", "")
    run(["uv", "sync", "--inexact"], cwd=project, capture_output=True)
    _write_toolkit(project, "2", 'added_in_2 = "new"\n')
    run(["uv", "lock"], cwd=project, capture_output=True)
    return project


@pytest.mark.parametrize("starts_in_the_project_env", [False, True])
def test_the_first_bake_after_an_upgrade_runs_on_the_synced_packages(
    upgraded_lock: Path, starts_in_the_project_env: bool
) -> None:
    python = venv_python(upgraded_lock / ".venv") if starts_in_the_project_env else sys.executable

    traced = run_traced([str(python), "-m", "bake.cli.bake", "hello"], cwd=upgraded_lock)

    assert traced.result.returncode == 0, traced.result.stderr
    assert traced.result.stdout.count("toolkit=new") == 1


def test_a_marker_leaked_from_another_project_does_not_stop_the_sync(
    upgraded_lock: Path, tmp_path: Path
) -> None:
    traced = run_traced(
        [sys.executable, "-m", "bake.cli.bake", "hello"],
        cwd=upgraded_lock,
        env={ENV__BAKE_PROJECT_SYNCED: str(tmp_path / "other")},
    )

    assert traced.result.returncode == 0, traced.result.stderr
    assert traced.result.stdout.count("toolkit=new") == 1


def test_an_import_the_sync_cannot_fix_fails_once_with_one_sync(upgraded_lock: Path) -> None:
    bakefile = upgraded_lock / "bakefile.py"
    bakefile.write_text(bakefile.read_text().replace("added_in_2", "added_in_3"))

    traced = run_traced([sys.executable, "-m", "bake.cli.bake", "hello"], cwd=upgraded_lock)

    assert traced.result.returncode == 1
    err = strip_ansi(traced.result.stderr)
    assert err.count("Failed to load bakebook after dependency sync") == 1
    assert err.count("cannot import name 'added_in_3'") == 1
    # a child whose stdout is not UTF-8 (a Windows pipe before Python 3.15) prints ASCII marks
    finished = tuple(f"{marks.ok} uv sync " for marks in (UNICODE_MARKS, ASCII_MARKS))
    assert [line.startswith(finished) for line in err.splitlines()].count(True) == 1


_SHOWS_ITS_ENV = """\
import sys

from bake import Bakebook, console
{extra_import}

bakebook = Bakebook()


@bakebook.command()
def env():
    console.echo(f"env={{sys.prefix}}", soft_wrap=True)
"""


def _nested_project(tmp_path: Path, *, parent_extra: str = "", extra_import: str = "") -> Path:
    parent = project_with_repo_venv(tmp_path / "parent", {})
    (parent / "pyproject.toml").write_text(
        '[project]\nname = "parent"\nversion = "0"\nrequires-python = ">=3.11"\n' + parent_extra
    )
    child = parent / "child"
    # the venv that the sync makes gets this repo's packages from the toolkit, offline
    _write_toolkit(child, "2", 'added_in_2 = "new"\n')
    toolkit = child / "toolkit"
    with (toolkit / "pyproject.toml").open("a") as file:
        file.write('\n[tool.uv.build-backend]\ndata = { purelib = "purelib" }\n')
    (toolkit / "purelib").mkdir()
    (toolkit / "purelib" / "repo.pth").write_text(
        f"{sysconfig.get_path('purelib')}\n{REPO_ROOT / 'src'}\n"
    )
    (child / "pyproject.toml").write_text(
        '[project]\nname = "child"\nversion = "0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["toolkit"]\n\n[tool.uv.sources]\ntoolkit = { path = "toolkit" }\n'
    )
    # the repo's compiled packages load only on the repo's Python version
    (child / ".python-version").write_text(f"{sys.version_info.major}.{sys.version_info.minor}\n")
    (child / "bakefile.py").write_text(_SHOWS_ITS_ENV.format(extra_import=extra_import))
    run(["uv", "lock"], cwd=child, capture_output=True)
    return child


def _env_of_first_bake(project: Path) -> Path:
    traced = run_traced([sys.executable, "-m", "bake.cli.bake", "env"], cwd=project)

    assert traced.result.returncode == 0, traced.result.stderr
    [env] = [
        line.removeprefix("env=")
        for line in strip_ansi(traced.result.stdout).splitlines()
        if line.startswith("env=")
    ]
    return Path(env).resolve()


@pytest.fixture
def uv_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {"UV_OFFLINE": "1", **NO_ACTIVE_VENV}.items():
        monkeypatch.setenv(name, value)


@pytest.mark.usefixtures("uv_offline")
def test_the_first_bake_in_a_nested_project_runs_on_the_env_its_sync_made(tmp_path: Path) -> None:
    child = _nested_project(tmp_path, extra_import="from toolkit import added_in_2 as _")

    assert _env_of_first_bake(child) == (child / ".venv").resolve()


@pytest.mark.usefixtures("uv_offline")
def test_the_first_bake_in_a_workspace_member_stays_on_the_shared_env(tmp_path: Path) -> None:
    child = _nested_project(
        tmp_path,
        parent_extra='\n[tool.uv.workspace]\nmembers = ["child"]\n',
        extra_import="from toolkit import added_in_2 as _",
    )

    assert _env_of_first_bake(child) == (child.parent / ".venv").resolve()
    assert not (child / ".venv").exists()


@pytest.mark.usefixtures("uv_offline")
def test_a_nested_project_that_needs_no_sync_stays_on_its_parents_env(tmp_path: Path) -> None:
    child = _nested_project(tmp_path)

    assert _env_of_first_bake(child) == (child.parent / ".venv").resolve()
    assert not (child / ".venv").exists()


_BAKEFILE_PYPROJECT = """\
[project]
name = "bakefile"
version = "{version}"
requires-python = ">=3.11"

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-name = {modules}
"""

# all that the other release has, so whatever this bakefile imports after the sync is gone
_OTHER_RELEASE_CLI = """\
import sys

if __name__ == "__main__":
    print(f"other release ran {sys.argv[1]}")
    sys.exit(5 if sys.argv[1] == "fail" else 0)
"""


def _lock_other_release(project: Path, version: str, files: dict[str, str]) -> None:
    source = project / "bakefile"
    this_release = ["_bake_launcher", "bake"]
    for name in this_release:
        shutil.copytree(
            REPO_ROOT / "src" / name,
            source / "src" / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    pyproject = source / "pyproject.toml"
    pyproject.write_text(_BAKEFILE_PYPROJECT.format(version="1", modules=json.dumps(this_release)))
    run(["uv", "sync", "--inexact"], cwd=project, capture_output=True)

    shutil.rmtree(source / "src")
    for name, code in files.items():
        path = source / "src" / "bake" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
    pyproject.write_text(_BAKEFILE_PYPROJECT.format(version=version, modules='["bake"]'))
    run(["uv", "lock"], cwd=project, capture_output=True)


@pytest.fixture
def bakefile_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, value in {"UV_OFFLINE": "1", **NO_ACTIVE_VENV}.items():
        monkeypatch.setenv(name, value)
    project = project_with_repo_venv(
        tmp_path / "project", {"bakefile.py": "import missing_until_the_sync\n"}
    )
    # the repo's dependencies, but not its src: this bakefile has to be the copy the sync replaces
    [repo_pth] = (project / ".venv").rglob("repo.pth")
    repo_pth.write_text(f"{sysconfig.get_path('purelib')}\n")
    (project / "pyproject.toml").write_text(
        '[project]\nname = "p"\nversion = "0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["bakefile"]\n\n[tool.uv.sources]\nbakefile = { path = "bakefile" }\n'
    )
    return project


@pytest.mark.parametrize(
    ("version", "command", "exit_code"), [("0", "hello", 0), ("2", "hello", 0), ("0", "fail", 5)]
)
def test_a_sync_that_replaces_bakefile_restarts_on_the_other_release(
    bakefile_project: Path, version: str, command: str, exit_code: int
) -> None:
    _lock_other_release(
        bakefile_project, version, {"__init__.py": "", "cli/bake.py": _OTHER_RELEASE_CLI}
    )

    traced = run_traced([sys.executable, "-m", "bake.cli.bake", command], cwd=bakefile_project)

    assert traced.result.returncode == exit_code, traced.result.stderr
    assert traced.result.stdout.count(f"other release ran {command}") == 1
    assert "Traceback" not in traced.result.stderr


def test_a_sync_that_installs_a_broken_bakefile_ends_with_the_repair_hint(
    bakefile_project: Path,
) -> None:
    _lock_other_release(bakefile_project, "0", {"__init__.py": ""})

    # started like the installed command, since an outer bake would print the same hint
    python = str(venv_python(bakefile_project / ".venv"))
    start = "from _bake_launcher.cli import bake; bake()"
    traced = run_traced([python, "-c", start, "hello"], cwd=bakefile_project)

    assert traced.result.returncode == 1
    err = strip_ansi(traced.result.stderr)
    assert "Re-invoked CLI failed: the project environment" in err
    # the restart itself did not fail: that traceback would start from this error
    assert "ProjectSyncedError" not in err
