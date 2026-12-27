import errno
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from _bake_launcher import script_env_cleanup
from _bake_launcher.script_envs import count_script_envs

# taken at import: a fixture turns the cleanup off for every test
claim_script_env = script_env_cleanup.claim_script_env
remove_orphaned_script_envs = script_env_cleanup.remove_orphaned_script_envs
start_deletion = script_env_cleanup.start_deletion

PATH_FILE = ".bakefile-path"
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses the rename itself")


class Cache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.dir = root / "uv-cache"
        self.bucket = self.dir / "environments-v2"
        self.bakefile = root / "current" / "bakefile.py"
        self.bakefile.parent.mkdir()
        self.bakefile.touch()
        self.current = self.env("bakefile-0000000000000000")
        self.started: list[list[str]] = []

    def env(self, name: str, recorded: Path | str | None = None) -> Path:
        env = self.bucket / name
        (env / "bin").mkdir(parents=True)
        (env / "bin" / "python").touch()
        if recorded is not None:
            (env / PATH_FILE).write_bytes(os.fsencode(recorded))
        return env

    def orphaned_env(self, name: str = "bakefile-orphaned") -> Path:
        return self.env(name, self.root / "gone" / name / "bakefile.py")

    def clean_up(self) -> None:
        claim_script_env(self.current / "bin" / "python", self.bakefile, dry_run=False)
        remove_orphaned_script_envs(self.dir)

    def waiting(self) -> list[Path]:
        return [p for p in self.bucket.iterdir() if p.name.startswith(".bake-orphaned-")]


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Cache:
    cache = Cache(tmp_path.resolve())
    monkeypatch.setattr(script_env_cleanup, "start_deletion", cache.started.append)
    monkeypatch.setattr(script_env_cleanup, "_claimed", {})
    return cache


def test_records_the_bakefile_of_the_current_environment(cache: Cache) -> None:
    cache.clean_up()
    assert (cache.current / PATH_FILE).read_bytes() == os.fsencode(cache.bakefile)
    assert [p.name for p in cache.current.iterdir() if p.is_file()] == [PATH_FILE]
    assert cache.started == []


def test_records_the_physical_folder_that_uv_names_the_environment_by(cache: Cache) -> None:
    link = cache.root / "link"
    link.symlink_to(cache.bakefile.parent, target_is_directory=True)
    claim_script_env(cache.current / "bin" / "python", link / "bakefile.py", dry_run=False)
    assert (cache.current / PATH_FILE).read_bytes() == os.fsencode(cache.bakefile)


def test_leaves_a_python_outside_uvs_environments_alone(cache: Cache) -> None:
    python = cache.root / "project" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    claim_script_env(python, cache.bakefile, dry_run=False)
    assert not (python.parents[1] / PATH_FILE).exists()


def test_renames_an_orphaned_environment_and_starts_the_deletion(
    cache: Cache, caplog: pytest.LogCaptureFixture
) -> None:
    orphaned = [cache.orphaned_env("bakefile-1"), cache.orphaned_env("tasks-2")]
    with caplog.at_level(logging.INFO, logger="bake.launcher"):
        cache.clean_up()
    assert not any(env.exists() for env in orphaned)
    assert len(cache.waiting()) == 2
    assert count_script_envs(cache.dir, "bakefile") == 1
    assert cache.started == [[str(cache.bucket)]]
    assert caplog.messages == ["Removing 2 orphaned script environments in the background"]


def test_keeps_live_and_unmarked_environments(cache: Cache) -> None:
    other = cache.root / "other.py"
    other.touch()
    kept = [cache.env("bakefile-live", other), cache.env("bakefile-unmarked")]
    cache.clean_up()
    assert all(env.exists() for env in kept)
    assert cache.started == []


@pytest.mark.parametrize("recorded", ["", "gone/bakefile.py", "/gone\0/bakefile.py"])
def test_keeps_an_environment_whose_path_file_is_not_one_bake_wrote(
    cache: Cache, recorded: str
) -> None:
    env = cache.env("bakefile-odd", recorded)
    cache.clean_up()
    assert env.exists()


def test_keeps_the_environment_of_a_missing_bakefile_while_its_folder_stays(cache: Cache) -> None:
    folder = cache.root / "branch-without-a-bakefile"
    folder.mkdir()
    env = cache.env("bakefile-switched", folder / "bakefile.py")
    cache.clean_up()
    assert env.exists()
    folder.rmdir()
    cache.clean_up()
    assert not env.exists()


