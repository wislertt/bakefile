import os
import subprocess
import sys
import sysconfig
from pathlib import Path

from _bake_launcher.target_python import UvEnv, UvRunner
from _bake_launcher.trace import ENV__BAKE_NESTED, INTERNAL_ENV_PREFIX


def find_uv_bin() -> str:
    # uv.find_uv_bin without importing the uv package, which bake's run_uv uses
    uv_exe = "uv" + (sysconfig.get_config_var("EXE") or "")
    targets = [
        sysconfig.get_path("scripts"),
        sysconfig.get_path("scripts", vars={"base": sys.base_prefix}),
        *_package_relative_targets(),
        sysconfig.get_path("scripts", scheme=sysconfig.get_preferred_scheme("user")),
    ]
    seen: list[str] = []
    for target in targets:
        if not target or target in seen:
            continue
        seen.append(target)
        path = os.path.join(target, uv_exe)
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"Could not find the uv binary in: {', '.join(seen)}")


def _package_relative_targets() -> list[str | None]:
    import importlib.util

    spec = importlib.util.find_spec("uv")
    if spec is None or not spec.submodule_search_locations:
        return []
    module_path = Path(next(iter(spec.submodule_search_locations)))
    site = "Lib/site-packages/uv" if sys.platform == "win32" else "lib/python*/site-packages/uv"
    scripts = "Scripts" if sys.platform == "win32" else "bin"
    return [_join(_matching_parents(module_path, site), scripts), _join(module_path.parent, "bin")]


def _matching_parents(path: Path, match: str) -> Path | None:
    from fnmatch import fnmatch

    match_parts = match.split("/")
    if len(path.parts) < len(match_parts):
        return None
    tail = path.parts[-len(match_parts) :]
    if not all(fnmatch(p.lower(), m.lower()) for p, m in zip(tail, match_parts, strict=True)):
        return None
    return Path(*path.parts[: -len(match_parts)])


def _join(path: Path | None, part: str) -> str | None:
    return None if path is None else str(path / part)


def uv_env(*, colors_enabled: bool) -> dict[str, str]:
    # its output is held: an error printed from it keeps its colour, and no progress bar is in it
    env = {k: v for k, v in os.environ.items() if not k.startswith(INTERNAL_ENV_PREFIX)}
    env[ENV__BAKE_NESTED] = "1"
    if colors_enabled:
        env.setdefault("FORCE_COLOR", "1")
        env.setdefault("CLICOLOR_FORCE", "1")
    env.setdefault("UV_NO_PROGRESS", "1")
    env.setdefault("NPM_CONFIG_PROGRESS", "false")
    env.setdefault("PIP_PROGRESS_BAR", "off")
    env.setdefault("CARGO_TERM_PROGRESS_WHEN", "never")
    return env


def uv_runner(*, colors_enabled: bool) -> UvRunner:
    uv_bin = find_uv_bin()
    base_env = uv_env(colors_enabled=colors_enabled)

    def run_uv(
        cmd: list[str], cwd: Path, *, env: UvEnv | None = None
    ) -> subprocess.CompletedProcess[str]:
        merged = {**base_env, **(env or {})}
        return subprocess.run(
            [uv_bin, *cmd],
            cwd=cwd,
            env={k: v for k, v in merged.items() if v is not None},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    return run_uv
