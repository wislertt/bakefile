import os
import shutil
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from _bake_launcher.uv import find_uv_bin
from tests.utils.startup_trace import (
    NO_ACTIVE_VENV,
    installed_command,
    project_with_repo_venv,
    run_traced,
    venv_python,
)

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows takes no uv lock")

BAKEFILE = """\
import sys

from bake import Bakebook, console

bakebook = Bakebook()


@bakebook.command()
def hello():
    console.echo("Hello cleanup!")


@bakebook.command()
def wait():
    print("waiting", flush=True)
    sys.stdin.read()
"""

SCRIPT = "# /// script\n# dependencies = []\n# ///\n"

CLAIM = """\
import sys
from pathlib import Path

from _bake_launcher.script_env_cleanup import claim_script_env

claim_script_env(Path(sys.argv[1]), Path(sys.argv[2]), dry_run=False)
"""

CLAIM_AND_REINVOKE = (
    CLAIM
    + """
import os

from _bake_launcher.reinvoke import run_cli

sys.exit(
    run_cli(Path(sys.argv[3]), "bake.cli.bake", sys.argv[4:], env=dict(os.environ), cwd=None)
)
"""
)

PAUSED_DELETION = """\
import sys

from _bake_launcher import script_env_deletion

delete = script_env_deletion._delete


def paused(env):
    print("deleting", flush=True)
    sys.stdin.readline()
    delete(env)


script_env_deletion._delete = paused
script_env_deletion.delete_orphaned_envs(sys.argv[1])
"""


@pytest.fixture
def uv_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache = tmp_path.resolve() / "uv-cache"
    monkeypatch.setenv("UV_CACHE_DIR", str(cache))
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    return cache


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return project_with_repo_venv(tmp_path / "project", {"bakefile.py": BAKEFILE})


def _uv(*args: str) -> list[str]:
    return [find_uv_bin(), *args]


def _script_env(folder: Path) -> Path:
    folder.mkdir()
    script = folder / "bakefile.py"
    script.write_text(SCRIPT)
    subprocess.run(_uv("sync", "--script", str(script), "--offline"), check=True)
    found = subprocess.run(
        _uv("python", "find", "--script", str(script)), check=True, capture_output=True, text=True
    )
    python = Path(found.stdout.strip())
    subprocess.run([sys.executable, "-c", CLAIM, str(python), str(script)], check=True)
    return python.parents[1]


def _bake_hello(project: Path, *options: str) -> str:
    argv = [str(installed_command("bake")), *options, "hello"]
    run = run_traced(argv, cwd=project, env=NO_ACTIVE_VENV)
    assert run.result.returncode == 0, run.result.stderr
    assert "Hello cleanup!" in run.result.stdout
    return run.result.stderr


def _wait_until_deleted(uv_cache: Path) -> None:
    deadline = time.monotonic() + 30
    while list(uv_cache.glob("environments-v*/.bake-orphaned-*")):
        assert time.monotonic() < deadline, "the background deletion left an environment"
        time.sleep(0.05)


@pytest.mark.parametrize(
    ("options", "says_so"), [((), False), (("-vv",), True)], ids=["launcher", "bake"]
)
def test_bake_deletes_an_orphaned_uv_environment_and_keeps_a_live_one(
    tmp_path: Path, uv_cache: Path, project: Path, options: tuple[str, ...], says_so: bool
) -> None:
    live = _script_env(tmp_path / "live")
    orphaned = _script_env(tmp_path / "deleted-worktree")
    shutil.rmtree(tmp_path / "deleted-worktree")

    err = _bake_hello(project, *options)

    assert ("Removing 1 orphaned script environment in the background" in err) is says_so
    assert not orphaned.exists()
    _wait_until_deleted(uv_cache)
    assert [env.name for env in live.parent.iterdir() if env.is_dir()] == [live.name]
    subprocess.run([venv_python(live), "-c", ""], check=True)