@pytest.mark.parametrize("code", [errno.EACCES, errno.EIO, errno.ENOTDIR, errno.ELOOP])
def test_keeps_an_environment_when_the_check_fails_with_another_error(
    cache: Cache, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    env = cache.orphaned_env()

    def lstat(path: str) -> None:
        raise OSError(code, os.strerror(code), path)

    monkeypatch.setattr(script_env_cleanup.os, "lstat", lstat)
    # the path file was read, so only the failed check keeps the environment
    cache.clean_up()
    monkeypatch.undo()
    assert env.exists()


@posix_only
def test_keeps_an_environment_whose_bakefile_is_in_an_unreadable_folder(cache: Cache) -> None:
    locked = cache.root / "locked"
    locked.mkdir()
    env = cache.env("bakefile-locked", locked / "inner" / "bakefile.py")
    locked.chmod(0)
    try:
        if os.access(locked, os.X_OK):
            pytest.skip("root reads every folder")
        cache.clean_up()
    finally:
        locked.chmod(0o700)
    assert env.exists()


def test_never_removes_the_current_environment(cache: Cache) -> None:
    cache.clean_up()
    shutil.rmtree(cache.bakefile.parent)
    cache.clean_up()
    assert cache.current.exists()


def test_never_removes_the_environment_this_process_runs_from(
    cache: Cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = cache.orphaned_env()
    monkeypatch.setattr(sys, "prefix", str(env))
    cache.clean_up()
    assert env.exists()


def test_never_follows_a_symlinked_environment_or_bucket(cache: Cache) -> None:
    gone = cache.root / "gone" / "bakefile.py"
    outside = cache.root / "outside"
    for folder in (outside / "env", outside / "bucket" / "bakefile-1"):
        folder.mkdir(parents=True)
        (folder / PATH_FILE).write_bytes(os.fsencode(gone))
    (cache.bucket / "bakefile-link").symlink_to(outside / "env", target_is_directory=True)
    (cache.dir / "environments-v9").symlink_to(outside / "bucket", target_is_directory=True)
    cache.clean_up()
    assert (cache.bucket / "bakefile-link").is_symlink()
    assert (outside / "env" / PATH_FILE).exists()
    assert (outside / "bucket" / "bakefile-1" / PATH_FILE).exists()
    assert cache.started == []


def test_a_file_named_like_a_bucket_does_not_stop_the_cleanup(cache: Cache) -> None:
    (cache.dir / "environments-v9").touch()
    orphaned = cache.orphaned_env()
    cache.clean_up()
    assert not orphaned.exists()
    assert cache.started == [[str(cache.bucket)]]


def test_goes_on_when_the_environment_in_use_was_deleted(cache: Cache) -> None:
    cache.clean_up()
    shutil.rmtree(cache.current)
    orphaned = cache.orphaned_env()
    remove_orphaned_script_envs(cache.dir)
    assert not orphaned.exists()


def test_a_refused_rename_keeps_the_environment_and_goes_on(
    cache: Cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_use, orphaned = cache.orphaned_env("bakefile-1"), cache.orphaned_env("bakefile-2")
    rename = os.rename

    def refuse(src: str, dst: str) -> None:
        if src == str(in_use):
            raise PermissionError(13, "in use", src)
        rename(src, dst)

    monkeypatch.setattr(script_env_cleanup.os, "rename", refuse)
    cache.clean_up()
    assert in_use.exists()
    assert not orphaned.exists()


@posix_only
def test_keeps_an_orphaned_environment_while_a_bake_runs_from_it(cache: Cache) -> None:
    env = cache.env("bakefile-running")
    gone = cache.root / "gone" / "bakefile.py"
    run = (
        "import sys; from pathlib import Path\n"
        "from _bake_launcher.script_env_cleanup import claim_script_env\n"
        "claim_script_env(Path(sys.argv[1]), Path(sys.argv[2]), dry_run=False)\n"
        "print('ready', flush=True); sys.stdin.read()\n"
    )
    argv = [sys.executable, "-c", run, str(env / "bin" / "python"), str(gone)]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
        assert running.stdout is not None
        assert running.stdout.readline().strip() == b"ready"
        cache.clean_up()
        assert env.exists()
        running.communicate()
    cache.clean_up()
    assert not env.exists()


def test_goes_on_when_the_path_cannot_be_recorded(
    cache: Cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    orphaned = cache.orphaned_env()

    def refuse(*_args: object) -> None:
        raise PermissionError(13, "read-only")

    monkeypatch.setattr(script_env_cleanup.os, "replace", refuse)
    cache.clean_up()
    assert not (cache.current / PATH_FILE).exists()
    assert not orphaned.exists()


def test_removes_an_orphaned_environment_without_an_environment_of_its_own(cache: Cache) -> None:
    orphaned = cache.orphaned_env()
    remove_orphaned_script_envs(cache.dir)
    assert not orphaned.exists()
    assert cache.started == [[str(cache.bucket)]]


@pytest.mark.parametrize("cache_dir", [None, Path("/gone/uv-cache")])
def test_a_missing_cache_is_nothing_to_remove(cache: Cache, cache_dir: Path | None) -> None:
    remove_orphaned_script_envs(cache_dir)
    assert cache.started == []


@pytest.mark.parametrize("variable", ["_BAKE_COMPLETE", "_BAKEFILE_COMPLETE"])
def test_a_tab_press_removes_and_records_nothing(
    cache: Cache, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    orphaned = cache.orphaned_env()
    monkeypatch.setenv(variable, "complete_zsh")
    cache.clean_up()
    assert orphaned.exists()
    assert not (cache.current / PATH_FILE).exists()


def test_keeps_an_environment_whose_folder_comes_back_after_the_scan(
    cache: Cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = cache.orphaned_env("bakefile-back")
    lock_folder = script_env_cleanup.lock_folder

    def bring_back_then_lock(folder: str, *, shared: bool, wait: bool) -> object:
        (cache.root / "gone" / "bakefile-back").mkdir(parents=True, exist_ok=True)
        return lock_folder(folder, shared=shared, wait=wait)

    monkeypatch.setattr(script_env_cleanup, "lock_folder", bring_back_then_lock)
    remove_orphaned_script_envs(cache.dir)
    assert (cache.root / "gone" / "bakefile-back").is_dir()
    assert env.exists()


@posix_only
def test_leaves_the_cache_alone_while_uv_prunes_it(cache: Cache) -> None:
    orphaned = cache.orphaned_env()
    import fcntl

    with (cache.dir / ".lock").open("w") as pruning:
        fcntl.flock(pruning, fcntl.LOCK_EX)
        cache.clean_up()
        assert orphaned.exists()
        assert cache.started == []
    cache.clean_up()
    assert not orphaned.exists()


def test_an_empty_folder_of_a_stopped_deletion_starts_the_deletion_again(cache: Cache) -> None:
    (cache.bucket / ".bake-orphaned-00000001").mkdir()
    cache.clean_up()
    assert cache.started == [[str(cache.bucket)]]


def test_a_file_named_like_a_stopped_deletion_starts_none(cache: Cache) -> None:
    file = cache.bucket / ".bake-orphaned-00000001"
    file.touch()
    cache.clean_up()
    assert file.exists()
    assert cache.started == []


@posix_only
def test_says_when_the_environment_in_use_cannot_be_locked(
    cache: Cache, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(script_env_cleanup, "lock_folder", lambda *_args, **_kwargs: None)
    with caplog.at_level(logging.DEBUG, logger="bake.launcher"):
        cache.clean_up()
    assert caplog.messages == [f"Could not lock the script environment {cache.current}"]


def test_a_dry_run_records_nothing(cache: Cache) -> None:
    claim_script_env(cache.current / "bin" / "python", cache.bakefile, dry_run=True)
    assert not (cache.current / PATH_FILE).exists()


def test_the_deletion_opens_no_window_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[dict[str, object]] = []

    def popen(_argv: list[str], **options: object) -> SimpleNamespace:
        started.append(options)
        return SimpleNamespace()

    windows = SimpleNamespace(
        Popen=popen,
        DEVNULL=subprocess.DEVNULL,
        DETACHED_PROCESS=0x00000008,
        CREATE_NEW_PROCESS_GROUP=0x00000200,
        CREATE_NO_WINDOW=0x08000000,
    )
    monkeypatch.setattr(script_env_cleanup, "subprocess", windows)
    monkeypatch.setattr(
        script_env_cleanup, "sys", SimpleNamespace(platform="win32", executable=sys.executable)
    )

    start_deletion(["bucket"])

    [options] = started
    # Windows ignores CREATE_NO_WINDOW next to DETACHED_PROCESS
    assert options["creationflags"] == windows.CREATE_NO_WINDOW | windows.CREATE_NEW_PROCESS_GROUP
