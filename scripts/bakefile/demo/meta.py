import shlex

import typer

from bake import Step, Steps, params
from bake._typer_compat import UsageError
from bake.steps.runner import run_stepped
from bakelib import MetaBakebook
from scripts.bakefile.demo._common import (
    demo_passing,
    pause,
    scene,
    show_command,
    show_scene,
    stepped_flags,
)


class MetaDemoBakebook(MetaBakebook):
    def _bake_foreach(self, line: str) -> None:
        # runs the line through the real foreach group, so the printed line is what ran
        show_command(line)
        argv = shlex.split(line)[1:]
        dry_run = argv[0] == "-n"
        app = typer.main.get_command(self._app)
        with self.ctx.override_dry_run(self.ctx.dry_run or dry_run):
            try:
                code = app.main(
                    argv[1:] if dry_run else argv,
                    prog_name="bake",
                    standalone_mode=False,
                    obj=self.ctx.obj,
                )
            except UsageError as exc:
                from typer import rich_utils

                rich_utils.rich_format_error(exc)
                raise typer.Exit(exc.exit_code) from None
        if code:
            raise typer.Exit(code)

    def _get_meta_demo_steps(self) -> Steps[Step]:
        return Steps(
            {
                "fetch": Step(lambda: self.ctx.run(f"{pause(0.4)}; echo fetched")),
                "examples": Step(
                    lambda: self._foreach(["hello"]),
                    parallel=True,
                    nested_rows=self._sub_bakebook_names(),
                ),
                "lint": Step(lambda: self.ctx.run(demo_passing()["simple"]), parallel=True),
                "package": Step(lambda: self.ctx.run(f"{pause(0.5)}; echo 'built dist/'")),
            }
        )

    @scene("foreach", help="foreach of hello on examples/, in parallel")
    def demo_foreach(self) -> None:
        self._bake_foreach("bake foreach hello")

    @scene("foreach-sequential", help="foreach of hello on examples/, one by one")
    def demo_foreach_sequential(self) -> None:
        self._bake_foreach("bake foreach -c 1 hello")

    @scene("foreach-verbose", help="foreach of hello with -v, passing output shown")
    def demo_foreach_verbose(self) -> None:
        self._bake_foreach("bake foreach -v hello")

    @scene("foreach-defaults", help="foreach of update under dry run, its default -f added")
    def demo_foreach_defaults(self) -> None:
        # one by one, so each SubBakebook's line shows the -f its args gained
        self._bake_foreach("bake -n foreach -c 1 update")

    @scene("foreach-subset", help="foreach of foo, which only examples/simple declares")
    def demo_foreach_subset(self) -> None:
        self._bake_foreach("bake foreach foo")

    @scene(
        "foreach-fail",
        help="foreach of check with --no-fail-fast: one SubBakebook fails, the other goes on",
    )
    def demo_foreach_fail(self) -> None:
        self._bake_foreach("bake foreach --no-fail-fast check")

    @scene(
        "foreach-undeclared",
        help="foreach of build, not a foreach command, rejected before any process starts",
    )
    def demo_foreach_undeclared(self) -> None:
        self._bake_foreach("bake foreach build")

    @scene(
        "foreach-lock",
        help="foreach of warm with -v: one SubBakebook waits for the other's machine lock",
    )
    def demo_foreach_lock(self) -> None:
        self._bake_foreach("bake foreach -v warm")

    @scene(
        "foreach-options",
        help="foreach of hello with its own --name option, "
        "which builds each SubBakebook's arguments",
    )
    def demo_foreach_options(self) -> None:
        # -v, so each greeting shows the name the option passed on
        self._bake_foreach("bake foreach -v hello --name bakers")

    @scene(
        "stepped-meta",
        help="A stepped command whose step runs foreach, its rows nested under the step",
    )
    def demo_stepped_meta(
        self,
        plan: params.PlanOption = False,
        verbose: params.StepsVerboseOption = False,
    ) -> None:
        show_scene(*stepped_flags(plan=plan, verbose=verbose))
        run_stepped(self.ctx, "stepped-meta", self._get_meta_demo_steps, plan=plan, verbose=verbose)
