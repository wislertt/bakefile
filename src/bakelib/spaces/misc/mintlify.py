from pathlib import Path

from bake import command
from bakelib.spaces.base import BaseSpace, LintStep, LintSteps


class MintlifySpace(BaseSpace):
    mintlify_docs_dir: Path = Path("docs/site")

    @command(help="Run the Mintlify docs dev server")
    def docs(self) -> None:
        self.ctx.run("mint dev", cwd=self.mintlify_docs_dir)

    @command(help="Check the Mintlify docs for broken links")
    def docs_check(self) -> None:
        self.ctx.run("mint broken-links", cwd=self.mintlify_docs_dir)

    def _get_mise_tools(self) -> set[str]:
        return {*super()._get_mise_tools(), "npm:mint"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "mint": None}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        docs_check = LintStep(
            self.docs_check,
            at="check",
            parallel=True,
            help="Check the Mintlify docs for broken links",
        )
        return super()._get_lint_steps(**options).add({"docs-check": docs_check})
