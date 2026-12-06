import os
import sys
from pathlib import Path

ENVIRONMENTS_BUCKET_PREFIX = "environments-v"


def uv_cache_dir() -> Path | None:
    # Mirrors uv's own lookup without a ~15 ms `uv cache dir` call; misses `cache-dir` in uv.toml
    if cache_dir := os.environ.get("UV_CACHE_DIR"):
        return Path(cache_dir)
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        return Path(local_app_data) / "uv" / "cache" if local_app_data else None
    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache_home and Path(xdg_cache_home).is_absolute():
        return Path(xdg_cache_home) / "uv"
    return Path.home() / ".cache" / "uv"


def script_env_cache_dir(python: Path) -> Path:
    # environments-v*/<env>/bin/python: the real cache, even with cache-dir set in uv.toml
    return python.parents[3]


def _subdirs(path: Path | str, prefix: str) -> list[str]:
    try:
        with os.scandir(path) as entries:
            return [e.path for e in entries if e.name.startswith(prefix) and e.is_dir()]
    except OSError:
        return []


def count_script_envs(cache_dir: Path, stem: str) -> int:
    # Every environments-v* bucket, so a uv bucket version bump keeps being counted
    buckets = _subdirs(cache_dir, ENVIRONMENTS_BUCKET_PREFIX)
    return sum(len(_subdirs(bucket, f"{stem}-")) for bucket in buckets)
