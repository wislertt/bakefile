import os
import shlex
import shutil
import tempfile
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Annotated, Unpack, cast

import typer

from bake import SteppedOptions, command, console, stepped_command, stepped_options
from bake._params import fast_option
from bake.bakebook.stepped import StepsT
from bake.steps.runner import (
    PlannedStep,
    RowWidth,
    SteppedPlan,
    StepRunOptions,
    StepSelectionKwargs,
    StepsResult,
    plan_stepped_or_exit,
    row_name_width,
    run_stepped_command,
)
from bake.steps.steps import ContextSpan, StepT
from bake.ui.run.step import interrupted_exit_code
from bake.utils.json_text import to_json_text
from bake.utils.settings import (
    ENV__BAKE_CONCURRENCY_BUDGET,
    ENV__BAKE_ROW_WIDTH,
    ENV__BAKE_RUN_SUMMARY_FILE,
    PlatformType,
)
from bakelib.utils._mise import (
    MISE_RELEASE_AGE,
    add_missing_mise_tools,
    install_mise_tools,
    lock_mise_release_age,
    mise_config,
    mise_locks,
    needs_trust_only_for_bake_settings,
    setup_mise,
    upgrade_mise_tools,
)
from bakelib.utils._release_age import (
    ReleaseAgeFile,
    ScriptReleaseAge,
    TomlReleaseAge,
    WritableReleaseAgeFile,
    in_days,
)

from ._lint import _LintSpace
from .ci_context import NO_CI_CONTEXT, CiContext
from .steps import (
    BREW_MACHINE_LOCK,
    MISE_MACHINE_LOCK,
    PLATFORM_PHASE,
    PLATFORM_TIER,
    SETUP_DEV_DEFAULT_TIER,
    SETUP_DEV_PHASES,
    SETUP_DEV_TIERS,
    TOOLS_TIER,
    UPDATE_DEFAULT_TIER,
    UPDATE_PHASES,
    UPDATE_POST_PHASE,
    UPDATE_TIERS,
    BuildTarget,
    CiStep,
    DeployJob,
    OptIn,
    RegistryJob,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)

_FORCE_COLOR_VARIABLES = ("FORCE_COLOR", "CLICOLOR_FORCE")
APPLY_MIGRATIONS_HELP = "Apply the pending Migrations"


def _global_keyring_env() -> dict[str, str]:
    # the global keyring first, since a venv's copy (via bakefile[lib]) has no backend
    path = os.environ.get("PATH", "")
    for entry in path.split(os.pathsep):
        if not entry:
            continue
        # .venv/bin or .venv/Scripts holds the venv's keyring
        if any(part == ".venv" for part in Path(entry).parts):
            continue
        if (Path(entry) / "keyring").exists():
            return {"PATH": f"{entry}{os.pathsep}{path}"}
    return {}


def _split_at_post(stepped: SteppedPlan) -> tuple[list[PlannedStep], list[PlannedStep]]:
    # a phase a child adds after post also needs the upgraded code
    later = stepped.steps.phases[stepped.steps.phases.index(UPDATE_POST_PHASE) :]
    own = [item for item in stepped.planned if item.step.at not in later]
    post = [item for item in stepped.planned if item.step.at in later]
    return own, post


