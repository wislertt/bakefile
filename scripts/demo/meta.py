import shlex

import typer
import typer.rich_utils

from bake import command
from bake._typer_compat import UsageError
from bakelib import MetaBakebook, Step, Steps, params, run_stepped
from scripts.demo._common import DEMO, DEMO_PASSING, show_command, stepped_line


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
                typer.rich_utils.rich_format_error(exc)
                raise typer.Exit(exc.exit_code) from None
        if code:
            raise typer.Exit(code)

    def _get_meta_demo_steps(self) -> Steps[Step]:
        return Steps(
            {
                "fetch": Step(lambda: self.ctx.run("sleep 0.4; echo fetched")),
                "examples": Step(
                    lambda: self._foreach(["hello"]),
                    parallel=True,
                    nested_rows=self._sub_bakebook_names(),
                ),
                "lint": Step(lambda: self.ctx.run(DEMO_PASSING["simple"]), parallel=True),
                "package": Step(lambda: self.ctx.run("sleep 0.5; echo 'built dist/'")),
            }
        )

    @command(name="foreach", group_name=DEMO, help="foreach of hello on examples/, in parallel")
    def demo_foreach(self) -> None:
        self._bake_foreach("bake foreach hello")

    @command(
        name="foreach-sequential", group_name=DEMO, help="foreach of hello on examples/, one by one"
    )
    def demo_foreach_sequential(self) -> None:
        self._bake_foreach("bake foreach -c 1 hello")

    @command(
        name="foreach-verbose",
        group_name=DEMO,
        help="foreach of hello with -v, passing output shown",
    )
    def demo_foreach_verbose(self) -> None:
        self._bake_foreach("bake foreach -v hello")

    @command(
        name="foreach-defaults",
        group_name=DEMO,
        help="foreach of update under dry run, its default -ff added",
    )
    def demo_foreach_defaults(self) -> None:
        # one by one, so each SubBakebook's line shows the -ff its args gained
        self._bake_foreach("bake -n foreach -c 1 update")

    @command(
        name="foreach-subset",
        group_name=DEMO,
        help="foreach of foo, which only examples/simple declares",
    )
    def demo_foreach_subset(self) -> None:
        self._bake_foreach("bake foreach foo")

    @command(
        name="foreach-fail",
        group_name=DEMO,
        help="foreach of check with --no-fail-fast: one SubBakebook fails, the other goes on",
    )
    def demo_foreach_fail(self) -> None:
        self._bake_foreach("bake foreach --no-fail-fast check")

    @command(
        name="foreach-undeclared",
        group_name=DEMO,
        help="foreach of build, not a foreach command, rejected before any process starts",
    )
    def demo_foreach_undeclared(self) -> None:
        self._bake_foreach("bake foreach build")

    @command(
        name="foreach-lock",
        group_name=DEMO,
        help="foreach of warm with -v: one SubBakebook waits for the other's machine lock",
    )
    def demo_foreach_lock(self) -> None:
        self._bake_foreach("bake foreach -v warm")

    @command(
        name="foreach-options",
        group_name=DEMO,
        help="foreach of hello with its own --name option, which builds each child's arguments",
    )
    def demo_foreach_options(self) -> None:
        # -v, so each greeting shows the name the option passed on
        self._bake_foreach("bake foreach -v hello --name bakers")

    @command(
        name="stepped-meta",
        group_name=DEMO,
        help="A stepped command whose step runs foreach, its rows nested under the step",
    )
    def demo_stepped_meta(
        self,
        plan: params.PlanOption = False,
        verbose: params.StepsVerboseOption = False,
    ) -> None:
        show_command(stepped_line("stepped-meta", plan=plan, verbose=verbose))
        run_stepped(self.ctx, "stepped-meta", self._get_meta_demo_steps, plan=plan, verbose=verbose)
