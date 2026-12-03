from functools import partial
from pathlib import Path
from typing import Annotated

from bake import command
from bake._params import FastOption, slow_option
from bakelib._params import (
    ConcurrencyOption,
    ExcludeOption,
    FailFastOption,
    IncludeOption,
    PlanOption,
    StepsVerboseOption,
    tier_option,
)

from ._migrations import _MigrationsSpace
from .step_runner import run_stepped
from .steps import LINT_CHECKPOINTS, LINT_DEFAULT_TIER, LINT_TIERS, LintStep, LintSteps, LintTier

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md")


class _LintSpace(_MigrationsSpace):
    def _command_lint_step(
        self,
        command: str,
        *,
        at: str,
        tier: LintTier = "slow",
        parallel: bool = False,
    ) -> LintStep:
        return LintStep(lambda: self.ctx.run(command), at=at, tier=tier, parallel=parallel)

    def _lint_standalone_bakefile(self) -> None:
        self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        fast: FastOption = 0,
        slow: Annotated[int, slow_option(help="Add slow steps: -s runs every check")] = 0,
        tier: Annotated[list[str] | None, tier_option(LINT_TIERS)] = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        plan: PlanOption = False,
        fail_fast: FailFastOption = False,
        concurrency: ConcurrencyOption = 0,
        verbose: StepsVerboseOption = False,
    ) -> None:
        run_stepped(
            self.ctx,
            "lint",
            self._get_lint_steps,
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

    def _get_lint_steps(self) -> LintSteps:
        pre_format = partial(LintStep, tier="fast", at="pre-format", parallel=True)
        formatter = partial(LintStep, tier="fast", at="format")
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
            },
            checkpoints=LINT_CHECKPOINTS,
            tiers=LINT_TIERS,
            default_tier=LINT_DEFAULT_TIER,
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
