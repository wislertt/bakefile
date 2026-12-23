import json
import re
import shutil
from collections.abc import Set as AbstractSet
from pathlib import Path

import typer

from bake import Context, console

MISE_CONFIGS = (".mise.toml", "mise.toml")
MISE_LOCK = "mise.lock"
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


def check_mise_lock(ctx: Context) -> None:
    if mise_config() is None:
        return
    # mise lock and mise upgrade only warn about a tool they could not lock in full
    result = ctx.run("mise lock --check", check=False)
    if result is not None and result.returncode != 0:
        console.error(
            f"CI cannot install {MISE_LOCK}: `mise lock --check` rejects it. A tool published "
            "within mise's minimum release age is a common cause: lock an older version, or "
            "try again once it is old enough",
            markup=False,
        )
        raise typer.Exit(1)


def lock_mise_tools(ctx: Context) -> None:
    ctx.run("mise lock")
    check_mise_lock(ctx)


def create_missing_mise_lock(ctx: Context) -> None:
    if Path(MISE_LOCK).exists() or mise_config() is None:
        return
    lock_mise_tools(ctx)


def install_mise_tools(ctx: Context) -> None:
    create_missing_mise_lock(ctx)
    ctx.run("mise install")
    ctx.run("mise doctor")
    ctx.run("mise list --local")


def upgrade_mise_tools(ctx: Context) -> None:
    create_missing_mise_lock(ctx)
    ctx.run("mise upgrade")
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
    result = ctx.run(
        "mise list --local --current --json",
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
            ctx.run(f"mise use '{tool}'")
