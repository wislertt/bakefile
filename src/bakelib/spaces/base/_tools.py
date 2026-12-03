import os
import shlex
import shutil
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from enum import IntEnum
from functools import partial
from pathlib import Path
from typing import Annotated, Any

import orjson
import typer

from bake import command, console
from bake._params import fast_option
from bake.ui.run.step import INTERRUPTED_EXIT_CODE
from bake.utils.settings import (
    ENV__BAKE_CONCURRENCY_BUDGET,
    ENV__BAKE_ROW_WIDTH,
    ENV__BAKE_RUN_SUMMARY_FILE,
    PlatformType,
)
from bakelib._params import (
    ConcurrencyOption,
    ExcludeOption,
    FailFastOption,
    IncludeOption,
    PlanOption,
    tier_option,
)
from bakelib.utils._mise import (
    _strip_mise_options,
    install_mise_tools,
    local_mise_tools,
    setup_mise,
)

from ._lint import _LintSpace
from .machine_lock import BREW_MACHINE_LOCK
from .step_runner import (
    PlannedStep,
    RowWidth,
    StepAround,
    SteppedPlan,
    StepsResult,
    plan_stepped_or_exit,
    plan_steps_or_exit,
    row_name_width,
    run_stepped,
    run_stepped_command,
)
from .steps import (
    MACHINE_TIERS,
    PLATFORM_TIER,
    SETUP_DEV_CHECKPOINTS,
    SETUP_DEV_TIERS,
    TOOLS_TIER,
    UPDATE_CHECKPOINTS,
    UPDATE_DEFAULT_TIER,
    UPDATE_POST_CHECKPOINT,
    UPDATE_TIERS,
    CiStep,
    SetupDevStep,
    SetupDevSteps,
    SetupDevTier,
    Steps,
    StepT,
    UpdateStep,
    UpdateSteps,
    Warn,
)

_FORCE_COLOR_VARIABLES = ("FORCE_COLOR", "CLICOLOR_FORCE")

_FastOption = Annotated[
    int, fast_option(help="Skip steps: -f skips the platform tier, -ff also skips tools")
]
_TierOption = Annotated[
    SetupDevTier | None, typer.Option("--tier", help="Run only the steps of this tier")
]
_SetupDevTierOption = Annotated[list[str] | None, tier_option(SETUP_DEV_TIERS)]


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
    return item.step.at == UPDATE_POST_CHECKPOINT


_UpdateTierOption = Annotated[list[str] | None, tier_option(UPDATE_TIERS)]


@dataclass(frozen=True)
class _UpdateFlags:
    fast: int = 0
    tier: Sequence[str] | None = None
    include: Sequence[str] | None = None
    exclude: Sequence[str] | None = None
    fail_fast: bool = True
    concurrency: int = 0

    def as_args(self) -> list[str]:
        args: list[str] = []
        if self.fast:
            args.append("-" + "f" * self.fast)
        for option, values in (
            ("--tier", self.tier),
            ("--include", self.include),
            ("--exclude", self.exclude),
        ):
            for value in values or ():
                args += [option, value]
        if not self.fail_fast:
            args.append("--no-fail-fast")
        if self.concurrency:
            args += ["--concurrency", str(self.concurrency)]
        return args


@dataclass(frozen=True)
class _StepFlags:
    fast: int = 0
    tier: SetupDevTier | None = None
    include: Sequence[str] | None = None
    exclude: Sequence[str] | None = None
    fail_fast: bool = True
    concurrency: int = 0

    @property
    def tiers(self) -> tuple[str, ...]:
        # -f drops the platform tier and -ff the tools tier too; --tier runs that tier alone
        if self.tier is not None:
            return (self.tier,)
        return MACHINE_TIERS[min(self.fast, len(MACHINE_TIERS) - 1) :]

    def as_args(self) -> list[str]:
        args: list[str] = []
        if self.fast:
            args.append("-" + "f" * self.fast)
        if self.tier is not None:
            args += ["--tier", self.tier]
        for option, patterns in (("--include", self.include), ("--exclude", self.exclude)):
            for pattern in patterns or ():
                args += [option, pattern]
        if not self.fail_fast:
            args.append("--no-fail-fast")
        if self.concurrency:
            args += ["--concurrency", str(self.concurrency)]
        return args


