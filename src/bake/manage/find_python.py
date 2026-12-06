import logging
import re
import subprocess
from pathlib import Path

from _bake_launcher import trace
from bake.manage.add_inline import read_inline
from bake.manage.script_envs import warn_if_many_script_envs
from bake.ui import console, run_uv
from bake.utils import BakebookError
from bake.utils.exceptions import PythonNotFoundError

logger = logging.getLogger(__name__)

_NO_PROJECT_PYTHON_MSG = "No project Python found"


def _run_uv(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    trace.subprocess_started(["uv", *cmd], "uv")
    return run_uv(cmd, **kwargs)


def _probe(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
    trace.subprocess_started(argv, "probe")
    return subprocess.run(argv, capture_output=True, check=False)


def is_standalone_bakefile(bakefile_path: Path) -> bool:
    inline_metadata = read_inline(bakefile_path)
    if inline_metadata is None:
        return False

    dependencies = inline_metadata.get("dependencies", [])
    has_bakefile = any(dep.startswith("bakefile") for dep in dependencies)

    if not has_bakefile:
        logger.error(
            f"Invalid inline metadata in {bakefile_path}: "
            f"PEP 723 metadata exists but 'bakefile' dependency is missing"
        )
        raise BakebookError(
            f"Invalid inline metadata in {bakefile_path}: "
            f"PEP 723 metadata exists but 'bakefile' dependency is missing. "
            f"Run 'bakefile add-inline' to fix."
        )

    return True


def _find_project_root(bakefile_path: Path) -> Path | None:
    """Find directory containing pyproject.toml by searching up from bakefile's parent."""
    current = bakefile_path.parent
    if (current / "pyproject.toml").exists():
        logger.debug(f"Found project root at {current}")
        return current
    for directory in current.parents:
        if (directory / "pyproject.toml").exists():
            logger.debug(f"Found project root at {directory}")
            return directory
    return None


def _find_bakefile_lock(bakefile_path: Path) -> Path | None:
    """Find bakefile-level lock (<bakefile.py.lock>)."""
    lock_path = bakefile_path.with_suffix(bakefile_path.suffix + ".lock")
    if lock_path.exists():
        logger.debug(f"Found bakefile lock at {lock_path}")
        return lock_path
    logger.debug("No bakefile lock found")
    return None


def _find_project_lock(project_root: Path) -> Path | None:
    lock_path = project_root / "uv.lock"
    if lock_path.exists():
        logger.debug(f"Found project lock at {lock_path}")
        return lock_path
    logger.debug("No project lock found")
    return None


def _is_bakefile_script_env(python_path: Path, bakefile_name: str) -> bool:
    """Check the candidate Python is the uv script env for this bakefile.

    uv sets the venv `prompt` (PEP 405 pyvenv.cfg) to the script file name,
    e.g. `prompt = bakefile.py`. This is a stable marker, unlike uv's debug
    log prose which we must not parse.
    """
    pyvenv_cfg = python_path.parent.parent / "pyvenv.cfg"
    if not pyvenv_cfg.exists():
        return False

    for line in pyvenv_cfg.read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip().lower() == "prompt":
            return value.strip() == bakefile_name
    return False


def _find_bakefile_python(bakefile_path: Path) -> Path | None:
    result = _run_uv(
        ["python", "find", "--script", str(bakefile_path.name)],
        check=False,
        cwd=bakefile_path.parent,
        echo=False,
    )

    if result.returncode != 0:
        logger.debug("No bakefile Python found")
        return None

    python_path = Path(result.stdout.strip())
    # uv exits 0 with a fallback (non-script) Python when the script env is
    # missing, so the returned path alone proves nothing. pyvenv.cfg does.
    if not _is_bakefile_script_env(python_path, bakefile_path.name):
        logger.debug("No bakefile Python found")
        return None

    logger.debug(f"Found bakefile Python at {python_path.as_posix()}")
    return python_path


def _find_project_python(project_root: Path) -> Path | None:
    """Find Python from project-level venv using uv python find -v."""
    # References:
    #   https://github.com/astral-sh/uv/blob/543f1f3f5924d1d2734fd718381e6f0d0f6f70b5/crates/uv-python/src/discovery.rs#L795
    #   https://github.com/astral-sh/uv/blob/543f1f3f5924d1d2734fd718381e6f0d0f6f70b5/crates/uv-python/src/discovery.rs#L3169-L3184
    result = _run_uv(
        ["python", "find", "-v"],
        check=False,
        cwd=project_root,
        echo=False,
    )

    # Check if stderr contains "Found `...` at `...` (...)"
    # where source is "active virtual environment" or "virtual environment"
    stderr = result.stderr.strip()
    pattern = r"Found `[^`]+` at `([^`]+)` \(([^)]+)\)"
    matches = list(re.finditer(pattern, stderr))

    if not (result.returncode == 0 and matches):
        logger.debug(_NO_PROJECT_PYTHON_MSG)
        return None

    python_path_from_stdout = Path(result.stdout.strip())
    # uv logs each interpreter it tries, e.g. an active venv it then skips; stdout is the pick
    match = next((m for m in matches if Path(m.group(1)) == python_path_from_stdout), None)
    if match is None:
        logger.debug(
            "Python path mismatch between log and stdout",
            extra={
                "python_paths_from_log": [m.group(1) for m in matches],
                "python_path_from_stdout": python_path_from_stdout,
            },
        )
        logger.debug(_NO_PROJECT_PYTHON_MSG)
        return None

    source = match.group(2)
    if source not in {"active virtual environment", "virtual environment"}:
        logger.debug(_NO_PROJECT_PYTHON_MSG)
        return None

    logger.debug(f"Found project Python at {python_path_from_stdout} (source: {source})")
    return python_path_from_stdout


def _can_import(python_path: Path, module: str) -> bool:
    """Check that the env behind python_path can actually import module."""
    result = _probe([str(python_path), "-I", "-c", f"import {module}"])
    return result.returncode == 0


# find_spec reads the paths without running the package: an import of bake costs about a second
_FIND_PACKAGE = (
    "import importlib.util, sys; spec = importlib.util.find_spec(sys.argv[1]);"
    # no origin: a folder left behind, which Python reads as an empty namespace package
    " sys.exit(spec is None or spec.origin is None)"
)


def _can_find_package(python_path: Path, package: str) -> bool:
    result = _probe([str(python_path), "-I", "-c", _FIND_PACKAGE, package])
    return result.returncode == 0


def _create_bakefile_venv(bakefile_path: Path, *, reinstall: bool = False) -> Path | None:
    """Create bakefile-level venv and return Python path."""
    lock_path = _find_bakefile_lock(bakefile_path)
    reinstall_flag = ["--reinstall"] if reinstall else []

    if lock_path:
        # Use frozen sync if lock exists
        logger.debug("Syncing bakefile with frozen lock")
        _run_uv(
            ["sync", "--script", str(bakefile_path.name), "--frozen", *reinstall_flag],
            check=True,
            cwd=bakefile_path.parent,
            echo=False,
        )
    else:
        # Create new lock and sync
        logger.debug("Creating bakefile lock and syncing")
        _run_uv(
            ["sync", "--script", str(bakefile_path.name), *reinstall_flag],
            check=True,
            cwd=bakefile_path.parent,
            echo=False,
        )
        _run_uv(
            ["lock", "--script", str(bakefile_path.name)],
            check=True,
            cwd=bakefile_path.parent,
            echo=False,
        )

    return _find_bakefile_python(bakefile_path)


def resync_script_env(bakefile_path: Path, broken_python: Path, cli_module: str) -> Path | None:
    if not bakefile_path.exists() or not is_standalone_bakefile(bakefile_path):
        return None
    console.warning(
        f"Script environment at {broken_python} is broken (cannot import {cli_module}). Re-syncing."
    )
    try:
        # a package deleted from disk can leave its dist-info behind, which a plain sync trusts
        return _create_bakefile_venv(bakefile_path, reinstall=True)
    except subprocess.CalledProcessError:
        return None


def _create_project_venv(project_root: Path) -> Path | None:
    """Create project-level venv and return Python path."""
    lock_path = _find_project_lock(project_root)

    if lock_path:
        # Use frozen sync if lock exists
        logger.debug("Syncing project with frozen lock")
        _run_uv(["sync", "--frozen"], check=True, cwd=project_root, echo=False)
    else:
        # Create new lock and sync
        logger.debug("Creating project lock and syncing")
        _run_uv(["lock"], check=True, cwd=project_root, echo=False)
        _run_uv(["sync"], check=True, cwd=project_root, echo=False)

    return _find_project_python(project_root)


def _resolve_standalone_python(bakefile_path: Path, cli_module: str) -> Path | None:
    python_path = _find_or_create_standalone_python(bakefile_path, cli_module)
    if python_path:
        # environments-v*/<env>/bin/python: the real cache, even with cache-dir set in uv.toml
        warn_if_many_script_envs(bakefile_path.name, cache_dir=python_path.parents[3])
    return python_path


def _find_or_create_standalone_python(bakefile_path: Path, cli_module: str) -> Path | None:
    # `uv python find --script` checks the interpreter, not the packages, so a gutted env passes
    python_path = _find_bakefile_python(bakefile_path)
    package = cli_module.partition(".")[0]
    if python_path and _can_find_package(python_path, package):
        return python_path

    if python_path:
        # console (not logger): heal must be visible at default verbosity 0
        console.warning(
            f"Script environment at {python_path} is broken (cannot find {package}). Re-syncing."
        )

    # Step 2: Create bakefile-level venv
    return _create_bakefile_venv(bakefile_path)


def _resolve_project_python(bakefile_path: Path) -> Path | None:
    # project_root = directory containing pyproject.toml
    project_root = _find_project_root(bakefile_path)
    if project_root is None:
        raise PythonNotFoundError(
            f"No pyproject.toml found in {bakefile_path.parent} or any parent directory. "
            f"Create a pyproject.toml or run 'bakefile add-inline' for bakefile-level Python."
        )

    # Step 1: Try to find existing project-level Python
    python_path = _find_project_python(project_root)
    if python_path:
        return python_path

    # Step 2: Create project-level venv
    return _create_project_venv(project_root)


def find_python_path(bakefile_path: Path | None, *, cli_module: str = "bake.cli.bake") -> Path:
    if bakefile_path is None or not bakefile_path.exists():
        raise PythonNotFoundError(f"Bakefile not found at {bakefile_path}")

    if is_standalone_bakefile(bakefile_path):
        logger.debug("Bakefile has inline metadata -> bakefile-level Python")
        python_path = _resolve_standalone_python(bakefile_path, cli_module)
    else:
        logger.debug("No inline metadata -> project-level Python")
        python_path = _resolve_project_python(bakefile_path)

    if python_path is None:
        raise PythonNotFoundError(
            f"Could not find Python for {bakefile_path}. "
            f"Run 'bakefile add-inline' to add PEP 723 metadata for bakefile-level Python."
        )
    return python_path
