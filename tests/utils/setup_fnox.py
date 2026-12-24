import typer
from typer.testing import CliRunner, Result

from bake._typer_compat import ClickContext
from bake.cli.common.debug_command import DebugCommandGroup
from bakelib import FnoxSpace


def run_setup_fnox(space: FnoxSpace, ctx: ClickContext) -> Result:
    # the group `bake` runs a bakebook under decides how an error prints
    app = typer.Typer(cls=DebugCommandGroup)
    app.add_typer(space._app)
    return CliRunner().invoke(app, ["setup-fnox"], obj=ctx.obj)
