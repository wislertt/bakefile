from bake import command
from bakelib import MetaBakebook, Step, Steps, params, run_stepped
from scripts.demo._common import DEMO, DEMO_PASSING, show_command, stepped_line


class MetaDemoBakebook(MetaBakebook):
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
        show_command("bake foreach hello")
        self.foreach(["hello"])

    @command(
        name="foreach-sequential", group_name=DEMO, help="foreach of hello on examples/, one by one"
    )
    def demo_foreach_sequential(self) -> None:
        show_command("bake foreach -c 1 hello")
        self.foreach(["hello"], concurrency=1)

    @command(
        name="foreach-verbose",
        group_name=DEMO,
        help="foreach of hello with -v, passing output shown",
    )
    def demo_foreach_verbose(self) -> None:
        show_command("bake foreach -v hello")
        self.foreach(["hello"], verbose=True)

    @command(
        name="foreach-defaults",
        group_name=DEMO,
        help="foreach of update under dry run, its default -ff added",
    )
    def demo_foreach_defaults(self) -> None:
        # one by one, so each SubBakebook's line shows the -ff its args gained
        show_command("bake -n foreach -c 1 update")
        with self.ctx.override_dry_run(True):
            self.foreach(["update"], concurrency=1)

    @command(
        name="foreach-subset",
        group_name=DEMO,
        help="foreach of foo, which only examples/simple declares",
    )
    def demo_foreach_subset(self) -> None:
        show_command("bake foreach foo")
        self.foreach(["foo"])

    @command(
        name="foreach-fail",
        group_name=DEMO,
        help="foreach of check with --no-fail-fast: one SubBakebook fails, the other goes on",
    )
    def demo_foreach_fail(self) -> None:
        show_command("bake foreach --no-fail-fast check")
        self.foreach(["check"], fail_fast=False)

    @command(
        name="foreach-undeclared",
        group_name=DEMO,
        help="foreach of build, not a foreach command, rejected before any process starts",
    )
    def demo_foreach_undeclared(self) -> None:
        show_command("bake foreach build")
        self.foreach(["build"])

    @command(
        name="foreach-lock",
        group_name=DEMO,
        help="foreach of warm with -v: one SubBakebook waits for the other's machine lock",
    )
    def demo_foreach_lock(self) -> None:
        show_command("bake foreach -v warm")
        self.foreach(["warm"], verbose=True)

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
