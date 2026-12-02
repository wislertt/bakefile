from pathlib import Path
from typing import Annotated

from bake import command
from bake._params import slow_option

from ._migrations import _MigrationsSpace
from .lint_step import LintStep, LintTier

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md")


class _LintSpace(_MigrationsSpace):
    def _command_lint_step(self, command: str, *, tier: LintTier = "slow") -> LintStep:
        return LintStep(lambda: self.ctx.run(command), tier=tier)

    def _lint_standalone_bakefile(self) -> None:
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        slow: Annotated[int, slow_option(help="Add slow steps: -s runs every check")] = 0,
    ) -> None:
        for step in self._get_lint_steps().values():
            if step.tier == "fast" or slow >= 1:
                step.run()

    def _get_lint_steps(self) -> dict[str, LintStep]:
        return {
            "expired-migrations": LintStep(self._fail_on_expired_migrations, tier="fast"),
            "pending-migrations": LintStep(self._fail_on_pending_migrations, tier="fast"),
            # a fixed spot, so a Space's steps here run before formatting in any base order
            **self._get_lint_steps_before_format(),
            "oxfmt": LintStep(self._oxfmt, tier="fast"),
            "toml-sort-mise": LintStep(self._toml_sort_mise, tier="fast"),
            "bakefile-lint": LintStep(self._lint_standalone_bakefile, tier="fast"),
        }

    def _get_lint_steps_before_format(self) -> dict[str, LintStep]:
        return {}

    def _oxfmt(self) -> None:
        self.ctx.run(f'oxfmt "**/*.{{{",".join(OXFMT_SUFFIXES)}}}"')

    def _toml_sort_mise(self) -> None:
        for mise_toml in (Path(".mise.toml"), Path("mise.toml")):
            if not mise_toml.exists():
                continue
            self.ctx.run(
                f"uv run toml-sort --sort-inline-arrays --in-place --sort-table-keys {mise_toml}"
            )
