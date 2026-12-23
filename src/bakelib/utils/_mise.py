import json
import os
import re
import shlex
import shutil
import tomllib
from collections.abc import Iterator, Mapping
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import Any

import typer
from typing_extensions import Unpack

from bake import Context, console
from bake.ui.run import StrOrNoneCompletedProcess
from bake.ui.run.main import RunKwargs

MISE_CONFIGS = (".mise.toml", "mise.toml")
MISE_LOCK = "mise.lock"
MISE_RELEASE_AGE = "minimum_release_age"
MISE_VERSION_FILE_TOOLS = "idiomatic_version_file_enable_tools"
RUST = "rust"
_TRUSTED_PATHS = "MISE_TRUSTED_CONFIG_PATHS"
NPM_BACKEND_PREFIX = "npm:"
NODE = "node"
NODE_SPEC = f"{NODE}@lts"

# mirrors mise's tool-arg grammar (src/cli/args/tool_arg.rs parse_input)
_MISE_TOOL_SPEC = re.compile(
    r"^(?P<name>(?:[^:@\[]+:)?(?:@[^@\[]+)?[^@\[]*)"
    r"(?:\[(?P<options>[^\]]*)\])?"
    r"(?:@(?P<version>.*))?$"
)

_PACKAGE = r"[A-Za-z0-9][A-Za-z0-9_-]*"
_REPO = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
# seven digits with no dot could be a commit, which a registry tool built by go accepts
_NUMBER = r"[0-9]{1,6}(?:\.[0-9]+)*"
_PYPI_NUMBER = rf"{_NUMBER}(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?"
# the backend decides what a version means, so each has its own rule; any other is refused
_PUBLISHED_RELEASES = tuple(
    (re.compile(name), re.compile(version))
    for name, version in (
        (NODE, rf"latest|lts|{_NUMBER}"),
        (_PACKAGE, rf"latest|{_NUMBER}"),
        (rf"aqua:{_REPO}(?:/{_REPO})+", rf"latest|{_NUMBER}"),
        (rf"cargo:{_PACKAGE}", rf"latest|{_NUMBER}"),
        (rf"npm:(?:@{_PACKAGE}/)?{_PACKAGE}", rf"latest|{_NUMBER}"),
        (rf"pipx:{_PACKAGE}", rf"latest|{_PYPI_NUMBER}"),
    )
)
_RELEASE_AGE = re.compile(r"[A-Za-z0-9 :.+-]+")


def setup_mise(ctx: Context) -> None:
    ctx.run("brew install mise")


def mise_config() -> Path | None:
    return next((Path(config) for config in MISE_CONFIGS if Path(config).exists()), None)


def mise_locks() -> Iterator[Path]:
    # mise lock also writes a lock per local or MISE_ENV config, and one per npm tool
    for pattern in (MISE_LOCK, "mise.*.lock", ".mise/locks/**/*"):
        yield from Path().glob(pattern)


def needs_trust_only_for_bake_settings(config: Path) -> bool:
    try:
        tables = tomllib.loads(config.read_text(encoding="utf-8"))
    except ValueError:
        return False
    settings, tools = tables.get("settings", {}), tables.get("tools", {})
    if not isinstance(settings, dict) or not isinstance(tools, dict):
        return False
    allowed = {MISE_RELEASE_AGE, MISE_VERSION_FILE_TOOLS}
    if not tables.keys() <= {"tools", "settings"} or not settings or settings.keys() - allowed:
        return False
    if settings.get(MISE_VERSION_FILE_TOOLS, [RUST]) != [RUST]:
        return False
    if not _matches(_RELEASE_AGE, settings.get(MISE_RELEASE_AGE, "1d")):
        return False
    return all(_is_published_release(*tool) for tool in tools.items())


def _is_published_release(name: str, versions: object) -> bool:
    wanted = versions if isinstance(versions, list) else [versions]
    return any(
        _matches(tool, name) and all(_matches(release, version) for version in wanted)
        for tool, release in _PUBLISHED_RELEASES
    )


def _matches(shape: re.Pattern[str], value: object) -> bool:
    return isinstance(value, str) and shape.fullmatch(value) is not None


def run_mise(
    ctx: Context, command: str, *, capture_output: bool = False, **kwargs: Unpack[RunKwargs]
) -> StrOrNoneCompletedProcess:
    config = mise_config()
    # mise refuses a config with a line bake adds; mise install records this trust permanently
    if config is not None and needs_trust_only_for_bake_settings(config):
        trusted = [os.environ.get(_TRUSTED_PATHS), str(config.absolute())]
        kwargs["env"] = {
            **(kwargs.get("env") or {}),
            _TRUSTED_PATHS: os.pathsep.join(filter(None, trusted)),
        }
    return ctx.run(f"mise {command}", capture_output=capture_output, **kwargs)


def _mise_lockfiles_off(ctx: Context) -> bool:
    # mise exits 1 when no config sets it, and lockfiles are then on
    result = run_mise(
        ctx, "settings get lockfile", check=False, stream=False, echo=False, capture_output=True
    )
    return result is not None and (result.stdout or "").strip() == "false"


def check_mise_lock(ctx: Context) -> None:
    if mise_config() is not None and not _mise_lockfiles_off(ctx):
        _fail_on_rejected_lock(ctx)


def _mise_rejects_lock(ctx: Context) -> bool:
    result = run_mise(ctx, "lock --check", check=False)
    return result is not None and result.returncode != 0