@dataclass(frozen=True, kw_only=True)
class _UpdateFlags:
    selection: StepSelectionKwargs
    fail_fast: bool = True
    concurrency: int = 0
    verbose: bool = False

    @classmethod
    def from_options(cls, options: SteppedOptions) -> "_UpdateFlags":
        selection = cast(
            StepSelectionKwargs,
            {
                key: value
                for key, value in options.items()
                if key in StepSelectionKwargs.__optional_keys__
            },
        )
        return cls(
            selection=selection,
            fail_fast=options.get("fail_fast", True),
            concurrency=options.get("concurrency", 0),
            verbose=options.get("verbose", False),
        )

    def as_args(self) -> list[str]:
        args: list[str] = []
        if fast := self.selection.get("fast", 0):
            args.append("-" + "f" * fast)
        if slow := self.selection.get("slow", 0):
            args.append("-" + "s" * slow)
        if self.selection.get("all_tiers", False):
            args.append("--all-tiers")
        if self.selection.get("no_tiers", False):
            args.append("--no-tiers")
        for option, values in (
            ("--tier", self.selection.get("tier")),
            ("--include", self.selection.get("include")),
            ("--exclude", self.selection.get("exclude")),
        ):
            for value in values or ():
                args += [option, value]
        if not self.fail_fast:
            args.append("--no-fail-fast")
        if self.concurrency:
            args += ["--concurrency", str(self.concurrency)]
        if self.verbose:
            args.append("-v")
        return args


