from pathlib import Path
from typing import ClassVar

from bake import command
from bakelib.spaces.base import BaseSpace


class TrivySpace(BaseSpace):
    trivyignore_file: ClassVar[str | None] = ".trivyignore.yaml"

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | {"trivy"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["trivy"] = None
        return tools

    @command(help="Scan the project for vulnerable dependencies and secrets with trivy")
    def scan(self) -> None:
        self._trivy_scan()

    def _trivy_scan(self) -> None:
        ignorefile = (
            ["--ignorefile", self.trivyignore_file]
            if self.trivyignore_file and Path(self.trivyignore_file).exists()
            else []
        )
        self.ctx.run(" ".join(["trivy fs --exit-code 1", *ignorefile, "."]))
