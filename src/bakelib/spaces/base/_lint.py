from functools import partial
from pathlib import Path
from typing import Annotated

from bake import command
from bake._params import slow_option

from ._migrations import _MigrationsSpace
from .steps import LintStage, LintStep, LintSteps, LintTier

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md")


class _LintSpace(_MigrationsSpace):
    def _command_lint_step(
        self, command: str, *, tier: LintTier = "slow", priority: int | None = None
    ) -> LintStep:
        return LintStep(lambda: self.ctx.run(command), tier=tier, priority=priority)

    def _lint_standalone_bakefile(self) -> None:
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        slow: Annotated[int, slow_option(help="Add slow steps: -s runs every check")] = 0,
    ) -> None:
        # sorted is stable, so steps of one priority keep the collection's order
        steps = sorted(self._get_lint_steps().values(), key=lambda step: step.resolved_priority)
        for step in steps:
            if step.tier == "fast" or slow >= 1:
                step.run()

    def _get_lint_steps(self) -> LintSteps:
        pre_format = partial(LintStep, tier="fast", priority=LintStage.PRE_FORMAT)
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
