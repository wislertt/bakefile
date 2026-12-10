from functools import partial
from pathlib import Path

from bake import command
from bakelib._params import (
    AllTiersOption,
    ConcurrencyOption,
    ExcludeOption,
    FailFastOption,
    IncludeOption,
    PlanOption,
    StepsFastOption,
    StepsSlowOption,
    StepsVerboseOption,
    TierOption,
)

from ._migrations import _MigrationsSpace
from .step_runner import run_stepped
from .steps import LINT_CHECKPOINTS, LINT_DEFAULT_TIER, LINT_TIERS, LintStep, LintSteps

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md", "mdx")


class _LintSpace(_MigrationsSpace):
    def _command_lint_step(
        self,
        command: str,
        *,
        at: str,
        tier: str = "slow",
        parallel: bool = False,
        cwd: str | None = None,
    ) -> LintStep:
        return LintStep(lambda: self.ctx.run(command, cwd=cwd), at=at, tier=tier, parallel=parallel)

    def _lint_standalone_bakefile(self) -> None:
        self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        fast: StepsFastOption = 0,
        slow: StepsSlowOption = 0,
        tier: TierOption = None,
        all_tiers: AllTiersOption = False,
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
            all_tiers=all_tiers,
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
        self.ctx.run(f'oxfmt --no-error-on-unmatched-pattern "**/*.{{{",".join(OXFMT_SUFFIXES)}}}"')

    def _toml_sort_mise(self) -> None:
        for mise_toml in (Path(".mise.toml"), Path("mise.toml")):
            if not mise_toml.exists():
                continue
            self.ctx.run(
                f"uv run toml-sort --sort-inline-arrays --in-place --sort-table-keys {mise_toml}"
            )
