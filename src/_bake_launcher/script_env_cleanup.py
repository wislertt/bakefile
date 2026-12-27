import os
import subprocess
import sys
from pathlib import Path

from _bake_launcher import script_env_deletion
from _bake_launcher.script_env_deletion import (
    ORPHANED_PREFIX,
    PATH_FILE,
    Lock,
    is_direct_child,
    is_stopped_deletion,
    lock_folder,
    recorded_path,
    share_uv_cache,
)
from _bake_launcher.script_envs import ENVIRONMENTS_BUCKET_PREFIX
from _bake_launcher.target_python import logger

# Python also reports an offline Windows share as not found, with another winerror
_WINDOWS_NOT_FOUND = (2, 3)

# the environments this process uses, locked until it ends
_claimed: dict[str, Lock | None] = {}


def claimed_lock_fds() -> tuple[int, ...]:
    return tuple(lock.fd for lock in _claimed.values() if lock and lock.fd is not None)


def claim_script_env(python: Path, bakefile_path: Path, *, dry_run: bool) -> None:
    env = python.parent.parent
    if not env.parent.name.startswith(ENVIRONMENTS_BUCKET_PREFIX) or _is_tab_press():
        return
    if str(env) not in _claimed:
        lock = _claimed[str(env)] = lock_folder(str(env), shared=True, wait=False)
        if lock is None:
            logger.debug(f"Could not lock the script environment {env}")
    if not dry_run:
        _record_path(env, bakefile_path)


def remove_orphaned_script_envs(cache_dir: Path | None) -> None:
    if cache_dir is None or _is_tab_press():
        return
    # the deletion starts in another folder, where a relative UV_CACHE_DIR names nothing
    cache_dir = cache_dir.absolute()
    found = [(bucket, *_scan(bucket)) for bucket in _buckets(str(cache_dir))]
    if not any(orphaned or stopped for _, orphaned, stopped in found):
        return
    uv_lock = share_uv_cache(str(cache_dir))
    if uv_lock is None:
        logger.debug(f"uv is cleaning {cache_dir}, so a later run removes the orphaned ones")
        return
    count = 0
    buckets: list[str] = []
    try:
        for bucket, orphaned, stopped in found:
            renamed = sum(_rename_orphaned(bucket, name) for name in orphaned)
            # a running deletion holds the lock and also takes what waits in its bucket
            if renamed or (stopped and not _is_locked(bucket)):
                count += renamed + stopped
                buckets.append(bucket)
    finally:
        uv_lock.close()
    if buckets:
        start_deletion(buckets)
        noun = "environment" if count == 1 else "environments"
        logger.info(f"Removing {count} orphaned script {noun} in the background")


def _is_tab_press() -> bool:
    # the shell runs bake with one of these to complete a command
    return any(name in os.environ for name in ("_BAKE_COMPLETE", "_BAKEFILE_COMPLETE"))


def start_deletion(buckets: list[str]) -> None:
    creationflags = 0
    if sys.platform == "win32":
        # not DETACHED_PROCESS: a venv's python.exe starts another Python, and that opens a window
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen(
        [sys.executable, "-I", "-S", script_env_deletion.__file__, *buckets],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=buckets[0],
        start_new_session=True,
        creationflags=creationflags,
    )
    # nothing waits for it, and Python warns about a process it thinks still runs
    process.returncode = 0


def _record_path(env: Path, bakefile_path: Path) -> None:
    # uv names the environment by the physical folder, so a removed symlink to it proves nothing
    path = os.path.join(os.path.realpath(bakefile_path.parent), bakefile_path.name)
    if recorded_path(str(env)) == path:
        return
    # written whole or not at all: half a path would look like a deleted folder
    partial = env / f"{PATH_FILE}.{os.getpid()}"
    try:
        partial.write_bytes(os.fsencode(path))
        os.replace(partial, env / PATH_FILE)
    except OSError as e:
        logger.debug(f"Could not record {path} in {env}: {e}")


def _buckets(cache_dir: str) -> list[str]:
    try:
        names = os.listdir(cache_dir)
    except OSError:
        return []
    return [
        os.path.join(cache_dir, name)
        for name in names
        if name.startswith(ENVIRONMENTS_BUCKET_PREFIX) and is_direct_child(cache_dir, name)
    ]


def _scan(bucket: str) -> tuple[list[str], int]:
    orphaned: list[str] = []
    stopped = 0
    try:
        names = os.listdir(bucket)
    except OSError:
        return orphaned, stopped
    for name in names:
        env = os.path.join(bucket, name)
        if name.startswith(ORPHANED_PREFIX):
            stopped += is_stopped_deletion(env)
        elif (path := recorded_path(env)) is not None and _is_folder_gone(path):
            orphaned.append(name)
    return orphaned, stopped


def _is_folder_gone(bakefile_path: str) -> bool:
    # a branch switch or a rename can remove the bakefile for a while, but keeps its folder
    try:
        os.lstat(os.path.dirname(bakefile_path))
    except FileNotFoundError as e:
        return sys.platform != "win32" or e.winerror in _WINDOWS_NOT_FOUND
    except (OSError, ValueError):
        return False
    return False


def _rename_orphaned(bucket: str, name: str) -> bool:
    env = os.path.join(bucket, name)
    lock = None
    try:
        if not is_direct_child(bucket, name) or any(
            _is_same(env, used) for used in (sys.prefix, *_claimed)
        ):
            return False
        lock = lock_folder(env, shared=False, wait=False)
        path = recorded_path(env)
        # checked again: another bake may have brought the folder back
        if lock is None or path is None or not _is_folder_gone(path):
            return False
        os.rename(env, os.path.join(bucket, f"{ORPHANED_PREFIX}{os.urandom(4).hex()}"))
    except OSError as e:
        logger.debug(f"Kept the orphaned script environment {env}: {e}")
        return False
    finally:
        if lock is not None:
            lock.close()
    return True


def _is_same(env: str, other: str) -> bool:
    try:
        return os.path.samefile(env, other)
    except FileNotFoundError:
        return False


def _is_locked(bucket: str) -> bool:
    lock = lock_folder(bucket, shared=False, wait=False)
    if lock is None:
        return True
    lock.close()
    return False
