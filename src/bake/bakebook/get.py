import importlib.util
import logging
import sys
import types
from collections.abc import Generator
from contextlib import chdir, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn, TypeVar

from _bake_launcher.resolution import BakefileResolution as BakefileResolution
from _bake_launcher.resolution import ResolvedBy as ResolvedBy
from _bake_launcher.resolution import TargetDirError, target_dir_path
from _bake_launcher.resolution import resolve_bakefile_path as _resolve_bakefile_path
from bake.manage.find_python import is_standalone_bakefile
from bake.ui import console, style
from bake.ui.run import run_uv
from bake.utils.exceptions import BakebookError, BakefileNotFoundError, ProjectSyncedError
from bake.utils.settings import bake_settings

if TYPE_CHECKING:
    from bake.bakebook.bakebook import Bakebook

logger = logging.getLogger(__name__)

T = TypeVar("T")

# loaded before the sync, which may install a bakefile without what 3.15 still imports lazily
_USED_AFTER_THE_SYNC = (
    "_bake_launcher.inline",
    "_bake_launcher.options",
    "_bake_launcher.script_env_cleanup",
    "_bake_launcher.target_python",
    "bake.manage.find_python",
    "bake.ui.logger.capsys",
    "typer._click.exceptions",
)


@contextmanager
def prepend_sys_path(path: str) -> Generator[None, None, None]:
    path_existed = path in sys.path
    if not path_existed:
        sys.path.insert(0, path)
    try:
        yield
    finally:
        if not path_existed:
            sys.path.remove(path)


def get_target_dir_path(chdir: Path, create_if_not_exist: bool) -> Path:
    if create_if_not_exist and not chdir.exists():
        chdir.mkdir(parents=True, exist_ok=True)
    try:
        return target_dir_path(chdir)
    except TargetDirError as e:
        logger.debug(str(e))
        raise BakefileNotFoundError(str(e)) from None


def get_global_dir_path() -> Path:
    return bake_settings.global_bake_dir.resolve()


def resolve_bakefile_path(
    chdir: Path | None, file_name: str, use_global: bool = False
) -> BakefileResolution:
    try:
        resolution = _resolve_bakefile_path(
            chdir, file_name, use_global, global_dir=get_global_dir_path()
        )
    except TargetDirError as e:
        logger.debug(str(e))
        raise BakefileNotFoundError(str(e)) from None

    logger.debug(
        f"Resolve bakefile path: {resolution.path} ({resolution.resolved_by})",
        extra={"bakefile_path": resolution.path, "resolved_by": resolution.resolved_by},
    )
    return resolution


def sync_project_after_import_error(
    target_dir_path: Path, error: ImportError, parent_dir: str
) -> NoReturn:
    if bake_settings.bake_project_synced == Path(parent_dir).resolve():
        error_message = (
            f"Failed get bakebook from: {target_dir_path} even after sync.\n"
            f"{error.__class__.__name__}: {error}"
        )
        logger.debug(error_message)
        console.error(
            "Failed to load bakebook after dependency sync. "
            f"Try running {style.code('uv cache clean')} to resolve potential caching issues."
        )
        raise BakebookError(error_message) from error

    logger.debug(f"Missing dependency: {error.name}. Running sync...")
    for name in _USED_AFTER_THE_SYNC:
        importlib.import_module(name)
    try:
        run_uv(
            # --inexact keeps the other members of a uv workspace in the shared venv
            ("sync", "--frozen", "--inexact", "--all-groups", "--all-extras"),
            cwd=parent_dir,
            capture_output=True,
            stream=True,
            check=True,
            echo=True,
        )
    except Exception as sync_error:
        # Without this, the failure (typer.Exit from check=True) escapes from
        # inside the caller's `except ImportError` handler as a raw traceback.
        # `from None` keeps console output one clean line; details go to DEBUG.
        logger.debug("uv sync failed during bakebook load", exc_info=sync_error)
        error_message = (
            f"Failed to import bakefile: {error}.\n"
            f"Auto 'uv sync' failed. Install the missing dependency "
            f"in your project environment, then retry. (run `bake -vvv <command>` for details)"
        )
        raise BakebookError(error_message) from None

    raise ProjectSyncedError(
        f"Failed to import bakefile: {error}.\nSynced the project environment. Run it again."
    ) from None


def load_module(target_dir_path: Path) -> types.ModuleType:
    if not target_dir_path.exists():
        logger.debug(f"Directory not found: {target_dir_path}")
        raise BakefileNotFoundError(f"Directory not found: {target_dir_path}")

    target_dir_path = target_dir_path.absolute()
    parent_dir = str(target_dir_path.parent)
    module_name = "bakefile"

    with chdir(parent_dir), prepend_sys_path(parent_dir):
        spec = importlib.util.spec_from_file_location(module_name, target_dir_path)
        if spec is None or spec.loader is None:
            logger.debug(f"Failed to load bakebook module from: {target_dir_path}")
            raise BakebookError(f"Failed to load: {target_dir_path}")

        module: types.ModuleType = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module

        try:
            spec.loader.exec_module(module)
        except Exception as e:
            # bake has already synced an inline bakefile's environment to its lock
            if isinstance(e, ImportError) and not is_standalone_bakefile(target_dir_path):
                sync_project_after_import_error(target_dir_path, e, parent_dir)
            error_message = (
                f"Failed get bakebook from: {target_dir_path}.\n{e.__class__.__name__}: {e}"
            )
            logger.debug(error_message)
            raise BakebookError(error_message) from e
        return module


def validate_bakebook(bakebook: Any, bakebook_name: str) -> "Bakebook":
    from bake.bakebook.bakebook import Bakebook

    if not isinstance(bakebook, Bakebook):
        logger.debug(
            f"Invalid bakebook type for '{bakebook_name}': "
            f"expected {Bakebook.__name__}, got {type(bakebook).__name__}"
        )
        raise BakebookError(
            f"Bakebook '{bakebook_name}' must be a {Bakebook.__name__}, "
            f"got {type(bakebook).__name__}"
        )

    return bakebook


def get_bakebook_from_module(
    module: types.ModuleType, bakebook_name: str, target_dir_path: Path
) -> "Bakebook":
    if not hasattr(module, bakebook_name):
        logger.debug(f"Bakebook '{bakebook_name}' not found in {target_dir_path}")
        raise BakebookError(f"No '{bakebook_name}' found in {target_dir_path}")
    bakebook = getattr(module, bakebook_name)
    bakebook = validate_bakebook(bakebook=bakebook, bakebook_name=bakebook_name)
    return bakebook


def get_bakebook_from_target_dir_path(
    target_dir_path: Path,
    bakebook_name: str,
) -> "Bakebook":
    module = load_module(target_dir_path=target_dir_path)
    bakebook = get_bakebook_from_module(
        module=module, bakebook_name=bakebook_name, target_dir_path=target_dir_path
    )
    logger.debug(f"Successfully retrieved bakebook '{bakebook_name}' from {target_dir_path}")
    return bakebook