class _ToolsSpace(_LintSpace):
    def _get_supported_platforms(self) -> set[PlatformType]:
        return {"macos"}

    def _platform_supported(self) -> bool:
        return self.ctx.platform in self._get_supported_platforms()

    def _platform_steps_alone_if_unsupported(self, steps: Steps[StepT]) -> Steps[StepT]:
        if self._platform_supported():
            return steps
        # the dry-run override is process-wide, so a platform step must not share a batch
        for name, step in list(steps.items()):
            if step.tier == PLATFORM_TIER and step.parallel:
                steps.replace(name, parallel=False)
        return steps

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
        if self.ctx.verbosity:
            # between folded rows it reads as noise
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

    def _brew_steps(self, step: Callable[..., StepT]) -> dict[str, StepT]:
        return {
            "brew-update": step(lambda: self.ctx.run("brew update")),
            # a cask upgrade may ask for the sudo password, so only this step keeps the terminal
            "brew-upgrade": step(
                lambda: self.ctx.run("brew upgrade --yes", interactive=True), interactive=True
            ),
            "brew-cleanup": step(lambda: self.ctx.run("brew cleanup")),
        }

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        platform = partial(
            SetupDevStep, tier=PLATFORM_TIER, at="platform", machine_lock=BREW_MACHINE_LOCK
        )
        project = partial(SetupDevStep, at="project", parallel=True)
        return SetupDevSteps(
            {
                "apply-migrations": SetupDevStep(self._apply_pending_migrations, at="pre"),
                **self._brew_steps(platform),
                # brew install fails on a concurrent brew run, so it takes brew's lock too
                "mise": platform(lambda: setup_mise(self.ctx)),
                # first at tools and alone: it provides uv and rustup for the tools steps after it
                "mise-tools": SetupDevStep(self._install_mise_tools, tier=TOOLS_TIER, at="tools"),
                # first at project and alone: it may remove the venv the project steps fill
                "clean": SetupDevStep(self._clean_for_setup_dev, at="project"),
                "pre-commit-install": project(lambda: self.ctx.run("pre-commit install")),
                **(
                    {"pep723-bakefile-sync": project(self._sync_bakefile_level)}
                    if self.ctx.obj.is_standalone_bakefile
                    else {}
                ),
                "install-dependencies": project(self._run_install_commands),
            },
            checkpoints=SETUP_DEV_CHECKPOINTS,
            tiers=SETUP_DEV_TIERS,
            default_tier=PLATFORM_TIER,
        )

    def _clean_for_setup_dev(self) -> None:
        self.clean(exclude_patterns=None, default_excludes=True)

    def _sync_bakefile_level(self) -> None:
        self.ctx.run("bakefile sync --frozen")

    def _run_install_commands(self) -> None:
        for install_command in self._get_install_commands():
            self.ctx.run(install_command)

    def _upgrade_mise_tools(self) -> Warn | None:
        result = self.ctx.run("mise upgrade", check=False, capture_output=True)
        if result.returncode == 0:
            return None
        if result.returncode == INTERRUPTED_EXIT_CODE:
            raise typer.Exit(result.returncode)
        # TODO: let this fail again once brew's mise can verify attestations: https://github.com/jdx/mise/issues/16409
        return Warn(
            "mise upgrade failed, so some tools may be out of date",
            output="\n".join(part for part in (result.stdout, result.stderr) if part),
            hint="known issue with Homebrew's mise: https://github.com/jdx/mise/issues/16409",
        )

    def _get_update_steps(self) -> UpdateSteps:
        tools = partial(UpdateStep, tier=TOOLS_TIER, at="tools", parallel=True)
        project = partial(UpdateStep, at="project", parallel=True)
        # only a bakefile with PEP 723 metadata has a lock and an environment of its own
        bakefile_level = (
            {"pep723-bakefile-upgrade": project(self._upgrade_bakefile_level)}
            if self.ctx.obj.is_standalone_bakefile
            else {}
        )
        return UpdateSteps(
            {
                **self._brew_steps(
                    partial(
                        UpdateStep,
                        tier=PLATFORM_TIER,
                        at="platform",
                        machine_lock=BREW_MACHINE_LOCK,
                    )
                ),
                # alone and first: it can replace uv itself, so the uv steps start after it
                "mise-upgrade": UpdateStep(self._upgrade_mise_tools, tier=TOOLS_TIER, at="tools"),
                "uv-python-upgrade": tools(lambda: self.ctx.run("uv python upgrade")),
                "uv-tool-upgrade": tools(
                    lambda: self.ctx.run("uv tool upgrade --all", env=_global_keyring_env())
                ),
                "pre-commit-autoupdate": project(lambda: self.ctx.run("pre-commit autoupdate")),
                **bakefile_level,
                "apply-migrations": UpdateStep(
                    self._apply_pending_migrations, at=UPDATE_POST_CHECKPOINT
                ),
            },
            checkpoints=UPDATE_CHECKPOINTS,
            tiers=UPDATE_TIERS,
            default_tier=UPDATE_DEFAULT_TIER,
        )

    def _upgrade_bakefile_level(self) -> None:
        self.ctx.run("bakefile lock --upgrade")
        self.ctx.run("bakefile sync")

    def _plan_tiered_steps(
        self, get_steps: Callable[[], Steps[Any]], flags: _StepFlags
    ) -> list[PlannedStep]:
        return plan_steps_or_exit(
            get_steps, tiers=flags.tiers, include=flags.include, exclude=flags.exclude
        )

    def _run_stepped_command_with_platform(
        self,
        command: str,
        planned: list[PlannedStep],
        stages: type[IntEnum],
        flags: _StepFlags | _UpdateFlags,
        *,
        show_plan: bool = False,
        then: Callable[[StepsResult], None] | None = None,
        name_width: RowWidth | None = None,
    ) -> None:
        run_stepped_command(
            self.ctx,
            command,
            planned if show_plan else self._alone_on_an_unsupported_platform(planned),
            stages,
            show_plan=show_plan,
            fail_fast=flags.fail_fast,
            concurrency=flags.concurrency,
            around=self._platform_step_context(),
            then=then,
            name_width=name_width,
        )

    @command(help="Setup development environment")
    def setup_dev(
        self,
        fast: _FastOption = 0,
        tier: _SetupDevTierOption = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        plan: PlanOption = False,
        fail_fast: FailFastOption = True,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        run_stepped(
            self.ctx,
            "setup-dev",
            lambda: self._platform_steps_alone_if_unsupported(self._get_setup_dev_steps()),
            fast=fast,
            tier=tier,
            include=include,
            exclude=exclude,
            plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
            around=self._platform_step_context(),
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
        fast: _FastOption = 0,
        tier: _UpdateTierOption = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        plan: PlanOption = False,
        fail_fast: FailFastOption = True,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        flags = _UpdateFlags(fast, tier, include, exclude, fail_fast, concurrency)
        stepped = self._plan_update(flags)
        if plan:
            stepped.show()
            return
        planned = stepped.planned
        post = [item for item in planned if _runs_in_post_update(item)]
        handed_over = [item.name for item in post if item.selected]
        # post-update counts these itself only when it starts
        post_not_run = [item.name for item in post if item.tier_left_out]

        def hand_over(result: StepsResult) -> None:
            if not handed_over:
                result.not_run += post_not_run
            elif result.interrupted or (fail_fast and result.failed):
                # one tally for the whole update: these steps never started either
                result.skipped += handed_over
                result.not_run += post_not_run
            else:
                # keep going: the steps of post-update run after a failure, which still counts
                self._start_post_update(result, flags, width)

        own = [item for item in planned if not _runs_in_post_update(item)]
        # post-update plans the same steps, so the rows of both processes line up
        width = RowWidth(row_name_width(planned))
        self._run_stepped_command_with_platform(
            "update", own, IntEnum, flags, then=hand_over, name_width=width
        )

    @command(name="post-update", hidden=True, help="Finish `bake update` with the upgraded code")
    def post_update(
        self,
        fast: _FastOption = 0,
        tier: _UpdateTierOption = None,
        include: IncludeOption = None,
        exclude: ExcludeOption = None,
        fail_fast: FailFastOption = True,
        concurrency: ConcurrencyOption = 0,
    ) -> None:
        flags = _UpdateFlags(fast, tier, include, exclude, fail_fast, concurrency)
        planned = self._plan_update(flags).planned
        after = [item for item in planned if _runs_in_post_update(item)]
        # wider than its plan when a row of update was
        width = RowWidth(max(row_name_width(planned), int(os.environ.get(ENV__BAKE_ROW_WIDTH, 0))))
        self._run_stepped_command_with_platform(
            "post-update", after, IntEnum, flags, name_width=width
        )

    def _plan_update(self, flags: _UpdateFlags) -> SteppedPlan:
        return plan_stepped_or_exit(
            self._get_update_steps,
            fast=flags.fast,
            tier=flags.tier,
            include=flags.include,
            exclude=flags.exclude,
        )

    def _start_post_update(self, result: StepsResult, flags: _UpdateFlags, width: RowWidth) -> None:
        # one log for both processes: the new one is told to colour only where this one does
        env: dict[str, str | None] = (
            {} if console.err.color_system else dict.fromkeys(_FORCE_COLOR_VARIABLES)
        )
        command = self._bake_command(shlex.join(["post-update", *flags.as_args()]))
        if self.ctx.dry_run:
            self.ctx.run(command, interactive=True, env=env)
            return
        with tempfile.TemporaryDirectory(prefix="bake-run-summary-") as folder:
            summary_file = Path(folder) / "run-summary.json"
            # passed by hand: bake strips internal variables from every command it runs
            env[ENV__BAKE_RUN_SUMMARY_FILE] = str(summary_file)
            if budget := os.environ.get(ENV__BAKE_CONCURRENCY_BUDGET):
                env[ENV__BAKE_CONCURRENCY_BUDGET] = budget
            env[ENV__BAKE_ROW_WIDTH] = str(width.value)
            started = time.monotonic()
            exit_code = 1
            try:
                # a fresh process imports what the upgrades installed; it gets the terminal,
                # and no row of its own: its steps read as steps of update
                exit_code = self.ctx.run(
                    command, interactive=True, env=env, check=False, echo=False
                ).returncode
            except KeyboardInterrupt:
                exit_code = INTERRUPTED_EXIT_CODE
                result.interrupted = True
                raise
            finally:
                result.seconds += time.monotonic() - started
                self._merge_post_update(result, summary_file, command, exit_code)
        if exit_code:
            # it may have failed outside a step, so update fails whatever the merged tally says
            raise typer.Exit(1)

    def _merge_post_update(
        self, result: StepsResult, summary_file: Path, command: str, exit_code: int
    ) -> None:
        reported = self.ctx.summary.absorb(summary_file)
        if reported is None:
            # it had no row, so the entry names the command to run again
            self.ctx.summary.error(
                f"post-update ended without reporting its steps (exit {exit_code}): {command}",
                markup=False,
            )
            return
        for steps in reported:
            result.passed += steps.passed
            result.warned += steps.warned
            result.failed += steps.failed
            result.skipped += steps.skipped
            result.not_run += steps.not_run
            result.interrupted = result.interrupted or steps.interrupted
        if exit_code and not result.interrupted and not any(steps.failed for steps in reported):
            # it failed outside a step, so the tally alone would read as a pass
            self.ctx.summary.error(
                f"post-update failed (exit {exit_code}): {command}", markup=False
            )
