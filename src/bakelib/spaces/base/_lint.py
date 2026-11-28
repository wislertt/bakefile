from pathlib import Path
from typing import Annotated

from bake import command
from bake._params import slow_option
from bakelib.utils import Fetch

from ._managed_content import _ManagedContentSpace

OXFMT_SUFFIXES = ("js", "jsx", "ts", "tsx", "css", "json", "json5", "yaml", "yml", "md")


class _LintSpace(_ManagedContentSpace):
    def _lint_standalone_bakefile(self) -> None:
        self.ctx.run("bakefile lint")

    @command(help="Run linters and formatters")
    def lint(
        self,
        slow: Annotated[int, slow_option(help="Add slow steps: -s runs every check")] = 0,
    ) -> None:
        self._lint_fast()
        if slow >= 1:
            self._lint_slow()

    def _lint_fast(self) -> None:
        self._fail_on_expired_migrations()
        self._fail_on_pending_migrations()
        # before any formatter, so drift is reported against the files as committed
        if self.bake_manage_content:
            content = self._managed_content(Fetch.NEVER)
            content.lock(dry_run=self.ctx.dry_run)
            content.check()
        self.ctx.run(f'oxfmt "**/*.{{{",".join(OXFMT_SUFFIXES)}}}"')
        for mise_toml in (Path(".mise.toml"), Path("mise.toml")):
            if not mise_toml.exists():
                continue
            self.ctx.run(
                f"uv run toml-sort --sort-inline-arrays --in-place --sort-table-keys {mise_toml}"
            )
        if self.ctx.obj.is_standalone_bakefile:
            self._lint_standalone_bakefile()

    def _lint_slow(self) -> None:
        # Hook for subclasses: the base has no slow checks, so `lint -s` adds nothing here
        pass
