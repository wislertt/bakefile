import os
import shutil
from pathlib import Path

from bake.ui import run_uv
from bake.utils.constants import DEFAULT_FILE_NAME

_PEP723_MARKER = b"# /// script"


def _uv_environments_dir() -> Path | None:
    result = run_uv(["cache", "dir"], check=False, echo=False)
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip()) / "environments-v2"


def _standalone_bakefiles(root: Path) -> list[Path]:
    # os.listdir, not Path.glob: it runs after every test with a tmp_path, and glob costs about 1 ms
    try:
        names = os.listdir(root)
    except OSError:
        return []
    candidates = [root / DEFAULT_FILE_NAME, *(root / name / DEFAULT_FILE_NAME for name in names)]
    return [p for p in candidates if os.path.isfile(p) and _PEP723_MARKER in p.read_bytes()]


def remove_script_env(bakefile_path: Path, environments_dir: Path) -> None:
    found = run_uv(
        ["python", "find", "--script", bakefile_path.name],
        check=False,
        echo=False,
        cwd=bakefile_path.parent,
    )
    if found.returncode != 0:
        return
    env_dir = Path(found.stdout.strip()).parent.parent
    # Guard: only ever delete a direct child of the uv cache's script-env folder
    if env_dir.parent.resolve() != environments_dir.resolve():
        return
    shutil.rmtree(env_dir, ignore_errors=True)


def remove_script_envs_under(root: Path) -> None:
    bakefiles = _standalone_bakefiles(root)
    if not bakefiles:
        return
    environments_dir = _uv_environments_dir()
    if environments_dir is None or not environments_dir.is_dir():
        return
    for bakefile_path in bakefiles:
        remove_script_env(bakefile_path, environments_dir)