def test_bake_deletes_an_orphaned_environment_of_a_relative_uv_cache(
    tmp_path: Path, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uv_cache = project.resolve() / ".uv-cache"
    monkeypatch.setenv("UV_CACHE_DIR", str(uv_cache))
    orphaned = _script_env(tmp_path / "deleted-worktree")
    shutil.rmtree(tmp_path / "deleted-worktree")
    monkeypatch.setenv("UV_CACHE_DIR", uv_cache.name)

    _bake_hello(project)

    assert not orphaned.exists()
    _wait_until_deleted(uv_cache)


def _folder_with_an_unsynced_bakefile(folder: Path) -> Path:
    folder.mkdir()
    # a header must list bakefile, and an empty wheel of it needs no network
    wheel = folder / "bakefile-0-py3-none-any.whl"
    info = "bakefile-0.dist-info"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(f"{info}/METADATA", "Metadata-Version: 2.1\nName: bakefile\nVersion: 0\n")
        archive.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nTag: py3-none-any\n")
        archive.writestr(f"{info}/RECORD", "")
    (folder / "bakefile.py").write_text(
        '# /// script\n# dependencies = ["bakefile"]\n'
        f'# [tool.uv.sources]\n# bakefile = {{ path = "{wheel.name}" }}\n# ///\n'
    )
    return folder


@pytest.mark.parametrize(
    "argv",
    [("bake", "hello"), ("bakefile", "export"), ("bakefile", "find-python")],
    ids=["launcher-bake", "launcher-bakefile", "find_python_path"],
)
def test_a_run_records_its_own_environment_while_another_bakefiles_is_active(
    tmp_path: Path, uv_cache: Path, argv: tuple[str, ...]
) -> None:
    active = _script_env(tmp_path / "active")
    own = _folder_with_an_unsynced_bakefile(tmp_path / "own")

    # the empty bakefile package runs no task, but the environment is recorded before that
    command = [str(installed_command(argv[0])), *argv[1:]]
    run_traced(command, cwd=own, env={"VIRTUAL_ENV": str(active)})

    recorded = {
        file.parent: Path(os.fsdecode(file.read_bytes()))
        for file in uv_cache.glob("environments-v*/*/.bakefile-path")
    }
    assert recorded.pop(active) == (tmp_path / "active" / "bakefile.py").resolve()
    assert list(recorded.values()) == [(own / "bakefile.py").resolve()]


def test_a_sync_that_makes_no_environment_leaves_the_active_one_to_its_bakefile(
    tmp_path: Path, uv_cache: Path
) -> None:
    _ = uv_cache
    active = _script_env(tmp_path / "active")
    own = _folder_with_an_unsynced_bakefile(tmp_path / "own")

    command = [str(installed_command("bakefile")), "sync", "--dry-run"]
    run = run_traced(command, cwd=own, env={"VIRTUAL_ENV": str(active)})

    assert run.result.returncode == 0, run.result.stderr
    recorded = Path(os.fsdecode((active / ".bakefile-path").read_bytes()))
    assert recorded == (tmp_path / "active" / "bakefile.py").resolve()


def _claim_and_reinvoke(env: Path, bakefile: Path, project: Path, task: str) -> list[str]:
    return [
        *(sys.executable, "-c", CLAIM_AND_REINVOKE),
        *(str(venv_python(env)), str(bakefile), str(venv_python(project / ".venv")), task),
    ]


@posix_only
def test_a_task_runs_when_bake_starts_with_stdin_closed(
    tmp_path: Path, uv_cache: Path, project: Path
) -> None:
    _ = uv_cache
    env = _script_env(tmp_path / "live")
    argv = _claim_and_reinvoke(env, tmp_path / "live" / "bakefile.py", project, "hello")
    closed = ["sh", "-c", 'exec "$@" <&-', "sh", *argv]
    run = subprocess.run(closed, cwd=project, capture_output=True, text=True, check=False)
    assert (run.returncode, run.stdout) == (0, "Hello cleanup!\n"), run.stderr


@pytest.fixture
def waiting_bake(tmp_path: Path, uv_cache: Path, project: Path) -> Iterator[Path]:
    _ = uv_cache
    env = _script_env(tmp_path / "in-use")
    argv = _claim_and_reinvoke(env, tmp_path / "in-use" / "bakefile.py", project, "wait")
    with subprocess.Popen(
        argv, cwd=project, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as launcher:
        assert launcher.stdout is not None
        assert launcher.stdout.readline().strip() == b"waiting"
        launcher.kill()
        yield env


@posix_only
def test_a_task_keeps_its_environment_when_only_its_launcher_is_killed(
    tmp_path: Path, waiting_bake: Path, project: Path
) -> None:
    shutil.rmtree(tmp_path / "in-use")

    _bake_hello(project)

    assert waiting_bake.exists()


@posix_only
def test_uv_cache_prune_waits_for_a_running_deletion_and_passes(
    tmp_path: Path, uv_cache: Path
) -> None:
    env = _script_env(tmp_path / "deleted-worktree")
    os.rename(env, env.with_name(".bake-orphaned-00000001"))
    argv = [sys.executable, "-c", PAUSED_DELETION, str(env.parent)]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as deletion:
        assert deletion.stdout is not None
        assert deletion.stdout.readline().strip() == b"deleting"
        with subprocess.Popen(_uv("cache", "prune"), stderr=subprocess.PIPE) as prune:
            with pytest.raises(subprocess.TimeoutExpired):
                prune.wait(timeout=1)
            deletion.communicate(b"\n")
            _, err = prune.communicate(timeout=30)

    assert deletion.returncode == 0
    assert prune.returncode == 0, err
    assert not list(uv_cache.glob("environments-v*/.bake-orphaned-*"))
