from pathlib import Path

from _bake_launcher.script_envs import ENVIRONMENTS_BUCKET_PREFIX as ENVIRONMENTS_BUCKET_PREFIX
from _bake_launcher.script_envs import count_script_envs as count_script_envs
from _bake_launcher.script_envs import uv_cache_dir as uv_cache_dir
from bake.ui import console, style
from bake.utils.settings import bake_settings


class _Checked:
    done = False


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
