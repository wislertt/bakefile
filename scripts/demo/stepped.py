from typing import Annotated

from bake import Bakebook, command
from bakelib import Step, Steps, params, run_stepped
from scripts.demo._common import (
    DEMO,
    DEMO_FAILING,
    DEMO_PASSING,
    show_command,
    stepped_line,
)

DEMO_TIERS = ("fast", "medium", "slow")


class SteppedDemoBakebook(Bakebook):
    def _get_demo_steps(self) -> Steps[Step]:
        return Steps(
            {
                "fetch": Step(
                    lambda: self.ctx.run("echo fetching; sleep 0.6; echo fetched"),
                    at="prepare",
                    tier="fast",
                ),
                "generate": Step(
                    lambda: self.ctx.run("sleep 0.4; echo generated"),
                    at="prepare",
                    tier="fast",
                    after="fetch",
                ),
                "format": Step(
                    lambda: self.ctx.run("sleep 0.5; echo formatted"),
                    at="check",
                    tier="fast",
                    machine_lock="demo",
                ),
                "lint": Step(
                    lambda: self.ctx.run(DEMO_PASSING["simple"]),
                    at="check",
                    tier="fast",
                    parallel=True,
                ),
                "typecheck": Step(
                    lambda: self.ctx.run(DEMO_PASSING["python_package"]),
                    at="check",
                    tier="medium",
                    parallel=True,
                ),
                "docs": Step(
                    lambda: self.ctx.run(DEMO_PASSING["docs"]),
                    at="check",
                    tier="medium",
                    parallel=True,
                ),
                "test": Step(
                    lambda: self.ctx.run("echo collecting; sleep 0.8; echo '12 passed'"),
                    at="check",
                    tier="medium",
                ),
                "e2e": Step(
                    lambda: self.ctx.run("sleep 1.2; echo 'browser suite passed'"),
                    at="check",
                    tier="slow",
                    after="test",
                ),
                "package": Step(
                    lambda: self.ctx.run("sleep 0.5; echo 'built dist/'"),
                    at="release",
                    tier="medium",
                ),
                "smoke": Step(
                    lambda: self.ctx.run("sleep 0.7; echo 'smoke test passed'"),
                    at="release",
                    tier="slow",
                    after="package",
                ),
            },
            checkpoints=["prepare", "check", "release"],
            tiers=DEMO_TIERS,
            default_tier="medium",
        )

    @command(
        name="stepped",
        group_name=DEMO,
        help="A stepped command: checkpoints, a parallel batch, a lock and three tiers",
    )
    def demo_stepped(
        self,
        fast: params.FastOption = 0,
        slow: params.SlowOption = 0,
        tier: Annotated[list[str] | None, params.tier_option(DEMO_TIERS)] = None,
        include: params.IncludeOption = None,
        exclude: params.ExcludeOption = None,
        plan: params.PlanOption = False,
        fail_fast: params.FailFastOption = False,
        concurrency: params.ConcurrencyOption = 0,
        verbose: params.StepsVerboseOption = False,
    ) -> None:
        show_command(
            stepped_line(
                "stepped",
                fast=fast,
                slow=slow,
                tier=tier,
                include=include,
                exclude=exclude,
                plan=plan,
                fail_fast=fail_fast,
                concurrency=concurrency,
                verbose=verbose,
            )
        )
        run_stepped(
            self.ctx,
            "stepped",
            self._get_demo_steps,
            fast=fast,
            slow=slow,
            tier=tier,
            include=include,
            exclude=exclude,
            plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
            verbose=verbose,
        )

    @command(name="stepped-fail", group_name=DEMO, help="A stepped command, one batch step fails")
    def demo_stepped_fail(self) -> None:
        show_command(stepped_line("stepped-fail"))
        run_stepped(
            self.ctx,
            "stepped-fail",
            lambda: self._get_demo_steps().replace(
                "typecheck", run=lambda: self.ctx.run(DEMO_FAILING)
            ),
        )

    @command(
        name="stepped-flat",
        group_name=DEMO,
        help="A stepped command without checkpoints or tiers, in declared order",
    )
    def demo_stepped_flat(self) -> None:
        show_command(stepped_line("stepped-flat"))
        run_stepped(
            self.ctx,
            "stepped-flat",
            lambda: Steps(
                {
                    "build": Step(lambda: self.ctx.run("sleep 0.4; echo built")),
                    "lint": Step(lambda: self.ctx.run(DEMO_PASSING["simple"]), parallel=True),
                    "docs": Step(lambda: self.ctx.run(DEMO_PASSING["docs"]), parallel=True),
                    "test": Step(lambda: self.ctx.run("sleep 0.6; echo '12 passed'")),
                }
            ),
        )

    @command(
        name="stepped-error-fail",
        group_name=DEMO,
        help="A stepped command with a misspelt at=, failing before any step runs",
    )
    def demo_stepped_error_fail(self) -> None:
        show_command(stepped_line("stepped-error-fail"))
        run_stepped(
            self.ctx,
            "stepped-error-fail",
            lambda: self._get_demo_steps().add(
                {"tag": Step(lambda: self.ctx.run("echo tagged"), at="relase", tier="medium")}
            ),
        )