class _ToolsSpace(_LintSpace):
    def _get_supported_platforms(self) -> set[PlatformType]:
        return {"macos"}

    def _platform_supported(self) -> bool:
        return self.ctx.platform in self._get_supported_platforms()

    def _announce_stepped_command(self) -> None:
        # a hook: tools have nothing to say before setup-dev and update; managed content extends it
        pass

    def _unsupported_platform(self) -> AbstractContextManager[None]:
        console.info(f"Detected platform: {self.ctx.platform}")
        self.ctx.summary.warning(
            f"Platform {self.ctx.platform!r} is not officially supported, "
            "so the platform phase runs as a dry run."
        )
        return self.ctx.override_dry_run(True)

    def _add_platform_context(self, steps: StepsT) -> StepsT:
        if self._platform_supported():
            return steps
        return steps.add_context(
            "unsupported-platform",
            self._unsupported_platform,
            phases=(PLATFORM_PHASE,),
            help="Run the platform phase as a dry run",
        )

    def _get_mise_tools(self) -> set[str]:
        return {
            "bun",
            "npm:oxfmt",
            "pipx:bakefile[extras=locked]",
            "pipx:toml-sort",
            "pipx:zerv-version",
            "uv",
        }

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {
            # global - any location
            "bake": None,
            "bakefile": None,
            "bun": None,
            "bunx": None,
            "uv": None,
            "zerv": None,
        }

    def _add_mise_tools(self) -> None:
        add_missing_mise_tools(self.ctx, self._get_mise_tools())

    def _install_mise_tools(self) -> None:
        self._add_mise_tools()
        install_mise_tools(self.ctx)

    def _upgrade_mise_tools(self) -> None:
        self._add_mise_tools()
        upgrade_mise_tools(self.ctx)

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        files = super()._get_release_age_files(days)
        if (config := mise_config()) is not None:
            files.append(
                TomlReleaseAge(
                    config,
                    f"{days}d",
                    relock=lambda: lock_mise_release_age(self.ctx, config),
                    locks=mise_locks,
                    table=("settings",),
                    name=MISE_RELEASE_AGE,
                )
            )
        bakefile = self.ctx.obj.bakefile_path
        # uv reads a pyproject.toml beside the script for the script too
        if (
            bakefile is not None
            and self.ctx.obj.is_standalone_bakefile
            and not (bakefile.parent / "pyproject.toml").exists()
        ):
            files.append(
                ScriptReleaseAge(
                    bakefile,
                    in_days(days),
                    relock=lambda: self.ctx.run("bakefile lock"),
                    locks=lambda: [bakefile.with_name(f"{bakefile.name}.lock")],
                    table=("tool", "uv"),
                    name="exclude-newer",
                    days=days,
                )
            )
        return files

    def _write_release_age(self) -> None:
        # mise last: its shims refuse uv, npm and bun once the config has [settings] and no trust
        for file in sorted(self._release_age_files(), key=lambda file: file.path == mise_config()):
            if not isinstance(file, WritableReleaseAgeFile):
                continue
            value = file.value()
            if value is None:
                self._add_release_age_line(file)
            elif value != file.wanted and self._sets_release_age():
                console.warning(
                    f"Kept {file.key} = {value!r} in {file.path.as_posix()}: release_age_days = "
                    f"{self.release_age_days} needs {file.wanted!r}",
                    markup=False,
                )

    def _add_release_age_line(self, file: WritableReleaseAgeFile) -> None:
        line = f"{file.key} = {file.wanted!r}"
        path = file.path.as_posix()
        if (reason := file.waits_for()) is not None:
            self.ctx.summary.warning(f"{line} is not in {path} yet: {reason}", markup=False)
            return
        if self.ctx.dry_run:
            console.info(f"Would add {line} to {path}", **console.VERBATIM)
            file.relock()
            return
        file.add_line_and_relock()
        console.success(f"Added {line} to {path}", markup=False)
        if file.path == mise_config() and needs_trust_only_for_bake_settings(file.path):
            console.text(
                f"Run `mise trust` to use mise by hand here: it asks for trust now that "
                f"{path} has [settings]",
                stderr=False,
            )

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

    def _get_ci_report_files(self) -> set[str]:
        return set()

    def _writes_ci_tests(self) -> bool:
        return False

    def _get_build_targets(self) -> list[BuildTarget]:
        return [BuildTarget("ubuntu-26.04")]

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return []

    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        return {}

    def _records_deploy_events(self) -> bool:
        return False

    def _get_flow_deploy_units(self) -> set[str]:
        return set()

    def _get_ci_context(self) -> CiContext:
        return NO_CI_CONTEXT

    def _brew_steps(self, step: Callable[..., StepT]) -> dict[str, StepT]:
        return {
            "brew-update": step(lambda: self.ctx.run("brew update")),
            # a cask upgrade may ask for the sudo password, so only this step keeps the terminal
            "brew-upgrade": step(
                lambda: self.ctx.run("brew upgrade --yes", interactive=True), interactive=True
            ),
            "brew-cleanup": step(lambda: self.ctx.run("brew cleanup")),
        }

    def _release_age_step(self, step: Callable[..., StepT]) -> dict[str, StepT]:
        if self.release_age_days is None:
            return {}
        return {
            "release-age": step(
                self._write_release_age,
                # `mise lock` writes mise's cache and state, which every project shares
                machine_lock=MISE_MACHINE_LOCK,
                help="Add the release_age_days delay to each tool's config file",
            )
        }

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        platform = partial(
            SetupDevStep, tier=PLATFORM_TIER, at=PLATFORM_PHASE, machine_lock=BREW_MACHINE_LOCK
        )
        project = partial(SetupDevStep, at="project", parallel=True)
        steps = SetupDevSteps(
            {
                "apply-migrations": SetupDevStep(
                    self._apply_pending_migrations,
                    at="pre",
                    # a Migration may install a mise tool
                    machine_lock=MISE_MACHINE_LOCK,
                    help=APPLY_MIGRATIONS_HELP,
                ),
                **self._brew_steps(platform),
                # brew install fails on a concurrent brew run, so it takes brew's lock too
                "mise": platform(lambda: setup_mise(self.ctx)),
                # first at tools and alone: it provides uv and rustup for the tools steps after it
                "mise-tools": SetupDevStep(
                    self._install_mise_tools,
                    tier=TOOLS_TIER,
                    at="tools",
                    machine_lock=MISE_MACHINE_LOCK,
                ),
                # first at project and alone: it may remove the venv the project steps fill
                "clean": SetupDevStep(
                    self._clean_for_setup_dev,
                    at="project",
                    help="Remove gitignored files but the default excludes",
                ),
                **self._release_age_step(partial(SetupDevStep, at="project")),
                **(
                    {"pep723-bakefile-sync": project(self._sync_bakefile_level)}
                    if self.ctx.obj.is_standalone_bakefile
                    else {}
                ),
                "install-dependencies": project(
                    self._run_install_commands, help="Install the project's dependencies"
                ),
            },
            phases=SETUP_DEV_PHASES,
            tiers=SETUP_DEV_TIERS,
            default_tier=SETUP_DEV_DEFAULT_TIER,
        )
        return self._add_platform_context(steps)

    def _clean_for_setup_dev(self) -> None:
        self._clean(exclude_patterns=None, default_excludes=True, keep_running_venv=True)

    def _sync_bakefile_level(self) -> None:
        self.ctx.run("bakefile sync --frozen")

    def _run_install_commands(self) -> None:
        for install_command in self._get_install_commands():
            self.ctx.run(install_command)

    def _get_update_steps(self) -> UpdateSteps:
        tools = partial(UpdateStep, tier=TOOLS_TIER, at="tools", parallel=True)
        project = partial(UpdateStep, at="project", parallel=True)
        # only a bakefile with PEP 723 metadata has a lock and an environment of its own
        bakefile_level = (
            {"pep723-bakefile-upgrade": project(self._upgrade_bakefile_level)}
            if self.ctx.obj.is_standalone_bakefile
            else {}
        )
        steps = UpdateSteps(
            {
                **self._brew_steps(
                    partial(
                        UpdateStep,
                        tier=PLATFORM_TIER,
                        at=PLATFORM_PHASE,
                        machine_lock=BREW_MACHINE_LOCK,
                    )
                ),
                # alone and first: it can replace uv itself, so the uv steps start after it
                "mise-upgrade": UpdateStep(
                    self._upgrade_mise_tools,
                    tier=TOOLS_TIER,
                    at="tools",
                    machine_lock=MISE_MACHINE_LOCK,
                ),
                "uv-python-upgrade": tools(lambda: self.ctx.run("uv python upgrade")),
                "uv-tool-upgrade": tools(
                    lambda: self.ctx.run("uv tool upgrade --all", env=_global_keyring_env())
                ),
                **bakefile_level,
                "apply-migrations": UpdateStep(
                    self._apply_pending_migrations,
                    at=UPDATE_POST_PHASE,
                    machine_lock=MISE_MACHINE_LOCK,
                    help=APPLY_MIGRATIONS_HELP,
                ),
                **self._release_age_step(partial(UpdateStep, at=UPDATE_POST_PHASE)),
            },
            phases=UPDATE_PHASES,
            tiers=UPDATE_TIERS,
            default_tier=UPDATE_DEFAULT_TIER,
        )
        return self._add_platform_context(steps)

    def _upgrade_bakefile_level(self) -> None:
        self.ctx.run("bakefile lock --upgrade")
        self.ctx.run("bakefile sync")

    def _run_update_part(
        self,
        command: str,
        planned: list[PlannedStep],
        flags: _UpdateFlags,
        *,
        then: Callable[[StepsResult], None] | None = None,
        name_width: RowWidth | None = None,
        contexts: Sequence[ContextSpan] = (),
    ) -> None:
        options = StepRunOptions(fail_fast=flags.fail_fast, concurrency=flags.concurrency)
        run_stepped_command(
            self.ctx,
            command,
            planned,
            options,
            then=then,
            name_width=name_width,
            verbose=flags.verbose,
            contexts=contexts,
        )

    @stepped_command(help="Setup development environment", fail_fast=True)
    def setup_dev(self, **_: Unpack[SteppedOptions]) -> SetupDevSteps:
        # the one print a stepped command's body makes: it changes nothing, so it shows on --plan
        self._announce_stepped_command()
        return self._get_setup_dev_steps()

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
            console.echo(to_json_text(tools, indent=2))
        else:
            console.text("\n".join(sorted(tools.keys())), stderr=False)

    @command(help="Check that the development setup is complete")
    def check_setup_dev(
        self,
        fast: Annotated[
            int,
            fast_option(help="Skip steps: -f skips tests, -ff skips tests and lint"),
        ] = 0,
    ) -> None:
        self._assert_tools()
        self._report_opt_in_steps()

        if fast < 2:
            with self.ctx.step("Linting"):
                self.lint(all_tiers=True)
        if fast < 1:
            if "test" in type(self).__exclude_command_methods__:
                console.row(
                    "Testing",
                    "`test` is excluded",
                    status="skipped",
                    state="skipped",
                )
            else:
                with self.ctx.step("Testing"):
                    self.test()

    def _report_opt_in_steps(self) -> None:
        for name, step in self._get_setup_dev_steps().items():
            if isinstance(step.run, OptIn):
                said = step.run.status()
                status = "passed" if said == "ready" else "skipped"
                console.row(name, said, status=status)

    @command(help="Upgrade all dependencies")
    @stepped_options(fail_fast=True)
    def update(self, **options: Unpack[SteppedOptions]) -> None:
        flags = _UpdateFlags.from_options(options)
        self._announce_stepped_command()
        stepped = self._plan_update(flags)
        if options.get("plan", False):
            stepped.show()
            return
        planned = stepped.planned
        own, post = _split_at_post(stepped)
        handed_over = [item.name for item in post if item.selected]
        # post-update counts these itself only when it starts
        post_not_run = [item.name for item in post if item.tier_left_out]

        def hand_over(result: StepsResult) -> None:
            if not handed_over:
                result.not_run += post_not_run
            elif result.interrupted or (flags.fail_fast and result.failed):
                # one tally for the whole update: these steps never started either
                result.skipped += handed_over
                result.not_run += post_not_run
            else:
                # keep going: the steps of post-update run after a failure, which still counts
                self._start_post_update(result, flags, width)

        # post-update plans the same steps, so the rows of both processes line up
        width = RowWidth(row_name_width(planned))
        self._run_update_part(
            "update", own, flags, then=hand_over, name_width=width, contexts=stepped.contexts
        )

    @command(name="post-update", hidden=True, help="Finish `bake update` with the upgraded code")
    @stepped_options(fail_fast=True, without=("plan",))
    def post_update(self, **options: Unpack[SteppedOptions]) -> None:
        flags = _UpdateFlags.from_options(options)
        stepped = self._plan_update(flags)
        planned = stepped.planned
        _, after = _split_at_post(stepped)
        # wider than its plan when a row of update was
        width = RowWidth(max(row_name_width(planned), int(os.environ.get(ENV__BAKE_ROW_WIDTH, 0))))
        self._run_update_part(
            "post-update", after, flags, name_width=width, contexts=stepped.contexts
        )

    def _plan_update(self, flags: _UpdateFlags) -> SteppedPlan:
        return plan_stepped_or_exit(
            "update",
            self._get_ordered_update_steps,
            **flags.selection,
        )

    def _get_ordered_update_steps(self) -> UpdateSteps:
        steps = self._get_update_steps()
        if "release-age" in steps:
            # mise's shims refuse actions-up once the config has [settings] and no trust, and
            # a failed re-lock leaves no managed file on the outgoing templates
            first = [
                name
                for name in ("managed-content-refresh", "actions-up")
                if name in steps and steps[name].at == steps["release-age"].at
            ]
            # added once every space had its say, so a child can still remove either step
            steps.extend("release-age", after=first)
        return steps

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
                # a fresh process imports what the upgrades installed; its steps read as update's
                exit_code = self.ctx.run(
                    command, interactive=True, env=env, check=False, echo=False
                ).returncode
            except KeyboardInterrupt:
                exit_code = interrupted_exit_code()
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
            result.merge(steps)
        if exit_code and not result.interrupted and not any(steps.failed for steps in reported):
            # it failed outside a step, so the tally alone would read as a pass
            self.ctx.summary.error(
                f"post-update failed (exit {exit_code}): {command}", markup=False
            )
