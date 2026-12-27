import logging
from pathlib import Path
from typing import ClassVar

from _bake_launcher import script_env_cleanup
from _bake_launcher.script_envs import ENVIRONMENTS_BUCKET_PREFIX as ENVIRONMENTS_BUCKET_PREFIX
from _bake_launcher.script_envs import count_script_envs as count_script_envs
from _bake_launcher.script_envs import script_env_cache_dir
from _bake_launcher.script_envs import uv_cache_dir as uv_cache_dir
from bake.ui import console, style
from bake.utils.settings import bake_settings

logger = logging.getLogger(__name__)


class _Checked:
    done = False


class _Cleanup:
    # only a CLI turns it on, so code that just looks up a Python deletes nothing
    enabled = False
    dry_run = False
    done: ClassVar[set[Path]] = set()


def warn_if_many_script_envs(file_name: str, cache_dir: Path | None = None) -> None:
    # The parent process already checked before re-invoking
    if _Checked.done or bake_settings.bake_reinvoked:
        return
    _Checked.done = True
    limit = bake_settings.bake_script_env_warn_limit
    if limit == 0:
        return
    cache_dir = cache_dir or uv_cache_dir()
    if cache_dir is None:
        return
    stem = Path(file_name).stem
    count = count_script_envs(cache_dir, stem)
    if count < limit:
        return
    console.warning(
        f"uv has {count} {stem}-* script environments. Run {style.code('uv cache prune')} "
        f"to clear them ({style.code('BAKE_SCRIPT_ENV_WARN_LIMIT=0')} hides this)."
    )


def start_script_env_cleanup(*, dry_run: bool) -> None:
    # The parent process already cleaned up before re-invoking
    _Cleanup.enabled = not bake_settings.bake_reinvoked
    _Cleanup.dry_run = dry_run
    _Cleanup.done.clear()


def remove_orphaned_script_envs(cache_dir: Path | None = None) -> None:
    cache_dir = cache_dir or uv_cache_dir()
    if cache_dir is None or not _Cleanup.enabled or _Cleanup.dry_run:
        return
    cache_dir = cache_dir.resolve()
    if cache_dir in _Cleanup.done:
        return
    _Cleanup.done.add(cache_dir)
    try:
        script_env_cleanup.remove_orphaned_script_envs(cache_dir)
    except Exception as e:
        logger.warning(f"Could not remove orphaned script environments: {e}")


def claim_script_env(python: Path, bakefile_path: Path) -> None:
    if not _Cleanup.enabled:
        return
    script_env_cleanup.claim_script_env(python, bakefile_path, dry_run=_Cleanup.dry_run)
    remove_orphaned_script_envs(script_env_cache_dir(python))
