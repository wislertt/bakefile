import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from _bake_launcher import trace
from _bake_launcher.inline import is_standalone_bakefile


def _ignore(*_args: object, **_kwargs: object) -> None:
    return None


class _LauncherLogger:
    def __getattr__(self, name: str) -> Callable[..., None]:
        # no handler exists until something imports logging, so the first process never loads it
        logging = sys.modules.get("logging")
        if logging is None:
            return _ignore
        # under "bake" so BAKE_LOG's bake=<level> keeps covering these logs
        return getattr(logging.getLogger("bake.launcher"), name)


logger = _LauncherLogger()

# a None value removes the variable from the child's env
UvEnv = Mapping[str, str | None]


# bake passes its own run_uv; the launcher cannot import the uv package
class UvRunner(Protocol):
    def __call__(
        self, cmd: list[str], cwd: Path, *, env: UvEnv | None = None
    ) -> "subprocess.CompletedProcess[str]": ...


CliModule = Literal["bake.cli.bake", "bake.cli.bakefile"]

_NO_PROJECT_PYTHON_MSG = "No project Python found"


@dataclass(frozen=True)
class TargetPythonLookup:
    standalone: bool
    python: Path | None
    broken_python: Path | None = None
    stale_python: Path | None = None
    project_root: Path | None = None


def traced_uv(
    run_uv: UvRunner, cmd: list[str], cwd: Path, *, env: UvEnv | None = None
) -> subprocess.CompletedProcess[str]:
    trace.subprocess_started(["uv", *cmd], "uv")
    return run_uv(cmd, cwd, env=env)


