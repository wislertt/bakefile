from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from bake import command
from bake._params import slow_option
from bakelib._params import (
    ConcurrencyOption,
    ExcludeOption,
    FailFastOption,
    IncludeOption,
    PlanOption,
)

from ._migrations import _MigrationsSpace
from .step_runner import plan_steps_or_exit, run_stepped_command
from .steps import LINT_TIERS, LintStage, LintStep, LintSteps, LintTier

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
        self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        slow: Annotated[int, slow_option(help="Add slow steps: -s runs every check")] = 0,
        tier: Annotated[
            LintTier | None, typer.Option("--tier", help="Run only the steps of this tier")
        ] = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        plan: PlanOption = False,
        fail_fast: FailFastOption = False,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        # each -s adds the next tier; --tier runs that tier alone
        tiers = (tier,) if tier is not None else LINT_TIERS[: min(slow, len(LINT_TIERS) - 1) + 1]
        run_stepped_command(
            self.ctx,
            "lint",
            plan_steps_or_exit(self._get_lint_steps, tiers=tiers, include=include, exclude=exclude),
            LintStage,
            show_plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
        )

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
                **(
                    {"pep723-bakefile-lint": formatter(self._lint_standalone_bakefile)}
                    if self.ctx.obj.is_standalone_bakefile
                    else {}
                ),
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
