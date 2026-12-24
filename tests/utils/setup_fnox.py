from typer.testing import Result

from bake._typer_compat import ClickContext
from bakelib import FnoxSpace
from tests.utils.bake_group import invoke_in_bake


def run_setup_fnox(space: FnoxSpace, ctx: ClickContext) -> Result:
    return invoke_in_bake(space, ["setup-fnox"], obj=ctx.obj)
