from typing import Annotated

import typer

from bake.bakebook.get import get_global_dir_path, resolve_bakefile_path
from bake.cli.common.context import Context
from bake.cli.common.params import ForceOption
from bake.manage.add_inline import add_inline_metadata
from bake.manage.write_bakefile import write_bakefile
from bake.ui import console
from bake.ui.look import result_line
from bake.ui.rows import echo_line
from bake.ui.run.waiting import waiting
from bake.utils.exceptions import BakebookError


def init(
    ctx: Context,
    force: ForceOption = False,
    inline: Annotated[
        bool, typer.Option("--inline", "-i", help="Create bakefile with PEP 723 inline metadata")
    ] = False,
) -> None:
    """Create a new bakefile.py in the current directory, or the Global bakefile.py with -g."""

    if ctx.obj.bakebook is not None and not force:
        console.error("Bakebook already loaded. Use --force to override.")
        raise typer.Exit(code=1)

    if ctx.obj.use_global:
        global_dir_path = get_global_dir_path()
        global_dir_path.mkdir(parents=True, exist_ok=True)
        ctx.obj.bakefile_path = global_dir_path / ctx.obj.file_name
    else:
        ctx.obj.bakefile_path = resolve_bakefile_path(
            chdir=ctx.obj.start_dir, file_name=ctx.obj.file_name
        ).path

    if ctx.obj.bakefile_path.exists() and not force:
        console.error(f"File already exists at {ctx.obj.bakefile_path}. Use --force to overwrite.")
        raise typer.Exit(code=1)

    # pre-3.15-lazy
    from bake.samples import simple

    write_bakefile(
        bakefile_path=ctx.obj.bakefile_path,
        bakebook_name=ctx.obj.bakebook_name,
        sample_module=simple,
    )

    created = "created"
    if inline:
        try:
            with waiting(ctx.obj.bakefile_path.name, start_row=False, result_row=False):
                add_inline_metadata(ctx.obj.bakefile_path)
        except BakebookError as e:
            console.error(f"Failed to add PEP 723 metadata: {e}")
            raise typer.Exit(code=1) from None

        created = "created with PEP 723 metadata"

    note = f"{created} at {ctx.obj.bakefile_path}"
    echo_line(result_line(ctx.obj.bakefile_path.name, note=note), stderr=True)
