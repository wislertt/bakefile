from typing import Annotated, Unpack

import typer

from bake import Bakebook, Context
from bakelib import Step, SteppedOptions, Steps, stepped_command
from bakelib.spaces.base.steps import StepFunction
from tests.utils.stepped import commands_ran, invoke, plain_text

TIERS = ("fast", "slow")
TargetOption = Annotated[str, typer.Option("--target", help="Where to ship")]


class ShipBakebook(Bakebook):
    def _echo(self, name: str) -> StepFunction:
        return lambda: self.ctx.run(f"echo {name}", dry_run=True)

    @stepped_command(help="Build, check and ship")
    def ship(self, target: TargetOption = "prod", **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_ship_steps(target)

    def _get_ship_steps(self, target: str) -> Steps[Step]:
        return Steps(
            {
                "build": Step(self._echo("build"), at="build", tier="fast"),
                "lint": Step(self._echo("lint"), at="check", tier="fast"),
                "e2e": Step(self._echo("e2e"), at="check", tier="slow"),
                "upload": Step(self._echo(f"upload-{target}"), at="ship", tier="fast"),
            },
            phases=("build", "check", "ship"),
            tiers=TIERS,
            default_tier="fast",
        )


def test_a_decorated_command_runs_its_builder_steps_and_adds_a_tally(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--target", "staging"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "lint", "upload-staging"]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  3 passed, 1 not run in ")


class ChildBakebook(ShipBakebook):
    def ship(self, target: TargetOption = "prod", **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return (
            super().ship(target).add({"notify": Step(self._echo("notify"), at="ship", tier="fast")})
        )


class LintFirstBakebook(ShipBakebook):
    @stepped_command(help="Check only")
    def check(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps({"check": Step(self._echo("check"))})

    def _get_ship_steps(self, target: str) -> Steps[Step]:
        self.check()
        return super()._get_ship_steps(target)


class OptionInBuildBakebook(LintFirstBakebook):
    def _get_ship_steps(self, target: str) -> Steps[Step]:
        self.check(exclude=["check"])
        return super()._get_ship_steps(target)


class NoReturnBakebook(Bakebook):
    @stepped_command()
    def release(self) -> Steps[Step]:
        self.ctx.run("echo built", dry_run=True)
        return None  # ty: ignore[invalid-explicit-return]


class FlatBakebook(Bakebook):
    @stepped_command()
    def tidy(self) -> Steps[Step]:
        return Steps(
            {
                "second": Step(lambda: self.ctx.run("echo second", dry_run=True)),
                "first": Step(lambda: self.ctx.run("echo first", dry_run=True)),
            }
        )


def test_plan_of_a_decorated_command_shows_its_steps_and_runs_nothing(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--plan", "-s"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "TIERS  ● fast  ● slow",
        "",
        "PHASE    STEP    TIER  WAITS FOR  SELECTED",
        "build    build   fast  -          yes",
        "check    lint    fast  -          yes",
        "         e2e     slow  -          yes",
        "ship     upload  fast  -          yes",
    ]
    assert commands_ran(result.output) == []


def test_shared_flags_reach_the_run(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["-a", "--exclude", "lint"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "e2e", "upload-prod"]


def test_help_lists_the_method_parameters_then_the_shared_options(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--help"], real_ctx)

    # a flag's own row starts the box line; wrapped help text is indented past it
    flags = [line.split()[1] for line in result.output.splitlines() if line.startswith("│ --")]
    assert flags[:11] == [
        "--target",
        "--fast",
        "--slow",
        "--tier",
        "--all-tiers",
        "--include",
        "--exclude",
        "--plan",
        "--fail-fast",
        "--concurrency",
        "--verbose",
    ]
    words = " ".join(result.output.replace("│", " ").split())
    assert "--plan <bool> Print every step in run order and run nothing" in words


def test_a_python_call_runs_the_command_and_returns_its_steps(real_ctx: Context) -> None:
    with real_ctx:
        steps = ShipBakebook().ship("dev", all_tiers=True)

    assert list(steps) == ["build", "lint", "e2e", "upload"]
    assert steps.command == "ship"
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  4 passed in ")


def test_an_undecorated_override_builds_on_super_and_keeps_the_parent_settings(
    real_ctx: Context,
) -> None:
    help_text = invoke(ChildBakebook(), ["--help"], real_ctx).output
    result = invoke(ChildBakebook(), ["--target", "qa"], real_ctx)

    assert "Build, check and ship" in help_text
    assert "--plan" in help_text
    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "lint", "upload-qa", "notify"]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  4 passed, 1 not run in ")


def test_a_stepped_command_called_while_another_builds_only_builds(real_ctx: Context) -> None:
    result = invoke(LintFirstBakebook(), ["ship"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "lint", "upload-prod"]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  ")


def test_a_shared_option_in_a_call_while_building_fails_before_any_step_runs(
    real_ctx: Context,
) -> None:
    result = invoke(OptionInBuildBakebook(), ["ship"], real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert (
        "Stepped command 'check' was called while another builds its steps, "
        "so it only builds its own and cannot take exclude."
    ) in " ".join(result.output.split())


def test_a_method_that_returns_no_steps_fails_with_one_line_and_exit_2(real_ctx: Context) -> None:
    result = invoke(NoReturnBakebook(), ["--plan"], real_ctx)

    assert result.exit_code == 2
    assert " ".join(result.output.split()).endswith(
        "Stepped command 'release' returned NoneType: NoReturnBakebook.release must return Steps."
    )


def test_a_command_with_no_phases_or_tiers_runs_in_declared_order(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), [], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["second", "first"]
