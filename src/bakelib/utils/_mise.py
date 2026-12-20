import re
import shutil
from collections.abc import Set as AbstractSet
from pathlib import Path

import orjson

from bake import Context

MISE_CONFIGS = (".mise.toml", "mise.toml")
MISE_LOCK = "mise.lock"

# mirrors mise's tool-arg grammar (src/cli/args/tool_arg.rs parse_input)
_MISE_TOOL_SPEC = re.compile(
    r"^(?P<name>(?:[^:@\[]+:)?(?:@[^@\[]+)?[^@\[]*)"
    r"(?:\[(?P<options>[^\]]*)\])?"
    r"(?:@(?P<version>.*))?$"
)


def setup_mise(ctx: Context) -> None:
    ctx.run("brew install mise")


def create_missing_mise_lock(ctx: Context) -> None:
    if Path(MISE_LOCK).exists() or not any(Path(config).exists() for config in MISE_CONFIGS):
        return
    ctx.run("mise lock")


def install_mise_tools(ctx: Context) -> None:
    create_missing_mise_lock(ctx)
    ctx.run("mise install")
    ctx.run("mise doctor")
    ctx.run("mise list --local")


def upgrade_mise_tools(ctx: Context) -> None:
    create_missing_mise_lock(ctx)
    ctx.run("mise upgrade")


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
    return {_strip_mise_options(tool) for tool in orjson.loads(result.stdout)}


def add_missing_mise_tools(ctx: Context, tools: AbstractSet[str]) -> None:
    current_tools = local_mise_tools(ctx)
    # mise installs npm tools without node but never adds the node they run on
    if any(tool.startswith("npm:") for tool in {*tools, *current_tools}):
        tools = {*tools, "node"}
    missing_tools = sorted(tool for tool in tools if _strip_mise_options(tool) not in current_tools)
    if not missing_tools:
        return
    with ctx.step("Adding missing mise tools"):
        for tool in missing_tools:
            ctx.run(f"mise use '{tool}'")
