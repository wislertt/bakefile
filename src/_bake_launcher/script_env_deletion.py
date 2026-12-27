# started by path with -I -S, so it can import only the standard library
import contextlib
import os
import sys

if sys.platform != "win32":
    import fcntl

PATH_FILE = ".bakefile-path"
ORPHANED_PREFIX = ".bake-orphaned-"


class Lock:
    def __init__(self, fd: int | None = None) -> None:
        self.fd = fd

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def lock_folder(folder: str, *, shared: bool, wait: bool) -> Lock | None:
    if sys.platform == "win32":
        # Windows has no folder locks, but refuses to rename a folder with a file in use
        return Lock()
    return _lock(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, shared=shared, wait=wait)


def share_uv_cache(cache_dir: str) -> Lock | None:
    # uv prune and clean hold this file's lock alone, and fail when a folder vanishes meanwhile
    if sys.platform == "win32":
        return Lock()
    return _lock(os.path.join(cache_dir, ".lock"), os.O_RDWR | os.O_CREAT, shared=True, wait=False)


if sys.platform != "win32":

    def _lock(path: str, flags: int, *, shared: bool, wait: bool) -> Lock | None:
        fd = None
        try:
            fd = os.open(path, flags, 0o666)  # NOSONAR only bake passes this path
            if fd <= 2:
                # with stdin closed it takes that number, and a child would read the lock as stdin
                low, fd = fd, fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 3)
                os.close(low)
            mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            fcntl.flock(fd, mode if wait else mode | fcntl.LOCK_NB)
        except OSError:
            if fd is not None:
                os.close(fd)
            return None
        return Lock(fd)


def recorded_path(env: str) -> str | None:
    try:
        with open(os.path.join(env, PATH_FILE), "rb") as f:  # NOSONAR only bake passes this path
            path = os.fsdecode(f.read())
    except (OSError, UnicodeDecodeError):
        return None
    return path if os.path.isabs(path) else None


def is_direct_child(folder: str, name: str) -> bool:
    # realpath also resolves a Windows junction, which is_dir takes for a plain folder
    child = os.path.realpath(os.path.join(folder, name))
    return child == os.path.join(os.path.realpath(folder), name)


def is_stopped_deletion(env: str) -> bool:
    if recorded_path(env) is not None:
        return True
    try:
        return not os.listdir(env)
    except OSError:
        return False


def delete_orphaned_envs(bucket: str) -> None:
    uv_lock = share_uv_cache(os.path.dirname(bucket))
    if uv_lock is None:
        return
    try:
        _delete_all(bucket)
    finally:
        uv_lock.close()


def _delete_all(bucket: str) -> None:
    lock = lock_folder(bucket, shared=False, wait=True)
    tried: set[str] = set()
    try:
        # another bake may add some while this runs
        while names := _orphaned_names(bucket) - tried:
            tried |= names
            for name in names:
                if is_direct_child(bucket, name):
                    with contextlib.suppress(OSError):
                        _delete(os.path.join(bucket, name))
    finally:
        if lock is not None:
            lock.close()


def _orphaned_names(bucket: str) -> set[str]:
    try:
        return {name for name in os.listdir(bucket) if name.startswith(ORPHANED_PREFIX)}
    except OSError:
        return set()


def _delete(env: str) -> None:
    import shutil  # pre-3.15-lazy

    if recorded_path(env) is not None:
        with os.scandir(env) as entries:
            contents = [e for e in entries if e.name != PATH_FILE]
        for entry in contents:
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    os.unlink(entry.path)
        if os.listdir(env) != [PATH_FILE]:
            return
        # last, so a later run can tell an interrupted deletion is bake's own
        os.unlink(os.path.join(env, PATH_FILE))  # NOSONAR only bake passes this path
    # an environment without a path file goes only when it is already empty
    os.rmdir(env)  # NOSONAR only bake passes this path


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        delete_orphaned_envs(folder)
