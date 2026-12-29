import os
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _bake_launcher import script_env_cleanup, script_env_deletion
from _bake_launcher.script_env_deletion import delete_orphaned_envs, lock_folder
from tests.utils.interrupt import wait_until

remove_orphaned_script_envs = script_env_cleanup.remove_orphaned_script_envs

PATH_FILE = ".bakefile-path"
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows has no folder locks")


@pytest.fixture
def bucket(tmp_path: Path) -> Path:
    bucket = tmp_path / "uv-cache" / "environments-v2"
    bucket.mkdir(parents=True)
    return bucket


def _orphaned_env(bucket: Path, name: str = ".bake-orphaned-00000001") -> Path:
    env = bucket / name
    (env / "lib" / "package").mkdir(parents=True)
    (env / "lib" / "package" / "module.py").touch()
    (env / "pyvenv.cfg").touch()
    (env / PATH_FILE).write_bytes(os.fsencode(bucket.parent / "gone" / "bakefile.py"))
    return env


def test_deletes_only_what_the_cleanup_renamed(bucket: Path) -> None:
    orphaned = [_orphaned_env(bucket), _orphaned_env(bucket, ".bake-orphaned-00000002")]
    live = _orphaned_env(bucket, "bakefile-0000000000000000")
    unmarked = _orphaned_env(bucket, ".bake-orphaned-00000003")
    (unmarked / PATH_FILE).unlink()
    delete_orphaned_envs(str(bucket))
    assert not any(env.exists() for env in orphaned)
    assert (live / "lib" / "package" / "module.py").exists()
    assert (unmarked / "lib" / "package" / "module.py").exists()


def test_a_symlink_loses_only_itself(bucket: Path) -> None:
    outside = bucket.parent.parent / "outside"
    outside.mkdir()
    (outside / "file").touch()
    (outside / PATH_FILE).write_bytes(os.fsencode(outside / "gone.py"))
    orphaned = _orphaned_env(bucket)
    (orphaned / "link").symlink_to(outside, target_is_directory=True)
    (bucket / ".bake-orphaned-link").symlink_to(outside, target_is_directory=True)
    delete_orphaned_envs(str(bucket))
    assert not orphaned.exists()
    assert sorted(p.name for p in outside.iterdir()) == [PATH_FILE, "file"]


def test_what_cannot_be_deleted_keeps_its_path_file_for_a_later_run(
    bucket: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    orphaned = _orphaned_env(bucket)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", lambda *_args, **_kwargs: None)
        delete_orphaned_envs(str(bucket))
    assert (orphaned / PATH_FILE).exists()
    delete_orphaned_envs(str(bucket))
    assert not orphaned.exists()


def test_finishes_a_deletion_stopped_before_its_last_step(bucket: Path) -> None:
    empty = bucket / ".bake-orphaned-00000001"
    empty.mkdir()
    delete_orphaned_envs(str(bucket))
    assert not empty.exists()


def test_a_later_bake_run_restarts_an_interrupted_deletion(
    bucket: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(script_env_cleanup, "start_deletion", started.append)
    _orphaned_env(bucket)
    remove_orphaned_script_envs(bucket.parent)
    assert started == [[str(bucket)]]


@posix_only
def test_a_bake_run_starts_no_second_deletion_while_one_runs(
    bucket: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(script_env_cleanup, "start_deletion", started.append)
    _orphaned_env(bucket)
    lock = lock_folder(str(bucket), shared=False, wait=False)
    assert lock is not None
    try:
        remove_orphaned_script_envs(bucket.parent)
    finally:
        lock.close()
    assert started == []


@posix_only
def test_a_second_deletion_waits_for_the_running_one(bucket: Path) -> None:
    orphaned = _orphaned_env(bucket)
    running = lock_folder(str(bucket), shared=False, wait=False)
    assert running is not None
    argv = [sys.executable, "-I", "-S", script_env_deletion.__file__, str(bucket)]
    with subprocess.Popen(argv) as second:
        try:
            # it opens uv's lock file just before it waits for the folder
            assert wait_until((bucket.parent / ".lock").exists)
            with pytest.raises(subprocess.TimeoutExpired):
                second.wait(timeout=0.3)
            assert orphaned.exists()
        finally:
            running.close()
    assert not orphaned.exists()


def test_the_background_process_deletes_what_the_cleanup_renamed(bucket: Path) -> None:
    orphaned = _orphaned_env(bucket, "bakefile-1111111111111111")
    remove_orphaned_script_envs(bucket.parent)
    assert not orphaned.exists()
    deadline = time.monotonic() + 30
    while any(bucket.iterdir()) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not any(bucket.iterdir())


def test_the_script_deletes_from_every_bucket_it_is_given(
    bucket: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    orphaned = [_orphaned_env(bucket), _orphaned_env(bucket.with_name("environments-v3"))]
    script = script_env_deletion.__file__
    monkeypatch.setattr(sys, "argv", [script, *(str(env.parent) for env in orphaned)])
    runpy.run_path(script, run_name="__main__")
    assert not any(env.exists() for env in orphaned)


@posix_only
def test_a_lock_never_takes_the_number_of_a_closed_stdin(bucket: Path) -> None:
    stdin = os.dup(0)
    try:
        os.close(0)
        lock = lock_folder(str(bucket), shared=False, wait=False)
        with pytest.raises(OSError, match="Bad file descriptor"):
            os.fstat(0)
    finally:
        os.dup2(stdin, 0)
        os.close(stdin)
    assert lock is not None
    assert lock.fd is not None
    assert lock.fd > 2
    assert lock_folder(str(bucket), shared=False, wait=False) is None
    lock.close()


def test_a_missing_bucket_is_nothing_to_delete(tmp_path: Path) -> None:
    delete_orphaned_envs(str(tmp_path / "gone"))


@posix_only
def test_deletes_nothing_while_uv_prunes_the_cache(bucket: Path) -> None:
    import fcntl

    orphaned = _orphaned_env(bucket)
    with (bucket.parent / ".lock").open("w") as pruning:
        fcntl.flock(pruning, fcntl.LOCK_EX)
        delete_orphaned_envs(str(bucket))
        assert orphaned.exists()
    delete_orphaned_envs(str(bucket))
    assert not orphaned.exists()