def _fail_on_rejected_lock(ctx: Context) -> None:
    # mise lock and mise upgrade only warn about a tool they could not lock in full
    if not _mise_rejects_lock(ctx):
        return
    # bun adds its -baseline platforms to the lock; the check then wants them for every tool
    run_mise(ctx, "lock")
    if _mise_rejects_lock(ctx):
        console.error(
            f"CI cannot install {MISE_LOCK}: `mise lock --check` rejects it. A tool published "
            "within mise's minimum release age is a common cause: lock an older version, or "
            "try again once it is old enough",
            markup=False,
        )
        raise typer.Exit(1)


def lock_mise_tools(ctx: Context) -> None:
    # mise lock writes mise.lock even with lockfiles off
    if _mise_lockfiles_off(ctx):
        return
    run_mise(ctx, "lock")
    _fail_on_rejected_lock(ctx)


def _mise_refuses(ctx: Context, config: Path) -> bool:
    result = run_mise(
        ctx, "list --local", check=False, stream=False, echo=False, capture_output=True
    )
    # mise shortens the home folder to ~, and may refuse another folder's config instead
    refusal = f"{os.sep}{Path.cwd().name}{os.sep}{config} are not trusted"
    return result is not None and refusal in (result.stderr or "")


def lock_mise_release_age(ctx: Context, config: Path) -> None:
    try:
        lock_mise_tools(ctx)
    except typer.Exit:
        # asked while the line is still there: without it, mise may accept the config
        if _mise_refuses(ctx, config):
            console.echo(
                f"Run `mise trust`, then run this again: mise needs it for {config} with "
                f"[settings] {MISE_RELEASE_AGE}",
                highlight=False,
                markup=False,
            )
        raise


def create_missing_mise_lock(ctx: Context) -> None:
    if Path(MISE_LOCK).exists() or mise_config() is None:
        return
    lock_mise_tools(ctx)


def install_mise_tools(ctx: Context) -> None:
    create_missing_mise_lock(ctx)
    run_mise(ctx, "install")
    run_mise(ctx, "doctor")
    run_mise(ctx, "list --local")


def upgrade_mise_tools(ctx: Context) -> None:
    create_missing_mise_lock(ctx)
    run_mise(ctx, "upgrade")
    check_mise_lock(ctx)


def _strip_mise_options(tool: str) -> str:
    # mise list keys are bare ids: no [options], no @version
    match = _MISE_TOOL_SPEC.match(tool)
    return match["name"] if match is not None else tool


def _list_local_mise_tools(
    ctx: Context, *, cwd: str | None = None, env: Mapping[str, str | None] | None = None
) -> dict[str, list[dict[str, Any]]]:
    # setup-dev checks Migrations before it installs mise
    if shutil.which("mise") is None:
        return {}
    # read-only: run even in dry-run so a preview sees the real tools
    result = run_mise(
        ctx,
        "list --local --current --json",
        stream=False,
        echo=False,
        capture_output=True,
        clean_capture_output=False,  # parsed as JSON below
        dry_run=False,
        cwd=cwd,
        env=env,
    )
    if not result or not result.stdout:
        return {}
    return {_strip_mise_options(tool): found for tool, found in json.loads(result.stdout).items()}


def local_mise_tools(
    ctx: Context, *, cwd: str | None = None, env: Mapping[str, str | None] | None = None
) -> set[str]:
    return set(_list_local_mise_tools(ctx, cwd=cwd, env=env))


def mise_file_listing(ctx: Context, tool: str) -> Path | None:
    # --local also reads the configs of parent folders, which are not the repo's to edit
    repo = Path.cwd().resolve()
    for request in _list_local_mise_tools(ctx).get(tool, []):
        config = Path(request["source"]["path"]).resolve()
        if config.is_relative_to(repo):
            return config.relative_to(repo)
    return None


def remove_mise_tool(ctx: Context, tool: str, config: Path) -> None:
    # without --path, mise edits the first config that lists the tool, a parent folder's too
    run_mise(ctx, f"unuse --path {shlex.quote(config.as_posix())} {tool}")


def mise_reads_version_file(ctx: Context, tool: str, *, cwd: str | None = None) -> bool:
    # as if the setting were on, so a dry run sees the pin too
    env = {f"MISE_{MISE_VERSION_FILE_TOOLS.upper()}": tool}
    return tool in local_mise_tools(ctx, cwd=cwd, env=env)


def read_mise_config() -> dict[str, Any]:
    config = mise_config()
    return tomllib.loads(config.read_text(encoding="utf-8")) if config is not None else {}


def enable_mise_version_file(ctx: Context, tool: str) -> None:
    tables = read_mise_config()
    if tool not in tables.get("settings", {}).get(MISE_VERSION_FILE_TOOLS, []):
        run_mise(ctx, f"settings add --local {MISE_VERSION_FILE_TOOLS} {tool}")


def add_missing_mise_tools(ctx: Context, tools: AbstractSet[str]) -> None:
    current_tools = local_mise_tools(ctx)
    wanted_tools = set(tools)
    # mise installs npm tools without node but never adds the node they run on
    has_npm_tool = any(tool.startswith(NPM_BACKEND_PREFIX) for tool in {*tools, *current_tools})
    if has_npm_tool and NODE not in {_strip_mise_options(tool) for tool in tools}:
        wanted_tools.add(NODE_SPEC)
    missing_tools = sorted(
        (tool for tool in wanted_tools if _strip_mise_options(tool) not in current_tools),
        # mise may build a cargo tool from source, which needs rust first
        key=lambda tool: (tool.startswith("cargo:"), tool),
    )
    if not missing_tools:
        return
    with ctx.step("Adding missing mise tools"):
        for tool in missing_tools:
            run_mise(ctx, f"use '{tool}'")
