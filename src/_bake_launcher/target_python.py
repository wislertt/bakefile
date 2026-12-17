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


def find_project_lock(project_root: Path) -> Path | None:
    lock_path = project_root / "uv.lock"
    if lock_path.exists():
        logger.debug(f"Found project lock at {lock_path}")
        return lock_path
    logger.debug("No project lock found")
    return None


def sync_script_env(bakefile_path: Path, run_uv: UvRunner, *flags: str) -> Path | None:
    # --inexact keeps what `bakefile pip install` added; --quiet hides only the JSON preview warning
    cmd = ["sync", "--script", bakefile_path.name, "--frozen", "--inexact", "--quiet"]
    result = traced_uv(run_uv, [*cmd, "--output-format", "json", *flags], bakefile_path.parent)
    if result.returncode != 0:
        logger.debug("Could not sync the script environment")
        return None

    import json

    python_path = Path(json.loads(result.stdout)["sync"]["environment"]["python"]["path"])
    logger.debug(f"Synced the script environment of {python_path.as_posix()}")
    return python_path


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


def find_target_python(bakefile_path: Path, run_uv: UvRunner) -> TargetPythonLookup:
    if is_standalone_bakefile(bakefile_path):
        logger.debug("Bakefile has inline metadata -> bakefile-level Python")
        has_lock = find_bakefile_lock(bakefile_path) is not None
        python_path = sync_script_env(bakefile_path, run_uv) if has_lock else None
        return TargetPythonLookup(standalone=True, python=python_path)

    logger.debug("No inline metadata -> project-level Python")
    project_root = find_project_root(bakefile_path)
    if project_root is None:
        return TargetPythonLookup(standalone=False, python=None)
    return TargetPythonLookup(
        standalone=False,
        python=find_project_python(project_root, run_uv),
        project_root=project_root,
    )
