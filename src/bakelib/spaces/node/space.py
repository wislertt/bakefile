import json
from pathlib import Path
from typing import ClassVar

import typer

from bake import command, console, style
from bakelib.spaces.base import (
    BaseSpace,
    LintStep,
    LintSteps,
    UpdateStep,
    UpdateSteps,
)

LOCKFILES: dict[str, str] = {
    "bun.lock": "bun",
    "bun.lockb": "bun",
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
}

BUN_INSTALL = "bun install --frozen-lockfile"
NPM_INSTALL = "npm ci"
PACKAGE_JSON = "package.json"


def _skipping_lifecycle_scripts(commands: list[str], install: str) -> list[str]:
    # a compromised dependency's lifecycle scripts would run with the CI runner's secrets
    return [
        f"{command} --ignore-scripts" if command == install else command for command in commands
    ]


class BaseNodeSpace(BaseSpace):
    lint_script: ClassVar[str | None] = "lint"
    typecheck_script: ClassVar[str | None] = "typecheck"

    def _package_manager(self) -> str:
        self._method_not_available("_package_manager")

    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Node"}

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | {"node"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "node": None}

    def _scripts(self) -> dict[str, str]:
        package_json = Path(PACKAGE_JSON)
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

    def _get_lint_steps(self) -> LintSteps:
        return (
            super()
            ._get_lint_steps()
            .add(
                {
                    "stray-lockfiles": LintStep(
                        self._fail_on_stray_lockfiles, tier="fast", at="check", parallel=True
                    ),
                    # the repo's own script may fix files, so it runs with the formatters
                    "lint-script": LintStep(
                        lambda: self._run_script_if_present(self.lint_script),
                        tier="fast",
                        at="format",
                    ),
                    "typecheck-script": LintStep(
                        lambda: self._run_script_if_present(self.typecheck_script),
                        tier="fast",
                        at="check",
                        parallel=True,
                    ),
                }
            )
        )

    def _run_script_if_present(self, name: str | None) -> None:
        if name and name in self._scripts():
            self._run_script(name)


class BunSpace(BaseNodeSpace):
    def _package_manager(self) -> str:
        return "bun"

    def _get_install_commands(self) -> list[str]:
        return [*super()._get_install_commands(), BUN_INSTALL]

    def _get_ci_install_commands(self) -> list[str]:
        return _skipping_lifecycle_scripts(super()._get_ci_install_commands(), BUN_INSTALL)

    def _get_ci_cache_paths(self) -> set[str]:
        return super()._get_ci_cache_paths() | {"~/.bun/install/cache", "node_modules"}

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {"bun.lock", PACKAGE_JSON}

    def _get_update_steps(self) -> UpdateSteps:
        update = UpdateStep(lambda: self.ctx.run("bun update"), at="project", parallel=True)
        return super()._get_update_steps().add({"bun-update": update})


class NpmSpace(BaseNodeSpace):
    def _package_manager(self) -> str:
        return "npm"

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "npm": None}

    def _get_install_commands(self) -> list[str]:
        return [*super()._get_install_commands(), NPM_INSTALL]

    def _get_ci_install_commands(self) -> list[str]:
        return _skipping_lifecycle_scripts(super()._get_ci_install_commands(), NPM_INSTALL)

    def _get_ci_cache_paths(self) -> set[str]:
        # npm ci deletes node_modules, so only the download cache is worth keeping
        return super()._get_ci_cache_paths() | {"~/.npm"}

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {"package-lock.json", PACKAGE_JSON}

    def _get_update_steps(self) -> UpdateSteps:
        update = UpdateStep(lambda: self.ctx.run("npm update"), at="project", parallel=True)
        return super()._get_update_steps().add({"npm-update": update})
