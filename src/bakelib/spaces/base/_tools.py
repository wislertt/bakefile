import os
import shlex
import shutil
import tempfile
import time
from collections.abc import Generator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Annotated

import orjson
import typer

from bake import command, console
from bake._params import fast_option
from bake.utils.settings import ENV__BAKE_RUN_SUMMARY_FILE, PlatformType
from bakelib._params import (
    ConcurrencyOption,
    ExcludeOption,
    FailFastOption,
    IncludeOption,
    PlanOption,
)
from bakelib.utils._brew import setup_brew
from bakelib.utils._mise import (
    _strip_mise_options,
    install_mise_tools,
    local_mise_tools,
    setup_mise,
)

from ._lint import _LintSpace
from .step_runner import (
    PlannedStep,
    StepAround,
    StepsInterrupted,
    StepsResult,
    add_tally,
    plan_steps,
    run_stepped_command,
    run_steps,
)
from .steps import (
    CiStep,
    SetupDevStage,
    SetupDevStep,
    SetupDevSteps,
    SetupDevTier,
    UpdateStage,
    UpdateStep,
    UpdateSteps,
    UpdateTier,
)

PLATFORM_TIER = "platform"
TIERS = (PLATFORM_TIER, "tools", "project")
_FORCE_COLOR_VARIABLES = ("FORCE_COLOR", "CLICOLOR_FORCE")
_INTERRUPTED_EXIT_CODE = 130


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


def _runs_in_post_update(item: PlannedStep) -> bool:
    return item.step.resolved_priority >= UpdateStage.POST


def _tiers_from(fast: int, tier: str | None) -> tuple[str, ...]:
    # -f drops the platform tier and -ff the tools tier too; --tier runs that tier alone
    if tier is not None:
        return (tier,)
    return TIERS[min(fast, len(TIERS) - 1) :]


