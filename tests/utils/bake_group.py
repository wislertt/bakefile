import typer
from typer.testing import CliRunner, Result

from bake import Bakebook
from bake.cli.common.debug_command import DebugCommandGroup


def invoke_in_bake(
    bakebook: Bakebook, args: list[str], *, obj: object = None, stdin: str | None = None
) -> Result:
    # the group `bake` runs a bakebook under decides how an error prints
    app = typer.Typer(cls=DebugCommandGroup)
    app.add_typer(bakebook._app)
    return CliRunner().invoke(app, args, obj=obj, input=stdin)
