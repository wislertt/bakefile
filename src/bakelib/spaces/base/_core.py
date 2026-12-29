import shlex
from typing import NoReturn, Unpack

import typer

from bake import Bakebook, SteppedOptions, command, console, stepped_command
from bake._params import PlanOption
from bake.steps.steps import StepFunction
from bake.utils.constants import (
    DEFAULT_BAKE_LOG_PRETTY,
    DEFAULT_BAKEBOOK_NAME,
    DEFAULT_FILE_NAME,
)
from bakelib._params import DurationsOption
from bakelib.bakebooks.misc import CleanUtils

from .steps import TEST_DEFAULT_TIER, TEST_PHASES, TEST_TIERS, TestSteps


def command_not_available(command_name: str) -> None:
    console.error(f"Command '{command_name}' is not available")
    raise typer.Exit(1)


class _CoreSpace(CleanUtils, Bakebook):
    def _command_not_available(self, command_name: str) -> None:
        command_not_available(command_name)

    def _method_not_available(self, method_name: str) -> NoReturn:
        raise NotImplementedError(f"{self.__class__.__name__} must implement {method_name}()")

    @stepped_command(
        help="Run tests (unit by default; -s adds integration, -a runs all)", fail_fast=True
    )
    def test(self, durations: DurationsOption = None, **_: Unpack[SteppedOptions]) -> TestSteps:
        return self._get_test_steps(durations=durations)

    def _get_test_steps(self, **_: object) -> TestSteps:
        return TestSteps(phases=TEST_PHASES, tiers=TEST_TIERS, default_tier=TEST_DEFAULT_TIER)

    # step name to its quick version, which only QuickTestSpace reads
    def _get_quick_tests(self, **_: object) -> dict[str, StepFunction]:
        return {}

    def _warn_when_slow(self, name: str, run: StepFunction, limit: float) -> StepFunction:
        _ = name, limit
        return run

    @command(
        help=(
            "Run integration tests (= bake test --tier integration; use bake test for other flags)"
        ),
    )
    def test_integration(self, plan: PlanOption = False, durations: DurationsOption = None) -> None:
        self.test(tier=["integration"], plan=plan, durations=durations)

    @command(
        help="Run end-to-end tests (= bake test --tier e2e; use bake test for other flags)",
    )
    def test_e2e(self, plan: PlanOption = False, durations: DurationsOption = None) -> None:
        self.test(tier=["e2e"], plan=plan, durations=durations)

    @command(
        help="Run every test tier (= bake test -a; use bake test for other flags)",
    )
    def test_all(self, plan: PlanOption = False, durations: DurationsOption = None) -> None:
        self.test(all_tiers=True, plan=plan, durations=durations)

    def _bake_command(self, args: str) -> str:
        obj = self.ctx.obj
        options = ""
        if obj.chdir is not None:
            options += f" --chdir {shlex.quote(str(obj.start_dir))}"
        if obj.use_global:
            options += " --global"
        if obj.file_name != DEFAULT_FILE_NAME:
            options += f" --file-name {shlex.quote(obj.file_name)}"
        if obj.bakebook_name != DEFAULT_BAKEBOOK_NAME:
            options += f" --book-name {shlex.quote(obj.bakebook_name)}"
        # not --dry-run: a dry run only prints this command, and a real one has nothing to pass
        if obj.bake_log_verbosity:
            options += " -" + "v" * obj.bake_log_verbosity
        if obj.bake_log is not None:
            options += f" --bake-log {shlex.quote(obj.bake_log)}"
        if obj.bake_log_pretty != DEFAULT_BAKE_LOG_PRETTY:
            options += " --log-pretty" if obj.bake_log_pretty else " --no-log-pretty"
        return f"bake{options} {args}"
