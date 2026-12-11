import textwrap
from pathlib import Path
from typing import Annotated, Unpack

import pytest
import typer

from bake import Bakebook, Context, Step, SteppedOptions, Steps, command, stepped_command
from bake.utils.constants import CMD_BAKE, DEFAULT_FILE_NAME
from bake.utils.settings import bake_settings
from tests.conftest import RunCli
from tests.utils.stepped import commands_ran, echo, invoke, plain_text

TIERS = ("fast", "slow")
TargetOption = Annotated[str, typer.Option("--target", help="Where to ship")]


class ShipBakebook(Bakebook):
    @stepped_command(help="Build, check and ship")
    def ship(self, target: TargetOption = "prod", **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_ship_steps(target)

    def _get_ship_steps(self, target: str) -> Steps[Step]:
        return Steps(
            {
                "build": Step(echo(self, "build"), at="build", tier="fast"),
                "lint": Step(echo(self, "lint"), at="check", tier="fast"),
                "e2e": Step(echo(self, "e2e"), at="check", tier="slow"),
                "upload": Step(echo(self, f"upload-{target}"), at="ship", tier="fast"),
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
            super().ship(target).add({"notify": Step(echo(self, "notify"), at="ship", tier="fast")})
        )


class LintFirstBakebook(ShipBakebook):
    @stepped_command(help="Check only")
    def check(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps({"check": Step(echo(self, "check"))})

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
    assert flags[:12] == [
        "--target",
        "--fast",
        "--slow",
        "--tier",
        "--all-tiers",
        "--no-tiers",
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


class PlainShipBakebook(ShipBakebook):
    @command(help="Ship by hand")
    def ship(self) -> None:  # ty: ignore[incompatible-method-override]
        self.ctx.run("echo plain", dry_run=True)


class PlainShipChildBakebook(PlainShipBakebook):
    def ship(self) -> None:
        self.ctx.run("echo child", dry_run=True)


def test_an_undecorated_override_below_a_plain_command_stays_plain(real_ctx: Context) -> None:
    help_text = invoke(PlainShipChildBakebook(), ["--help"], real_ctx).output
    result = invoke(PlainShipChildBakebook(), [], real_ctx)

    assert "--plan" not in help_text
    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["child"]
    assert real_ctx.summary.entries == ()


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


def test_no_tiers_with_include_runs_exactly_the_named_steps(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--no-tiers", "--include", "e2e"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["e2e"]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  1 passed, 3 not run in ")


def test_no_tiers_without_include_fails_and_says_where_the_dry_run_flag_goes(
    real_ctx: Context,
) -> None:
    result = invoke(ShipBakebook(), ["-n"], real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert " ".join(result.output.split()) == (
        "✗ --no-tiers selects no step. Add --include NAME, "
        "or for a dry run put -n before the command: bake -n ship."
    )


@pytest.mark.parametrize("flag", [["-s"], ["-f"], ["--tier", "slow"], ["-a"]], ids=str)
def test_no_tiers_cannot_be_used_with_a_tier_flag(real_ctx: Context, flag: list[str]) -> None:
    result = invoke(ShipBakebook(), ["-n", "--include", "e2e", *flag], real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert " ".join(result.output.split()) == (
        "✗ --no-tiers starts from no steps, so -s, -f, --tier and -a cannot be used with it."
    )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--include", "e2e"], ["build", "lint", "e2e", "upload-prod"]),
        (["--tier", "slow", "--include", "build"], ["build", "e2e"]),
        (["-a", "--include", "e2e"], ["build", "lint", "e2e", "upload-prod"]),
        (["--include", "e2e", "--exclude", "e2e"], ["build", "lint", "upload-prod"]),
        (["-n", "--include", "*", "--exclude", "lint"], ["build", "e2e", "upload-prod"]),
    ],
    ids=["adds", "tier", "all-tiers", "exclude-wins", "no-tiers-exclude-wins"],
)
def test_include_adds_to_the_tier_selection_and_exclude_wins(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(ShipBakebook(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


def test_no_tiers_on_a_command_without_tiers_starts_from_no_steps(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), ["-n", "--include", "first"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["first"]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("tidy  1 passed, 1 not run in ")


def test_an_excluded_step_is_not_counted_as_not_run(real_ctx: Context) -> None:
    invoke(ShipBakebook(), ["--include", "e2e", "--exclude", "lint"], real_ctx)

    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  3 passed in ")


def test_plan_under_no_tiers_shows_every_tier_unselected(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--plan", "-n", "--include", "e2e"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "TIERS  ○ fast  ○ slow",
        "",
        "PHASE    STEP    TIER  WAITS FOR  SELECTED",
        "build    build   fast  -          no",
        "check    lint    fast  -          no",
        "         e2e     slow  -          yes",
        "ship     upload  fast  -          no",
    ]


def test_plan_with_include_shows_the_selected_tiers(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--plan", "--include", "e2e"], real_ctx)

    assert result.output.splitlines()[0] == "TIERS  ● fast  ○ slow"


DEPLOY_BAKEFILE = """
    from bake import Bakebook, Step, Steps, stepped_command


    class DeployBakebook(Bakebook):
        @stepped_command()
        def deploy(self) -> Steps[Step]:
            return Steps(
                {
                    name: Step(lambda name=name: self.ctx.run(f"echo {name}"), tier=tier)
                    for name, tier in (("build", "fast"), ("upload", "slow"))
                },
                tiers=("fast", "slow"),
                default_tier="fast",
            )


    bakebook = DeployBakebook()
"""


@pytest.mark.parametrize(
    ("args", "exit_code", "ran"),
    [
        (["-n", "deploy"], 0, ["build"]),
        (["-n", "deploy", "-n", "--include", "upload"], 0, ["upload"]),
        (["deploy", "-n"], 2, []),
    ],
    ids=["before-is-dry-run", "both", "after-is-no-tiers"],
)
def test_n_before_the_command_is_the_dry_run_and_after_it_is_no_tiers(
    tmp_path: Path,
    run_cli: RunCli,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    exit_code: int,
    ran: list[str],
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)
    (tmp_path / DEFAULT_FILE_NAME).write_text(textwrap.dedent(DEPLOY_BAKEFILE))

    captured = run_cli(command=CMD_BAKE, dir_path=tmp_path, args=args)

    assert captured.exit_code == exit_code, captured.err
    assert commands_ran(captured.err) == ran
    if exit_code:
        assert "--no-tiers selects no step" in captured.err
    else:
        assert "deploy  " not in captured.err
