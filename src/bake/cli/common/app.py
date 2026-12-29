import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import typer

from bake._typer_compat import MarkupMode
from bake.cli.common.context import Context
from bake.ui import console, style

from .obj import BakefileObject

rich_markup_mode: MarkupMode = "rich" if not console.out.no_color else None
add_completion = True

DOCS_URL = "https://bakefile.wisl.dev"
_INSTALL_SKILL_CMD = f"npx skills add {DOCS_URL}"
AGENT_DOCS_EPILOG = f"""Docs: {DOCS_URL}
Full docs in one file (for AI agents): {DOCS_URL}/llms-full.txt
Docs index: {DOCS_URL}/llms.txt
Agent skill: {DOCS_URL}/skill.md
Install agent skill: {style.code(_INSTALL_SKILL_CMD)}
Docs search via MCP: {DOCS_URL}/mcp"""


class BakefileApp(typer.Typer):
    bakefile_object: BakefileObject


@contextmanager
def chdir(path: Path) -> Generator[None]:
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        try:
            os.chdir(previous)
        except FileNotFoundError:
            # not raised: the task's own exit code or error is on its way out
            # VERBATIM: markup and emoji load modules that a deleted environment no longer has
            console.warning(
                f"{previous} was deleted while the task ran", soft_wrap=True, **console.VERBATIM
            )


def call_app_with_chdir(
    app: typer.Typer,
    bakefile_path: Path | None,
    *args: Any,
    **kwargs: Any,
) -> None:
    # `bakefile -g init` runs before the global directory exists
    if bakefile_path is not None and bakefile_path.parent.is_dir():
        dir_path = bakefile_path.parent
        with chdir(dir_path):
            app(*args, **kwargs)
    else:
        app(*args, **kwargs)


def show_help_if_no_command(ctx: Context) -> None:
    if ctx.invoked_subcommand is None:
        console.echo(ctx.get_help())
        raise typer.Exit(1)
