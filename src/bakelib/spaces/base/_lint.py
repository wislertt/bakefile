from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from bake import command, console
from bake._params import slow_option

from ._migrations import _MigrationsSpace
from .step_runner import (
    PlannedStep,
    StepsInterrupted,
    StepsResult,
    add_tally,
    describe_plan,
    plan_steps,
    run_steps,
)
from .steps import LintStage, LintStep, LintSteps, LintTier

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md")


class _LintSpace(_MigrationsSpace):
    def _command_lint_step(
        self,
        command: str,
        *,
        tier: LintTier = "slow",
        priority: int | None = None,
        parallel: bool = False,
    ) -> LintStep:
        return LintStep(
            lambda: self.ctx.run(command), tier=tier, priority=priority, parallel=parallel
        )

    def _lint_standalone_bakefile(self) -> None:
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        slow: Annotated[int, slow_option(help="Add slow steps: -s runs every check")] = 0,
        tier: Annotated[
            LintTier | None, typer.Option("--tier", help="Run only the steps of this tier")
        ] = None,
        include: Annotated[
            list[str] | None,
            typer.Option("--include", help="Run only steps whose name matches this name or glob"),
        ] = None,
        exclude: Annotated[
            list[str] | None,
            typer.Option("--exclude", help="Skip steps whose name matches this name or glob"),
        ] = None,
        plan: Annotated[
            bool,
            typer.Option("--plan", help="Print every step in run order and run nothing"),
        ] = False,
        fail_fast: Annotated[
            bool,
            typer.Option("--fail-fast/--no-fail-fast", help="Stop at the first failed step"),
        ] = False,
        concurrency: Annotated[
            int,
            typer.Option(
                "--concurrency",
                "-c",
                min=0,
                help="Parallel steps run at once: 0 is one per CPU, 1 runs them in order",
            ),
        ] = 0,
    ) -> None:
        planned = self._plan_lint_steps(slow=slow, tier=tier, include=include, exclude=exclude)
        if plan:
            console.echo(
                "\n".join(describe_plan(planned, LintStage)),
                markup=False,
                highlight=False,
                emoji=False,
            )
            return
        result: StepsResult | None = None
        try:
            result = run_steps(self.ctx, planned, fail_fast=fail_fast, concurrency=concurrency)
        except StepsInterrupted as exc:
            result = exc.result
            raise
        finally:
            # a dry run ran nothing, so it has no result to report
            if result is not None and not self.ctx.dry_run:
                add_tally(self.ctx.summary, "lint", result)
        if result.failed:
            raise typer.Exit(1)

    def _plan_lint_steps(
        self,
        *,
        slow: int = 0,
        tier: LintTier | None = None,
        include: Sequence[str] | None = None,
        exclude: Sequence[str] | None = None,
    ) -> list[PlannedStep]:
        if tier is not None:
            tiers: tuple[LintTier, ...] = (tier,)
        else:
            tiers = ("fast", "slow") if slow >= 1 else ("fast",)
        return plan_steps(self._get_lint_steps(), tiers=tiers, include=include, exclude=exclude)

    def _get_lint_steps(self) -> LintSteps:
        pre_format = partial(LintStep, tier="fast", priority=LintStage.PRE_FORMAT, parallel=True)
        formatter = partial(LintStep, tier="fast", priority=LintStage.FORMAT)
        return LintSteps(
            {
                "expired-migrations": pre_format(self._fail_on_expired_migrations),
                "pending-migrations": pre_format(self._fail_on_pending_migrations),
                "oxfmt": formatter(self._oxfmt),
                "toml-sort-mise": formatter(self._toml_sort_mise),
                # a writer: bakefile lint runs ruff format and ruff check --fix on bakefile.py
                "bakefile-lint": formatter(self._lint_standalone_bakefile),
            }
        )

    def _oxfmt(self) -> None:
        self.ctx.run(f'oxfmt "**/*.{{{",".join(OXFMT_SUFFIXES)}}}"')

    def _toml_sort_mise(self) -> None:
        for mise_toml in (Path(".mise.toml"), Path("mise.toml")):
            if not mise_toml.exists():
                continue
            self.ctx.run(
                f"uv run toml-sort --sort-inline-arrays --in-place --sort-table-keys {mise_toml}"
            )
