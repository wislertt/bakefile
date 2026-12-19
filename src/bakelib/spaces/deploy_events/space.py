from typing import Annotated

import typer

from bake import command, console
from bakelib.spaces.base.deployable import _DeployableSpace

from .regressed_in import TRAILER, check_body

PR_BODY_ENV = "PR_BODY"


class DeployEventsSpace(_DeployableSpace):
    @command(help="Check the Regressed-in trailers of a pull request body")
    def check_regressed_in(
        self,
        body: Annotated[
            str, typer.Option(envvar=PR_BODY_ENV, help="The pull request body to check")
        ] = "",
    ) -> None:
        checked = check_body(self.ctx, body)
        for problem in checked.problems:
            console.error(problem, markup=False)
        if checked.problems:
            raise typer.Exit(1)
        if checked.tags:
            console.success(f"{TRAILER} names tags on origin: {', '.join(checked.tags)}")
