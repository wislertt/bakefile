from bake import Bakebook
from bakelib import Step, Steps, params, run_stepped
from scripts.demo._common import (
    demo_failing,
    demo_passing,
    pause,
    scene,
    show_scene,
    stepped_flags,
)

DEMO_TIERS = ("fast", "medium", "slow")


class SteppedDemoBakebook(Bakebook):
    def _get_demo_steps(self) -> Steps[Step]:
        return Steps(
            {
                "fetch": Step(
                    lambda: self.ctx.run(f"echo fetching; {pause(0.6)}; echo fetched"),
                    at="prepare",
                    tier="fast",
                ),
                "generate": Step(
                    lambda: self.ctx.run(f"{pause(0.4)}; echo generated"),
                    at="prepare",
                    tier="fast",
                    after="fetch",
                ),
                "format": Step(
                    lambda: self.ctx.run(f"{pause(0.5)}; echo formatted"),
                    at="check",
                    tier="fast",
                    machine_lock="demo",
                ),
                "lint": Step(
                    lambda: self.ctx.run(demo_passing()["simple"]),
                    at="check",
                    tier="fast",
                    parallel=True,
                ),
                "typecheck": Step(
                    lambda: self.ctx.run(demo_passing()["python_package"]),
                    at="check",
                    tier="medium",
                    parallel=True,
                ),
                "docs": Step(
                    lambda: self.ctx.run(demo_passing()["docs"]),
                    at="check",
                    tier="medium",
                    parallel=True,
                ),
                "test": Step(
                    lambda: self.ctx.run(f"echo collecting; {pause(0.8)}; echo '12 passed'"),
                    at="check",
                    tier="medium",
                ),
                "e2e": Step(
                    lambda: self.ctx.run(f"{pause(1.2)}; echo 'browser suite passed'"),
                    at="check",
                    tier="slow",
                    after="test",
                ),
                "package": Step(
                    lambda: self.ctx.run(f"{pause(0.5)}; echo 'built dist/'"),
                    at="release",
                    tier="medium",
                ),
                "smoke": Step(
                    lambda: self.ctx.run(f"{pause(0.7)}; echo 'smoke test passed'"),
                    at="release",
                    tier="slow",
                    after="package",
                ),
            },
            checkpoints=["prepare", "check", "release"],
            tiers=DEMO_TIERS,
            default_tier="medium",
        )

    @scene(
        "stepped", help="A stepped command: checkpoints, a parallel batch, a lock and three tiers"
    )
    def demo_stepped(
        self,
        fast: params.StepsFastOption = 0,
        slow: params.StepsSlowOption = 0,
        tier: params.TierOption = None,
        all_tiers: params.AllTiersOption = False,
        include: params.IncludeOption = None,
        exclude: params.ExcludeOption = None,
        plan: params.PlanOption = False,
        fail_fast: params.FailFastOption = False,
        concurrency: params.ConcurrencyOption = 0,
        verbose: params.StepsVerboseOption = False,
    ) -> None:
        show_scene(
            *stepped_flags(
                fast=fast,
                slow=slow,
                tier=tier,
                all_tiers=all_tiers,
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
            all_tiers=all_tiers,
            include=include,
            exclude=exclude,
            plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
            verbose=verbose,
        )

    @scene("stepped-fail", help="A stepped command, one batch step fails")
    def demo_stepped_fail(self) -> None:
        show_scene()
        run_stepped(
            self.ctx,
            "stepped-fail",
            lambda: self._get_demo_steps().replace(
                "typecheck", run=lambda: self.ctx.run(demo_failing())
            ),
        )

    @scene("stepped-flat", help="A stepped command without checkpoints or tiers, in declared order")
    def demo_stepped_flat(self) -> None:
        show_scene()
        run_stepped(
            self.ctx,
            "stepped-flat",
            lambda: Steps(
                {
                    "build": Step(lambda: self.ctx.run(f"{pause(0.4)}; echo built")),
                    "lint": Step(lambda: self.ctx.run(demo_passing()["simple"]), parallel=True),
                    "docs": Step(lambda: self.ctx.run(demo_passing()["docs"]), parallel=True),
                    "test": Step(lambda: self.ctx.run(f"{pause(0.6)}; echo '12 passed'")),
                }
            ),
        )

    @scene(
        "stepped-error-fail",
        help="A stepped command with a misspelt at=, failing before any step runs",
    )
    def demo_stepped_error_fail(self) -> None:
        show_scene()
        run_stepped(
            self.ctx,
            "stepped-error-fail",
            lambda: self._get_demo_steps().add(
                {"tag": Step(lambda: self.ctx.run("echo tagged"), at="relase", tier="medium")}
            ),
        )
