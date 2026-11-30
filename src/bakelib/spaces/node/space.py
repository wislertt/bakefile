import json
from pathlib import Path

import typer

from bake import command, console, style
from bakelib.spaces.base import BaseSpace

LOCKFILES: dict[str, str] = {
    "bun.lock": "bun",
    "bun.lockb": "bun",
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
}


class BaseNodeSpace(BaseSpace):
    def _package_manager(self) -> str:
        self._method_not_available("_package_manager")

    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Node"}

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | {"node"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "node": None}

    def _scripts(self) -> dict[str, str]:
        package_json = Path("package.json")
        if not package_json.exists():
            return {}
        return json.loads(package_json.read_text()).get("scripts", {})

    def _run_script(self, name: str) -> None:
        self.ctx.run(f"{self._package_manager()} run {name}")

    def _run_script_or_not_available(self, name: str) -> None:
        if name not in self._scripts():
            self._command_not_available(name)
        self._run_script(name)

    def test(self) -> None:
        self._run_script_or_not_available("test")

    @command(help="Build through the package.json build script")
    def build(self) -> None:
        self._run_script_or_not_available("build")

    def _fail_on_stray_lockfiles(self) -> None:
        package_manager = self._package_manager()
        stray = [
            name
            for name, owner in LOCKFILES.items()
            if owner != package_manager and Path(name).exists()
        ]
        if not stray:
            return
        for name in stray:
            console.error(
                f"{style.code(name)} is a {LOCKFILES[name]} lockfile, but this repo uses "
                f"{package_manager} ({type(self).__name__}): delete it",
                highlight=False,
            )
        raise typer.Exit(1)

    def _lint_fast(self) -> None:
        self._fail_on_stray_lockfiles()
        super()._lint_fast()
        if "lint" in self._scripts():
            self._run_script("lint")


class BunSpace(BaseNodeSpace):
    def _package_manager(self) -> str:
        return "bun"

    def _setup_project(self) -> None:
        super()._setup_project()
        self.ctx.run("bun install --frozen-lockfile")

    def _update_project(self) -> None:
        super()._update_project()
        self.ctx.run("bun update")


class NpmSpace(BaseNodeSpace):
    def _package_manager(self) -> str:
        return "npm"

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "npm": None}

    def _setup_project(self) -> None:
        super()._setup_project()
        self.ctx.run("npm ci")

    def _update_project(self) -> None:
        super()._update_project()
        self.ctx.run("npm update")
