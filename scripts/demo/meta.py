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

    @command(name="foreach", group_name=DEMO, help="foreach on examples/, in parallel")
    def demo_foreach(self) -> None:
        show_command("bake demo foreach", api='self._foreach(["hello"])')
        self._foreach(["hello"])

    @command(name="foreach-sequential", group_name=DEMO, help="foreach on examples/, one by one")
    def demo_foreach_sequential(self) -> None:
        show_command("bake demo foreach-sequential", api='self._foreach(["hello"], concurrency=1)')
        self._foreach(["hello"], concurrency=1)

    @command(
        name="foreach-fail",
        group_name=DEMO,
        help="foreach on examples/ with a command only one of them has",
    )
    def demo_foreach_fail(self) -> None:
        show_command("bake demo foreach-fail", api='self._foreach(["foo"], fail_fast=False)')
        self._foreach(["foo"], fail_fast=False)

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
