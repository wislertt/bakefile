import json
import os
import re
import shutil
import tomllib
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from pathlib import Path

import typer
from typing_extensions import Unpack

from bake import Context, console
from bake.ui.run import StrOrNoneCompletedProcess
from bake.ui.run.main import RunKwargs

MISE_CONFIGS = (".mise.toml", "mise.toml")
MISE_LOCK = "mise.lock"
MISE_RELEASE_AGE = "minimum_release_age"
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


def setup_mise(ctx: Context) -> None:
    ctx.run("brew install mise")


def mise_config() -> Path | None:
    return next((Path(config) for config in MISE_CONFIGS if Path(config).exists()), None)


def mise_locks() -> Iterator[Path]:
    # mise lock also writes a lock per local or MISE_ENV config, and one per npm tool
    for pattern in (MISE_LOCK, "mise.*.lock", ".mise/locks/**/*"):
        yield from Path().glob(pattern)


def needs_trust_only_for_release_age(config: Path) -> bool:
    try:
        tables = tomllib.loads(config.read_text(encoding="utf-8"))
    except ValueError:
        return False
    settings = tables.get("settings", {})
    if not tables.keys() <= {"tools", "settings"} or settings.keys() != {MISE_RELEASE_AGE}:
        return False
    # mise itself asks for trust for a tool with options or a template, which can run a command
    texts = [settings[MISE_RELEASE_AGE]]
    for name, versions in tables.get("tools", {}).items():
        texts += [name, *(versions if isinstance(versions, list) else [versions])]
    return all(isinstance(text, str) and not {"{", "["} & set(text) for text in texts)


def run_mise(
    ctx: Context, command: str, *, capture_output: bool = False, **kwargs: Unpack[RunKwargs]
) -> StrOrNoneCompletedProcess:
    config = mise_config()
    # mise refuses a config with the line bake adds; trusted here for this command only
    if config is not None and needs_trust_only_for_release_age(config):
        trusted = [os.environ.get(_TRUSTED_PATHS), str(config.absolute())]
        kwargs["env"] = {_TRUSTED_PATHS: os.pathsep.join(filter(None, trusted))}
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


def local_mise_tools(ctx: Context) -> set[str]:
    # setup-dev checks Migrations before it installs mise
    if shutil.which("mise") is None:
        return set()
    # read-only: run even in dry-run so a preview sees the real tools
    result = run_mise(
        ctx,
        "list --local --current --json",
        stream=False,
        echo=False,
        capture_output=True,
        clean_capture_output=False,  # parsed as JSON below
        dry_run=False,
    )
    if not result or not result.stdout:
        return set()
    return {_strip_mise_options(tool) for tool in json.loads(result.stdout)}


def add_missing_mise_tools(ctx: Context, tools: AbstractSet[str]) -> None:
    current_tools = local_mise_tools(ctx)
    wanted_tools = set(tools)
    # mise installs npm tools without node but never adds the node they run on
    has_npm_tool = any(tool.startswith(NPM_BACKEND_PREFIX) for tool in {*tools, *current_tools})
    if has_npm_tool and NODE not in {_strip_mise_options(tool) for tool in tools}:
        wanted_tools.add(NODE_SPEC)
    missing_tools = sorted(
        tool for tool in wanted_tools if _strip_mise_options(tool) not in current_tools
    )
    if not missing_tools:
        return
    with ctx.step("Adding missing mise tools"):
        for tool in missing_tools:
            run_mise(ctx, f"use '{tool}'")