def _probe(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
    trace.subprocess_started(argv, "probe")
    try:
        return subprocess.run(argv, capture_output=True, check=False)
    except FileNotFoundError:
        # bake clean may have deleted the venv that holds this Python
        return subprocess.CompletedProcess(argv, 127)


def find_project_root(bakefile_path: Path) -> Path | None:
    for directory in (bakefile_path.parent, *bakefile_path.parent.parents):
        if (directory / "pyproject.toml").exists():
            logger.debug(f"Found project root at {directory}")
            return directory
    return None


def find_bakefile_lock(bakefile_path: Path) -> Path | None:
    lock_path = bakefile_path.with_suffix(bakefile_path.suffix + ".lock")
    if lock_path.exists():
        logger.debug(f"Found bakefile lock at {lock_path}")
        return lock_path
    logger.debug("No bakefile lock found")
    return None


def _synced_lock_path(python_path: Path) -> Path:
    return python_path.parent.parent / "bake-synced.lock"


def script_env_matches_lock(python_path: Path, bakefile_path: Path) -> bool:
    lock_path = find_bakefile_lock(bakefile_path)
    if lock_path is None:
        return True
    try:
        # a copy compared byte for byte: a hash would cost the launcher a 2.5 ms hashlib import
        return _synced_lock_path(python_path).read_bytes() == lock_path.read_bytes()
    except OSError:
        return False


def forget_synced_lock(python_path: Path) -> None:
    try:
        _synced_lock_path(python_path).unlink(missing_ok=True)
    except OSError:
        logger.debug(f"Could not remove the synced lock beside {python_path}")


def record_synced_lock(python_path: Path, bakefile_path: Path) -> None:
    lock_path = bakefile_path.with_suffix(bakefile_path.suffix + ".lock")
    try:
        _synced_lock_path(python_path).write_bytes(lock_path.read_bytes())
    except OSError:
        # an environment that cannot be written to is synced again on the next run
        logger.debug(f"Could not record the synced lock beside {python_path}")


def find_project_lock(project_root: Path) -> Path | None:
    lock_path = project_root / "uv.lock"
    if lock_path.exists():
        logger.debug(f"Found project lock at {lock_path}")
        return lock_path
    logger.debug("No project lock found")
    return None


def is_bakefile_script_env(python_path: Path, bakefile_name: str) -> bool:
    # uv sets the venv prompt (PEP 405 pyvenv.cfg) to the script name, stabler than its logs
    pyvenv_cfg = python_path.parent.parent / "pyvenv.cfg"
    if not pyvenv_cfg.exists():
        return False

    for line in pyvenv_cfg.read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip().lower() == "prompt":
            return value.strip() == bakefile_name
    return False


def find_bakefile_python(bakefile_path: Path, run_uv: UvRunner) -> Path | None:
    result = traced_uv(
        run_uv, ["python", "find", "--script", bakefile_path.name], bakefile_path.parent
    )

    if result.returncode != 0:
        logger.debug("No bakefile Python found")
        return None

    python_path = Path(result.stdout.strip())
    # with no script env uv exits 0 with another Python; pyvenv.cfg tells them apart
    if not is_bakefile_script_env(python_path, bakefile_path.name):
        logger.debug("No bakefile Python found")
        return None

    logger.debug(f"Found bakefile Python at {python_path.as_posix()}")
    return python_path


def _find_rejected_script_env(bakefile_path: Path, run_uv: UvRunner) -> Path | None:
    # uv names an environment whose Python no longer fits requires-python only in its log
    result = traced_uv(
        run_uv, ["python", "find", "-v", "--script", bakefile_path.name], bakefile_path.parent
    )
    match = re.search(r"Checking for Python environment at: `?([^`\n]+)", result.stderr)
    python_path = (
        bakefile_path.parent / match.group(1).strip() / "bin" / "python" if match else None
    )
    if python_path and is_bakefile_script_env(python_path, bakefile_path.name):
        return python_path
    return None


def _foreign_virtual_env_override(project_root: Path) -> UvEnv | None:
    virtual_env = os.environ.get("VIRTUAL_ENV")
    if not virtual_env or Path(virtual_env).resolve().is_relative_to(project_root.resolve()):
        return None
    # uv python find prefers any active venv; uv run ignores one outside the project, so match it
    logger.debug(f"Ignoring VIRTUAL_ENV={virtual_env}: outside project root {project_root}")
    return {"VIRTUAL_ENV": None}


def find_project_python(project_root: Path, run_uv: UvRunner) -> Path | None:
    env = _foreign_virtual_env_override(project_root)
    result = traced_uv(run_uv, ["python", "find", "-v"], project_root, env=env)

    # uv's log line for each interpreter: https://github.com/astral-sh/uv/blob/543f1f3f5924d1d2734fd718381e6f0d0f6f70b5/crates/uv-python/src/discovery.rs#L3169-L3184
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


def can_import(python_path: Path, module: str) -> bool:
    result = _probe([str(python_path), "-I", "-c", f"import {module}"])
    return result.returncode == 0


# find_spec reads the paths without running the package: an import of bake costs about a second
_FIND_PACKAGE = (
    "import importlib.util, sys; spec = importlib.util.find_spec(sys.argv[1]);"
    # no origin: a folder left behind, which Python reads as an empty namespace package
    " sys.exit(spec is None or spec.origin is None)"
)


def can_find_package(python_path: Path, package: str) -> bool:
    result = _probe([str(python_path), "-I", "-c", _FIND_PACKAGE, package])
    return result.returncode == 0


def find_target_python(
    bakefile_path: Path, cli_module: CliModule, run_uv: UvRunner
) -> TargetPythonLookup:
    if is_standalone_bakefile(bakefile_path):
        logger.debug("Bakefile has inline metadata -> bakefile-level Python")
        # `uv python find --script` checks the interpreter, not the packages, so a gutted env passes
        python_path = find_bakefile_python(bakefile_path, run_uv)
        if python_path is None and find_bakefile_lock(bakefile_path):
            rejected = _find_rejected_script_env(bakefile_path, run_uv)
            if rejected and not script_env_matches_lock(rejected, bakefile_path):
                return TargetPythonLookup(standalone=True, python=None, stale_python=rejected)
        if python_path and not script_env_matches_lock(python_path, bakefile_path):
            logger.debug("Script environment was synced from another bakefile lock")
            return TargetPythonLookup(standalone=True, python=None, stale_python=python_path)
        if python_path and can_find_package(python_path, cli_module.partition(".")[0]):
            return TargetPythonLookup(standalone=True, python=python_path)
        return TargetPythonLookup(standalone=True, python=None, broken_python=python_path)

    logger.debug("No inline metadata -> project-level Python")
    project_root = find_project_root(bakefile_path)
    if project_root is None:
        return TargetPythonLookup(standalone=False, python=None)
    return TargetPythonLookup(
        standalone=False,
        python=find_project_python(project_root, run_uv),
        project_root=project_root,
    )
