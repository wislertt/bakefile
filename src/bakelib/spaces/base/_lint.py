from functools import partial
from pathlib import Path
from typing import Unpack

from bake import SteppedOptions, stepped_command
from bake.utils.settings import bake_settings

from ._migrations import _MigrationsSpace
from .steps import FORMAT_PHASE, LINT_DEFAULT_TIER, LINT_PHASES, LINT_TIERS, LintStep, LintSteps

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

    @stepped_command(help="Run linters and formatters")
    def lint(self, **_: Unpack[SteppedOptions]) -> LintSteps:
        steps = self._get_lint_steps()
        if bake_settings.reruns_formatters() and FORMAT_PHASE in steps.phases:
            steps.rerun_on_failure(FORMAT_PHASE)
        return steps

    def _get_lint_steps(self) -> LintSteps:
        pre_format = partial(LintStep, tier="fast", at="pre-format", parallel=True)
        formatter = partial(LintStep, tier="fast", at="format")
        return LintSteps(
            {
                "expired-migrations": pre_format(
                    self._fail_on_expired_migrations,
                    help="Fail on an expired Migration this project defines",
                ),
                "pending-migrations": pre_format(
                    self._fail_on_pending_migrations, help="Fail while a Migration waits to apply"
                ),
                "oxfmt": formatter(self._oxfmt),
                "toml-sort-mise": formatter(self._toml_sort_mise),
                # a writer: bakefile lint runs ruff format and ruff check --fix on bakefile.py
                **(
                    {"pep723-bakefile-lint": formatter(self._lint_standalone_bakefile)}
                    if self.ctx.obj.is_standalone_bakefile
                    else {}
                ),
            },
            phases=LINT_PHASES,
            tiers=LINT_TIERS,
            default_tier=LINT_DEFAULT_TIER,
        )

    def _oxfmt(self) -> None:
        # oxfmt rewrites the dependency locks there and mise then rejects their digests
        self.ctx.run(
            "oxfmt --no-error-on-unmatched-pattern "
            f'"**/*.{{{",".join(OXFMT_SUFFIXES)}}}" "!.mise/locks/**"'
        )

    def _toml_sort_mise(self) -> None:
        for mise_toml in (Path(".mise.toml"), Path("mise.toml")):
            if not mise_toml.exists():
                continue
            self.ctx.run(
                f"uv run toml-sort --sort-inline-arrays --in-place --sort-table-keys {mise_toml}"
            )
