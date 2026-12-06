import os
import sys
from dataclasses import dataclass
from pathlib import Path

from _bake_launcher import trace
from _bake_launcher.handover import Handover
from _bake_launcher.options import BakeOptions, expand_args, parse_bake_options
from _bake_launcher.reinvoke import reinvoke
from _bake_launcher.resolution import BakefileResolution, resolve_bakefile_path
from _bake_launcher.script_envs import count_script_envs, uv_cache_dir
from _bake_launcher.settings import LauncherSettings, UnsupportedSettingsError, read_settings
from _bake_launcher.target_python import TargetPythonLookup, find_target_python
from _bake_launcher.uv import uv_runner

BAKE_CLI_MODULE = "bake.cli.bake"


class _FallbackError(Exception):
    pass


@dataclass(frozen=True)
class _Plan:
    settings: LauncherSettings
    options: BakeOptions
    resolution: BakefileResolution
    lookup: TargetPythonLookup | None


def bake() -> None:
    trace.phase("launcher")
    try:
        plan = _plan_bake()
    except _FallbackError as e:
        trace.launcher("fallback", str(e))
        _run_bake(None)
        return
    trace.launcher("fast")
    python = plan.lookup.python if plan.lookup else None
    if python is not None and python != Path(sys.executable):
        _reinvoke(plan, python)
    _run_bake(Handover(plan.resolution, plan.lookup))


def _run_bake(handover: Handover | None) -> None:
    from bake.cli.bake.main import main

    main(handover=handover)


def _plan_bake() -> _Plan:
    try:
        return _plan(_args())
    except _FallbackError:
        raise
    except KeyboardInterrupt as e:
        raise SystemExit(130) from e
    except Exception as e:
        # bake reports anything unexpected on today's path, with its own wording
        raise _FallbackError(type(e).__name__) from e


def _args() -> list[str]:
    args = sys.argv[1:]
    return expand_args(args) if os.name == "nt" else args


def _plan(args: list[str]) -> _Plan:
    try:
        settings = read_settings()
    except UnsupportedSettingsError as e:
        raise _FallbackError(str(e)) from e
    options = parse_bake_options(args)
    if options is None:
        raise _FallbackError("options")
    resolution = resolve_bakefile_path(
        options.chdir, options.file_name, options.use_global, settings.global_dir
    )
    if not resolution.found:
        return _Plan(settings, options, resolution, None)
    run_uv = uv_runner(colors_enabled=settings.colors_enabled)
    lookup = find_target_python(resolution.path, BAKE_CLI_MODULE, run_uv)
    return _Plan(settings, options, resolution, lookup)


def _reinvoke(plan: _Plan, python: Path) -> None:
    resolution = plan.resolution
    trace.resolved(resolution.path, plan.options.book_name, Path.cwd())
    standalone = plan.lookup is not None and plan.lookup.standalone
    # environments-v*/<env>/bin/python: the real cache, even with cache-dir set in uv.toml
    cache_dir = python.parents[3] if standalone else uv_cache_dir()
    _warn_if_many_script_envs(resolution.path.name, cache_dir, plan.settings.script_env_warn_limit)
    reinvoke(
        python, BAKE_CLI_MODULE, args=sys.argv[1:], bakefile_path=resolution.path, cwd=Path.cwd()
    )


def _warn_if_many_script_envs(file_name: str, cache_dir: Path | None, limit: int) -> None:
    if limit == 0 or cache_dir is None:
        return
    if count_script_envs(cache_dir, Path(file_name).stem) < limit:
        return
    from bake.manage.script_envs import warn_if_many_script_envs

    warn_if_many_script_envs(file_name, cache_dir=cache_dir)