class _ToolsSpace(_LintSpace):
    def _get_supported_platforms(self) -> set[PlatformType]:
        return {"macos"}

    def _platform_supported(self) -> bool:
        return self.ctx.platform in self._get_supported_platforms()

    def _alone_on_an_unsupported_platform(self, plan: list[PlannedStep]) -> list[PlannedStep]:
        if self._platform_supported():
            return plan
        # the dry-run override is process-wide, so a platform step must not share a batch
        return [
            replace(item, step=replace(item.step, parallel=False))
            if item.step.tier == PLATFORM_TIER
            else item
            for item in plan
        ]

    def _announce_platform(self) -> None:
        console.echo(f"Detected platform: {self.ctx.platform}")
        if not self._platform_supported():
            console.warning(
                f"Platform '{self.ctx.platform}' is not officially supported. "
                "Platform steps will run in dry-run mode."
            )

    def _platform_dry_run(self) -> AbstractContextManager[None]:
        return self.ctx.override_dry_run(self.ctx.dry_run or not self._platform_supported())

    def _platform_step_context(self) -> StepAround:
        announced = False

        @contextmanager
        def around(item: PlannedStep) -> Generator[None]:
            nonlocal announced
            if item.step.tier != PLATFORM_TIER:
                yield
                return
            if not announced:
                # once per run, before the first platform step's row
                announced = True
                self._announce_platform()
            with self._platform_dry_run():
                yield

        return around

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

    def _install_mise_tools(self) -> None:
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

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        platform = partial(SetupDevStep, tier="platform", machine_lock="brew")
        project = partial(SetupDevStep, parallel=True)
        return SetupDevSteps(
            {
                "apply-migrations": SetupDevStep(
                    self._apply_pending_migrations, priority=SetupDevStage.PRE
                ),
                # a cask upgrade may ask for the sudo password
                "brew": platform(lambda: setup_brew(self.ctx), interactive=True),
                # brew install fails on a concurrent brew run, so it takes brew's lock too
                "mise": platform(lambda: setup_mise(self.ctx)),
                # an anchor: it provides uv and rustup for the tools steps after it
                "mise-tools": SetupDevStep(
                    self._install_mise_tools, tier="tools", priority=SetupDevStage.TOOLS - 5
                ),
                # an anchor: it may remove the venv, so the project steps come after it
                "clean": SetupDevStep(
                    self._clean_for_setup_dev, priority=SetupDevStage.PROJECT - 5
                ),
                "pre-commit-install": project(lambda: self.ctx.run("pre-commit install")),
                "bakefile-sync": project(self._sync_standalone_bakefile),
                "install-dependencies": project(self._run_install_commands),
            }
        )

    def _clean_for_setup_dev(self) -> None:
        self.clean(exclude_patterns=None, default_excludes=True)

    def _sync_standalone_bakefile(self) -> None:
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile sync --frozen")

    def _run_install_commands(self) -> None:
        for install_command in self._get_install_commands():
            self.ctx.run(install_command)

    def _get_update_steps(self) -> UpdateSteps:
        tools = partial(UpdateStep, tier="tools", parallel=True)
        project = partial(UpdateStep, parallel=True)
        return UpdateSteps(
            {
                # a cask upgrade may ask for the sudo password
                "brew": UpdateStep(
                    lambda: setup_brew(self.ctx),
                    tier="platform",
                    machine_lock="brew",
                    interactive=True,
                ),
                # an anchor: it can replace uv itself, so the uv steps start after it
                "mise-upgrade": UpdateStep(
                    lambda: self.ctx.run("mise upgrade"),
                    tier="tools",
                    priority=UpdateStage.TOOLS - 5,
                ),
                "uv-python-upgrade": tools(lambda: self.ctx.run("uv python upgrade")),
                "uv-tool-upgrade": tools(
                    lambda: self.ctx.run("uv tool upgrade --all", env=_global_keyring_env())
                ),
                "pre-commit-autoupdate": project(lambda: self.ctx.run("pre-commit autoupdate")),
                "bakefile-upgrade": project(self._upgrade_standalone_bakefile),
                "apply-migrations": UpdateStep(
                    self._apply_pending_migrations, priority=UpdateStage.POST
                ),
            }
        )

    def _upgrade_standalone_bakefile(self) -> None:
        if self.ctx.obj.is_standalone_bakefile:
            self.ctx.run("bakefile lock --upgrade")
            self.ctx.run("bakefile sync")

    @command(help="Setup development environment")
    def setup_dev(
        self,
        fast: Annotated[
            int,
            fast_option(help="Skip steps: -f skips the platform tier, -ff also skips tools"),
        ] = 0,
        tier: Annotated[
            SetupDevTier | None, typer.Option("--tier", help="Run only the steps of this tier")
        ] = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        plan: PlanOption = False,
        fail_fast: FailFastOption = True,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        planned = self._plan_setup_dev_steps(fast=fast, tier=tier, include=include, exclude=exclude)
        run_stepped_command(
            self.ctx,
            "setup-dev",
            planned if plan else self._alone_on_an_unsupported_platform(planned),
            SetupDevStage,
            show_plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
            around=self._platform_step_context(),
        )

    def _plan_setup_dev_steps(
        self,
        *,
        fast: int = 0,
        tier: SetupDevTier | None = None,
        include: Sequence[str] | None = None,
        exclude: Sequence[str] | None = None,
    ) -> list[PlannedStep]:
        return plan_steps(
            self._get_setup_dev_steps(),
            tiers=_tiers_from(fast, tier),
            include=include,
            exclude=exclude,
        )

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

    @command(help="Upgrade all dependencies")
    def update(
        self,
        fast: Annotated[
            int,
            fast_option(help="Skip steps: -f skips the platform tier, -ff also skips tools"),
        ] = 0,
        tier: Annotated[
            UpdateTier | None, typer.Option("--tier", help="Run only the steps of this tier")
        ] = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        plan: PlanOption = False,
        fail_fast: FailFastOption = True,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        planned = self._plan_update_steps(fast=fast, tier=tier, include=include, exclude=exclude)
        if plan:
            run_stepped_command(
                self.ctx, "update", planned, UpdateStage, show_plan=True, fail_fast=fail_fast
            )
            return
        own = [item for item in planned if not _runs_in_post_update(item)]
        handed_over = [
            item.name for item in planned if item.selected and _runs_in_post_update(item)
        ]
        result: StepsResult | None = None
        post_update_failed = False
        try:
            try:
                result = run_steps(
                    self.ctx,
                    self._alone_on_an_unsupported_platform(own),
                    fail_fast=fail_fast,
                    concurrency=concurrency,
                    around=self._platform_step_context(),
                )
            except StepsInterrupted as exc:
                result = exc.result
                result.skipped += handed_over
                raise
            if handed_over and fail_fast and result.failed:
                # one tally for the whole update: these steps never started either
                result.skipped += handed_over
            elif handed_over:
                # keep going: the steps of post-update run after a failure, which still counts
                post_update_failed = self._start_post_update(
                    result, fast, tier, include, exclude, fail_fast, concurrency
                )
        finally:
            # a dry run ran nothing, so it has no result to report
            if result is not None and not self.ctx.dry_run:
                add_tally(self.ctx.summary, "update", result)
        if result.failed or post_update_failed:
            raise typer.Exit(1)

    @command(name="post-update", hidden=True, help="Finish `bake update` with the upgraded code")
    def post_update(
        self,
        fast: Annotated[int, fast_option(help="As in update")] = 0,
        tier: Annotated[UpdateTier | None, typer.Option("--tier", help="As in update")] = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        fail_fast: FailFastOption = True,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        planned = self._plan_update_steps(fast=fast, tier=tier, include=include, exclude=exclude)
        self._run_update_steps(
            "post-update",
            [item for item in planned if _runs_in_post_update(item)],
            fail_fast=fail_fast,
            concurrency=concurrency,
        )

    def _plan_update_steps(
        self,
        *,
        fast: int = 0,
        tier: UpdateTier | None = None,
        include: Sequence[str] | None = None,
        exclude: Sequence[str] | None = None,
    ) -> list[PlannedStep]:
        return plan_steps(
            self._get_update_steps(),
            tiers=_tiers_from(fast, tier),
            include=include,
            exclude=exclude,
        )

    def _run_update_steps(
        self, command: str, planned: list[PlannedStep], *, fail_fast: bool, concurrency: int
    ) -> None:
        run_stepped_command(
            self.ctx,
            command,
            self._alone_on_an_unsupported_platform(planned),
            UpdateStage,
            show_plan=False,
            fail_fast=fail_fast,
            concurrency=concurrency,
            around=self._platform_step_context(),
        )

    def _start_post_update(
        self,
        result: StepsResult,
        fast: int,
        tier: UpdateTier | None,
        include: Sequence[str] | None,
        exclude: Sequence[str] | None,
        fail_fast: bool,
        concurrency: int,
    ) -> bool:
        args = ["post-update"]
        if fast:
            args.append("-" + "f" * fast)
        if tier is not None:
            args += ["--tier", tier]
        for option, patterns in (("--include", include), ("--exclude", exclude)):
            for pattern in patterns or ():
                args += [option, pattern]
        if not fail_fast:
            args.append("--no-fail-fast")
        if concurrency:
            args += ["--concurrency", str(concurrency)]
        # in a log the forced colour would make the new process draw live rows into it
        env: dict[str, str | None] = (
            {} if console.err.is_interactive else dict.fromkeys(_FORCE_COLOR_VARIABLES)
        )
        command = self._bake_command(shlex.join(args))
        if self.ctx.dry_run:
            self.ctx.run(command, interactive=True, env=env)
            return False
        with tempfile.TemporaryDirectory(prefix="bake-run-summary-") as folder:
            summary_file = Path(folder) / "run-summary.json"
            # passed by hand: bake strips internal variables from every command it runs
            env[ENV__BAKE_RUN_SUMMARY_FILE] = str(summary_file)
            started = time.monotonic()
            exit_code = 1
            try:
                # a fresh process imports what the upgrades installed; it gets the terminal
                exit_code = self.ctx.run(command, interactive=True, env=env, check=False).returncode
            except KeyboardInterrupt:
                exit_code = _INTERRUPTED_EXIT_CODE
                result.interrupted = True
                raise
            finally:
                result.seconds += time.monotonic() - started
                self._merge_post_update(result, summary_file, exit_code)
        return exit_code != 0

    def _merge_post_update(self, result: StepsResult, summary_file: Path, exit_code: int) -> None:
        reported = self.ctx.summary.absorb(summary_file)
        if reported is None:
            self.ctx.summary.error(
                f"post-update ended without reporting its steps (exit {exit_code})"
            )
            return
        for steps in reported:
            result.passed += steps.passed
            result.failed += steps.failed
            result.skipped += steps.skipped
            result.interrupted = result.interrupted or steps.interrupted
        if exit_code and not result.interrupted and not any(steps.failed for steps in reported):
            # it failed outside a step, so the tally alone would read as a pass
            self.ctx.summary.error(f"post-update failed (exit {exit_code})")
