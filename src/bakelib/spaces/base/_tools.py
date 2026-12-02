import os
import shutil
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import orjson
import typer

from bake import command, console
from bake._params import fast_option
from bake.utils.settings import PlatformType, bake_settings
from bakelib.utils._brew import setup_brew
from bakelib.utils._mise import (
    _strip_mise_options,
    install_mise_tools,
    local_mise_tools,
    setup_mise,
)

from ._lint import _LintSpace
from .ci_step import CiStep


def orjson_default(obj):
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, set):
        return list(obj)
    raise TypeError


def _global_keyring_env() -> dict[str, str]:
    # Prepend the global `keyring` dir so uv's subprocess provider resolves it
    # instead of the backend-less copy in a project/dev venv (via bakefile[lib]).
    path = os.environ.get("PATH", "")
    for entry in path.split(os.pathsep):
        if not entry:
            continue
        # Skip any directory inside a `.venv` (.venv/bin on POSIX,
        # .venv/Scripts on Windows) so we don't pick the venv-local keyring.
        if any(part == ".venv" for part in Path(entry).parts):
            continue
        if (Path(entry) / "keyring").exists():
            return {"PATH": f"{entry}{os.pathsep}{path}"}
    return {}


class _ToolsSpace(_LintSpace):
    def _get_supported_platforms(self) -> set[PlatformType]:
        return {"macos"}

    @contextmanager
    def _platform_tools_context(self) -> Generator[PlatformType]:
        platform = bake_settings.platform
        console.echo(f"Detected platform: {platform}")
        if platform not in self._get_supported_platforms():
            console.warning(
                f"Platform '{platform}' is not officially supported. "
                "Platform tool setup will run in dry-run mode."
            )
            overridden_dry_run = True
        else:
            overridden_dry_run = self.ctx.dry_run

        with self.ctx.override_dry_run(overridden_dry_run):
            yield platform

    def _setup_platform_tools(self, platform: PlatformType) -> None:
        _ = platform
        setup_brew(self.ctx)
        setup_mise(self.ctx)

    def _get_mise_tools(self) -> set[str]:
        return {
            "bun",
            "npm:oxfmt",
            "pipx:bakefile[extras=locked]",
            "pipx:toml-sort",
            "pipx:zerv-version",
            "pipx:pre-commit",
            "uv",
        }

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {
            # global - any location
            "bake": None,
            "bakefile": None,
            "bun": None,
            "bunx": None,
            "pre-commit": None,
            "uv": None,
            "zerv": None,
        }

    def _add_mise_tools(self) -> None:
        current_tools = local_mise_tools(self.ctx)
        required_tools = self._get_mise_tools()
        missing_tools = sorted(
            tool for tool in required_tools if _strip_mise_options(tool) not in current_tools
        )

        if not missing_tools:
            return
        with self.ctx.step("Adding missing mise tools"):
            for tool in missing_tools:
                self.ctx.run(f"mise use '{tool}'")

    def _setup_tools(self) -> None:
        self._add_mise_tools()
        install_mise_tools(self.ctx)

    def _get_install_commands(self) -> list[str]:
        return []

    def _get_ci_install_commands(self) -> list[str]:
        return self._get_install_commands()

    def _get_ci_cache_paths(self) -> set[str]:
        return set()

    def _get_ci_cache_key_files(self) -> set[str]:
        return set()

    def _get_ci_steps(self) -> dict[str, CiStep]:
        return {}

    def _get_ci_test_matrix(self) -> dict[str, str]:
        return {}

    def _get_ci_test_inputs(self) -> dict[str, str]:
        return {}

    # stack hooks, so a stack Space describes its .gitignore without managed content
    def _get_gitignore_templates(self) -> set[str]:
        return set()

    def _get_gitignore_lines(self) -> set[str]:
        return set()

    def _setup_project(self) -> None:
        for run in self._get_setup_dev_steps().values():
            run()

    def _get_setup_dev_steps(self) -> dict[str, Callable[[], object]]:
        return {
            **self._get_setup_dev_steps_before_clean(),
            "clean": self._clean_for_setup_dev,
            "pre-commit-install": lambda: self.ctx.run("pre-commit install"),
            "bakefile-sync": self._sync_standalone_bakefile,
            "install-dependencies": self._run_install_commands,
        }

    def _clean_for_setup_dev(self) -> None:
        with self.ctx.step("Cleaning"):
            self.clean(exclude_patterns=None, default_excludes=True)

    def _sync_standalone_bakefile(self) -> None:
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile sync --frozen")

    def _run_install_commands(self) -> None:
        for install_command in self._get_install_commands():
            self.ctx.run(install_command)

    # fixed spots: they run where BaseSpace puts them, whatever a filling Space's base order
    def _get_setup_dev_steps_before_clean(self) -> dict[str, Callable[[], object]]:
        return {}

    def _get_update_steps_before_upgrade(self) -> dict[str, Callable[[], object]]:
        return {}

    def _get_update_steps_after_upgrade(self) -> dict[str, Callable[[], object]]:
        return {}

    @command(help="Setup development environment")
    def setup_dev(
        self,
        fast: Annotated[
            int,
            fast_option(help="Skip steps: -f skips platform tools, -ff also skips tools"),
        ] = 0,
    ) -> None:
        self._apply_migrations()
        if fast < 1:
            with (
                self.ctx.step("Setting up platform tools"),
                self._platform_tools_context() as platform,
            ):
                self._setup_platform_tools(platform)
        if fast < 2:
            with self.ctx.step("Setting up tools"):
                self._setup_tools()
        with self.ctx.step("Setting up project"):
            self._setup_project()

    def _assert_which_path(
        self,
        tool_name: str,
        tool_paths: set[Path] | None,
    ) -> bool:
        console.cmd(f"which {tool_name}")
        if self.ctx.dry_run:
            return True

        actual_path = shutil.which(tool_name)
        if actual_path is None:
            console.error(f"{tool_name}: not found in PATH")
            return False

        actual_path = Path(actual_path).absolute()

        if tool_paths is None:
            console.success(f"{tool_name}: {actual_path}")
            return True

        for path_prefix in tool_paths:
            if actual_path.is_relative_to(path_prefix.absolute()):
                console.success(f"{tool_name}: {actual_path}")
                return True

        console.warning(f"{tool_name}: unexpected location (got {actual_path})")
        return True

    def _assert_tools(self):
        tools = self._get_required_cli_tools()
        if not tools:
            return
        with self.ctx.step("Asserting required CLI tools"):
            missing = [
                tool_name
                for tool_name, tool_paths in tools.items()
                if not self._assert_which_path(tool_name, tool_paths)
            ]
            if missing:
                console.error(f"Missing tools: {', '.join(missing)}")
                console.echo("Run `bake setup-dev` to install them.", stderr=True)
                raise typer.Exit(1)

    @command(help="List development tools")
    def tools(
        self,
        json: Annotated[
            bool,
            typer.Option("--json", "-j", help="Output as JSON"),
        ] = False,
    ) -> None:
        tools = self._get_required_cli_tools()
        if json:
            console.echo(
                orjson.dumps(tools, default=orjson_default, option=orjson.OPT_INDENT_2).decode()
            )
        else:
            console.echo("\n".join(sorted(tools.keys())))

    @command(help="Assert development environment setup")
    def assert_setup_dev(
        self,
        fast: Annotated[
            int,
            fast_option(help="Skip steps: -f skips tests, -ff skips tests and lint"),
        ] = 0,
    ) -> None:
        self._assert_tools()

        if fast < 2:
            with self.ctx.step("Linting"):
                self.lint(slow=1)  # top lint level: raise it when lint gains a level
        if fast < 1:
            if "test" in type(self).__exclude_command_methods__:
                console.info("Skipping tests: `test` is excluded")
            else:
                with self.ctx.step("Testing"):
                    self.test()

    def _update_platform_tools(self, platform: PlatformType) -> None:
        _ = platform
        setup_brew(self.ctx)

    def _update_tools(self) -> None:
        self.ctx.run("mise upgrade")
        self.ctx.run("uv python upgrade")
        self.ctx.run("uv tool upgrade --all", env=_global_keyring_env())

    def _update_project(self) -> None:
        self.ctx.run("pre-commit autoupdate")
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile lock --upgrade")
            self.ctx.run("bakefile sync")

    @command(help="Upgrade all dependencies")
    def update(
        self,
        fast: Annotated[
            int,
            fast_option(
                help="Skip steps: -f skips platform tool upgrades, -ff also skips tool upgrades"
            ),
        ] = 0,
    ) -> None:
        for run in self._get_update_steps_before_upgrade().values():
            run()
        if fast < 1:
            with (
                self.ctx.step("Upgrading platform tools"),
                self._platform_tools_context() as platform,
            ):
                self._update_platform_tools(platform)
        if fast < 2:
            with self.ctx.step("Upgrading tools"):
                self._update_tools()
        with self.ctx.step("Upgrading project"):
            self._update_project()
        # a fresh process imports the Migrations and templates the upgrades just installed
        self.ctx.run(self._bake_command("post-update"))

    @command(name="post-update", hidden=True, help="Finish `bake update` with the upgraded code")
    def post_update(self) -> None:
        self._apply_migrations()
        for run in self._get_update_steps_after_upgrade().values():
            run()
