from _bake_launcher import lazy_imports

with lazy_imports.SystemCtrlC():
    import os
    import sys
    from collections.abc import Callable, Generator
    from contextlib import contextmanager
    from dataclasses import dataclass
    from pathlib import Path
    from typing import TypeVar

    from _bake_launcher import script_env_cleanup, trace
    from _bake_launcher.handover import Handover
    from _bake_launcher.options import (
        BakeOptions,
        expand_args,
        parse_bake_options,
        parse_bakefile_args,
    )
    from _bake_launcher.output import print_using
    from _bake_launcher.reinvoke import reinvoke
    from _bake_launcher.resolution import BakefileResolution, resolve_bakefile_path
    from _bake_launcher.script_envs import count_script_envs, script_env_cache_dir, uv_cache_dir
    from _bake_launcher.settings import (
        InvalidSettingsError,
        LauncherSettings,
        UnsupportedSettingsError,
        read_settings,
    )
    from _bake_launcher.target_python import CliModule, TargetPythonLookup, resolve_target_python
    from _bake_launcher.uv import uv_runner

BAKE_CLI_MODULE: CliModule = "bake.cli.bake"
BAKEFILE_CLI_MODULE: CliModule = "bake.cli.bakefile"

_T = TypeVar("_T")


class _FallbackError(Exception):
    pass


@dataclass(frozen=True)
class _Plan:
    cli_module: CliModule
    settings: LauncherSettings
    options: BakeOptions
    resolution: BakefileResolution
    lookup: TargetPythonLookup | None


def bake() -> None:
    trace.phase("launcher")
    try:
        plan = _guarded(lambda: _plan_bake(_args()))
        python = _guarded(lambda: _prepare_reinvoke(plan))
    except _FallbackError as e:
        trace.launcher("fallback", str(e))
        _run_bake(None)
        return
    trace.launcher("fast")
    if python is not None:
        _reinvoke(plan, python)
    _run_bake(Handover(plan.resolution, plan.lookup))


def bakefile() -> None:
    trace.phase("launcher")
    try:
        plan = _guarded(lambda: _plan_bakefile(_args()))
        python = None if plan is None else _guarded(lambda: _prepare_reinvoke(plan))
    except _FallbackError as e:
        trace.launcher("fallback", str(e))
        _run_bakefile(None)
        return
    if plan is None:
        trace.launcher("fast", "in_process")
        _run_bakefile(None)
        return
    trace.launcher("fast")
    if python is not None:
        _reinvoke(plan, python)
    _run_bakefile(Handover(plan.resolution, plan.lookup))


def _run_bake(handover: Handover | None) -> None:
    with _without_traceback():
        lazy_imports.enable()
        lazy_imports.import_cli(BAKE_CLI_MODULE)
        from bake.cli.bake.main import main

        main(handover=handover)


def _run_bakefile(handover: Handover | None) -> None:
    with _without_traceback():
        lazy_imports.enable()
        lazy_imports.import_cli(BAKEFILE_CLI_MODULE)
        from bake.cli.bakefile.main import main

        main(handover=handover)


@contextmanager
def _without_traceback() -> Generator[None]:
    try:
        yield
    except (KeyboardInterrupt, ImportError, InvalidSettingsError) as e:
        error = lazy_imports.unwrap(e)
        if isinstance(error, KeyboardInterrupt):
            raise SystemExit(130) from None
        if isinstance(error, InvalidSettingsError):
            sys.stderr.write(f"{error}\n")
            raise SystemExit(1) from None
        raise


def _guarded(step: Callable[[], _T]) -> _T:
    try:
        return step()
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


def _plan_bake(args: list[str]) -> _Plan:
    settings = _settings()
    options = parse_bake_options(args)
    if options is None:
        raise _FallbackError("options")
    return _plan(BAKE_CLI_MODULE, settings, options)


def _plan_bakefile(args: list[str]) -> _Plan | None:
    parsed = parse_bakefile_args(args)
    if parsed is None:
        raise _FallbackError("options")
    if not parsed.reinvokes:
        # only env and export load the bakebook; bake runs the rest as today
        return None
    return _plan(BAKEFILE_CLI_MODULE, _settings(), parsed.options)


def _settings() -> LauncherSettings:
    try:
        return read_settings()
    except UnsupportedSettingsError as e:
        raise _FallbackError(str(e)) from e


def _plan(cli_module: CliModule, settings: LauncherSettings, options: BakeOptions) -> _Plan:
    resolution = resolve_bakefile_path(
        options.chdir, options.file_name, options.use_global, settings.global_dir
    )
    if not resolution.found:
        return _Plan(cli_module, settings, options, resolution, None)
    run_uv = uv_runner(colors_enabled=settings.colors_enabled)
    lookup = resolve_target_python(resolution.path, run_uv)
    return _Plan(cli_module, settings, options, resolution, lookup)


def _prepare_reinvoke(plan: _Plan) -> Path | None:
    python = plan.lookup.python if plan.lookup else None
    if python is None or python == Path(sys.executable):
        return None
    resolution = plan.resolution
    settings = plan.settings
    dry_run = plan.options.dry_run
    cache_dir = uv_cache_dir()
    if plan.lookup is not None and plan.lookup.standalone:
        script_env_cleanup.claim_script_env(python, resolution.path, dry_run=dry_run)
        cache_dir = script_env_cache_dir(python)
    if not dry_run:
        # when it cannot start, bake's fallback path tries again and logs the warning
        script_env_cleanup.remove_orphaned_script_envs(cache_dir)
    if plan.cli_module == BAKEFILE_CLI_MODULE:
        # bakefile checks uv's cache before it looks for the target Python, as it did
        cache_dir = uv_cache_dir()
    _warn_if_many_script_envs(resolution.path.name, cache_dir, settings.script_env_warn_limit)
    if plan.cli_module == BAKEFILE_CLI_MODULE:
        print_using(
            resolution.path,
            colors_enabled=settings.colors_enabled,
            github_actions=settings.github_actions,
        )
    return python


def _reinvoke(plan: _Plan, python: Path) -> None:
    resolution = plan.resolution
    trace.resolved(resolution.path, plan.options.book_name, Path.cwd())
    reinvoke(
        python, plan.cli_module, args=sys.argv[1:], bakefile_path=resolution.path, cwd=Path.cwd()
    )


def _warn_if_many_script_envs(file_name: str, cache_dir: Path | None, limit: int) -> None:
    if limit == 0 or cache_dir is None:
        return
    if count_script_envs(cache_dir, Path(file_name).stem) < limit:
        return
    from bake.manage.script_envs import warn_if_many_script_envs

    warn_if_many_script_envs(file_name, cache_dir=cache_dir)
