import io
from collections.abc import Callable
from typing import Annotated

import pytest
import typer

from bake import Bakebook, Context, Step, Steps, command, params
from bake.steps import runner as step_runner
from bake.steps.runner import run_stepped
from bake.ui import console
from bake.ui.look import MARKS
from tests.utils.stepped import commands_ran, echo, failing, invoke, plain_text

BLUE, BOLD, DIM, BOLD_DIM, RESET = "\x1b[34m", "\x1b[1m", "\x1b[2m", "\x1b[1;2m", "\x1b[0m"
TIERS = ("fast", "medium", "slow")


class ShipBakebook(Bakebook):
    @command(name="ship", help="Build, test and publish")
    def ship(
        self,
        fast: params.FastOption = 0,
        slow: params.SlowOption = 0,
        tier: Annotated[list[str] | None, params.tier_option(TIERS)] = None,
        all_tiers: params.AllTiersOption = False,
        no_tiers: params.NoTiersOption = False,
        include: params.IncludeOption = None,
        exclude: params.ExcludeOption = None,
        plan: params.PlanOption = False,
        fail_fast: params.FailFastOption = False,
        concurrency: params.ConcurrencyOption = 0,
    ) -> None:
        run_stepped(
            self.ctx,
            "ship",
            self._get_ship_steps,
            fast=fast,
            slow=slow,
            tier=tier,
            all_tiers=all_tiers,
            no_tiers=no_tiers,
            include=include,
            exclude=exclude,
            plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
        )

    def _get_ship_steps(self) -> Steps[Step]:
        return Steps(
            {
                "publish": Step(echo(self, "publish"), at="release"),
                "test": Step(echo(self, "test"), at="check", after="build"),
                "lint": Step(echo(self, "lint"), at="check", parallel=True),
                "build": Step(echo(self, "build"), at="build"),
                "typecheck": Step(echo(self, "typecheck"), at="check", parallel=True),
            },
            phases=["build", "check", "release"],
        )


class FlatBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        return Steps({"second": Step(echo(self, "second")), "first": Step(echo(self, "first"))})


class MisplacedBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        steps = super()._get_ship_steps()
        steps.add({"tag": Step(echo(self, "tag"), at="relase")})
        return steps


class LockedBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        steps = super()._get_ship_steps()
        steps.add(
            {
                "docs": Step(echo(self, "docs"), at="check", parallel=True),
                "format": Step(echo(self, "format"), at="check", machine_lock="cargo"),
            }
        )
        return steps.extend("lint", after="format")


class FailingBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        return super()._get_ship_steps().replace("build", run=failing(3))


class TieredBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        return Steps(
            {
                "build": Step(echo(self, "build"), at="build", tier="fast"),
                "lint": Step(echo(self, "lint"), at="check", tier="fast"),
                "test": Step(echo(self, "test"), at="check", tier="medium"),
                "e2e": Step(echo(self, "e2e"), at="check", tier="slow", after="test"),
            },
            phases=["build", "check"],
            tiers=TIERS,
            default_tier="medium",
        )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], ["build", "lint", "test"]),
        (["-s"], ["build", "lint", "test", "e2e"]),
        (["-sss"], ["build", "lint", "test", "e2e"]),
        (["-f"], ["build", "lint"]),
        (["-fff"], ["build", "lint"]),
        (["-s", "-f"], ["build", "lint", "test"]),
        (["--tier", "slow", "--tier", "fast"], ["build", "lint", "e2e"]),
        (["--tier", "fast", "--tier", "fast"], ["build", "lint"]),
        (["-a"], ["build", "lint", "test", "e2e"]),
        (["--all-tiers"], ["build", "lint", "test", "e2e"]),
    ],
    ids=[
        *("default", "slow", "slow-past-top", "fast", "fast-past-bottom", "cancel", "tiers"),
        *("dup", "all", "all-long"),
    ],
)
def test_tier_selection_moves_from_the_default_or_picks_tiers_exactly(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(TieredBakebook(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


@pytest.mark.parametrize(
    ("bakebook", "args", "message"),
    [
        (
            TieredBakebook(),
            ["--tier", "fast", "-s"],
            "--tier picks tiers outright, so -s and -f cannot be used with it.",
        ),
        (
            TieredBakebook(),
            ["--tier", "slwo"],
            "No tier named 'slwo'. Did you mean 'slow'? Tiers: fast, medium, slow.",
        ),
        (ShipBakebook(), ["--tier", "fast"], "This command has no tiers, so --tier cannot apply."),
        *(
            (
                TieredBakebook(),
                ["-a", *flags],
                "--all-tiers picks every tier, so -s, -f and --tier cannot be used with it.",
            )
            for flags in (["-s"], ["-f"], ["--tier", "fast"])
        ),
    ],
    ids=["with-slow", "unknown", "without-tiers", "all-with-s", "all-with-f", "all-with-tier"],
)
def test_a_wrong_tier_option_fails_before_any_step_runs(
    real_ctx: Context, bakebook: ShipBakebook, args: list[str], message: str
) -> None:
    result = invoke(bakebook, args, real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert message in " ".join(result.output.split())


def test_slow_and_fast_do_nothing_on_a_command_without_tiers(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), ["-f"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["second", "first"]


def test_a_step_named_by_include_runs_whatever_its_tier(real_ctx: Context) -> None:
    result = invoke(TieredBakebook(), ["-f", "--include", "e2e"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "lint", "e2e"]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  3 passed, 1 not run  ")


def test_own_command_takes_no_tiers(real_ctx: Context) -> None:
    result = invoke(TieredBakebook(), ["-n", "--include", "e2e"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["e2e"]


class FastDefaultBakebook(TieredBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        steps = super()._get_ship_steps()
        return Steps(dict(steps), phases=steps.phases, tiers=TIERS, default_tier="fast")


def test_all_tiers_reaches_every_tier_however_far_above_the_default(real_ctx: Context) -> None:
    slow = invoke(FastDefaultBakebook(), ["-s"], real_ctx)
    every = invoke(FastDefaultBakebook(), ["-a"], real_ctx)

    assert commands_ran(slow.output) == ["build", "lint", "test"]
    assert commands_ran(every.output) == ["build", "lint", "test", "e2e"]


def test_all_tiers_does_nothing_on_a_command_without_tiers(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), ["-a"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["second", "first"]


def test_exclude_drops_a_waited_for_step_and_its_waiter_still_runs(real_ctx: Context) -> None:
    result = invoke(TieredBakebook(), ["-s", "--exclude", "test"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "lint", "e2e"]


def test_the_tally_counts_steps_left_out_by_tier_as_not_run(real_ctx: Context) -> None:
    invoke(TieredBakebook(), ["-f"], real_ctx)

    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  2 passed, 2 not run  ")


def test_the_tally_has_no_not_run_when_every_tier_ran(real_ctx: Context) -> None:
    invoke(TieredBakebook(), ["-s"], real_ctx)

    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  4 passed  ")


def test_plan_starts_with_the_tier_line_and_shows_each_step_tier(real_ctx: Context) -> None:
    result = invoke(TieredBakebook(), ["--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "TIERS  ● fast  ● medium  ○ slow",
        "",
        "PHASE    STEP   TIER    WAITS FOR  SELECTED",
        "build    build  fast    -          yes",
        "check    lint   fast    -          yes",
        "         test   medium  -          yes",
        "         e2e    slow    test       no",
    ]
    assert commands_ran(result.output) == []


def test_plan_tier_line_without_unicode_marks_tiers_in_ascii(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(step_runner, "supports_unicode", lambda: False)

    result = invoke(TieredBakebook(), ["--plan", "-f"], real_ctx)

    assert result.output.splitlines()[0] == "TIERS  * fast  - medium  - slow"


def test_plan_tier_line_bolds_the_selected_tiers_and_dims_the_rest(
    real_ctx: Context, colour_out: io.StringIO
) -> None:
    invoke(TieredBakebook(), ["--plan"], real_ctx)

    assert colour_out.getvalue().splitlines()[0] == (
        f"{DIM}TIERS{RESET}  {BOLD}● fast{RESET}  {BOLD}● medium{RESET}  {DIM}○ slow{RESET}"
    )


def test_help_lists_the_tier_names(real_ctx: Context) -> None:
    result = invoke(TieredBakebook(), ["--help"], real_ctx)

    # the help box wraps the text and draws its edges between the words
    assert "(repeatable): fast, medium, slow" in " ".join(result.output.replace("│", "").split())


def test_own_command_runs_steps_by_phase_and_adds_a_tally(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--concurrency", "1"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == [
        "build",
        "test",
        "lint",
        "typecheck",
        "publish",
    ]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  5 passed")


def test_own_command_without_phases_runs_in_declared_order(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), [], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["second", "first"]


def test_own_command_plan_groups_steps_by_phase_and_runs_nothing(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--plan", "--exclude", "publish"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "PHASE      STEP       WAITS FOR  SELECTED",
        "build      build      -          yes",
        "check      test       build      yes",
        "         ┌ lint       -          yes",
        "         └ typecheck  -          yes",
        "release    publish    -          no",
    ]
    assert commands_ran(result.output) == []


def test_own_command_plan_shows_extended_waits_a_lock_and_a_three_step_bracket(
    real_ctx: Context,
) -> None:
    result = invoke(LockedBakebook(), ["--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "PHASE      STEP       WAITS FOR  LOCK   SELECTED",
        "build      build      -          -      yes",
        "check      test       build      -      yes",
        "           format     -          cargo  yes",
        "         ┌ lint       format     -      yes",
        "         │ typecheck  -          -      yes",
        "         └ docs       -          -      yes",
        "release    publish    -          -      yes",
    ]


@pytest.fixture
def colour_out(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    buf = io.StringIO()
    tty = console.Console(
        file=buf, force_terminal=True, color_system="standard", no_color=False, width=120
    )
    monkeypatch.setattr(console, "out", tty)
    return buf


def test_own_command_plan_styles_the_columns_and_dims_what_will_not_run(
    real_ctx: Context, colour_out: io.StringIO
) -> None:
    invoke(LockedBakebook(), ["--plan", "--exclude", "format"], real_ctx)

    header, build, test, fmt, lint, *_ = colour_out.getvalue().splitlines()
    assert header == f"{DIM}PHASE      STEP       WAITS FOR  LOCK   SELECTED{RESET}"
    assert build.startswith(f"{BLUE}build{RESET}    {BLUE}  {RESET}{BOLD}build{RESET}")
    assert f"{DIM}-{RESET}" in build
    assert lint.startswith(f"         {BLUE}┌ {RESET}{BOLD}lint{RESET}")
    assert f"{BOLD_DIM}format{RESET}" in fmt
    assert fmt.endswith(f"{DIM}          cargo  no{RESET}")
    assert f"{DIM}format{RESET}" in lint
    assert f"{RESET}       build      " in test


def test_own_command_plan_without_unicode_draws_the_bracket_in_ascii(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(step_runner, "supports_unicode", lambda: False)

    result = invoke(LockedBakebook(), ["--plan"], real_ctx)

    assert [line[9:20] for line in result.output.splitlines()[4:7]] == [
        "/ lint     ",
        "| typecheck",
        "\\ docs     ",
    ]


def test_own_command_plan_without_phases_has_no_phase_column(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), ["--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "  STEP    WAITS FOR  SELECTED",
        "  second  -          yes",
        "  first   -          yes",
    ]


def test_own_command_no_tiers_and_include_run_only_the_named_steps(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["-n", "--include", "test", "--include", "build"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "test"]


def test_own_command_placement_error_fails_before_any_step_runs(real_ctx: Context) -> None:
    result = invoke(MisplacedBakebook(), [], real_ctx)

    assert result.exit_code == 2
    err = result.output
    assert commands_ran(err) == []
    assert "'tag' is in 'relase', which is no phase. Did you mean 'release'?" in err


def test_own_command_failed_step_exits_1_and_fail_fast_stops_the_rest(real_ctx: Context) -> None:
    result = invoke(FailingBakebook(), ["--fail-fast"], real_ctx)

    assert result.exit_code == 1
    assert commands_ran(result.output) == []
    [tally] = real_ctx.summary.entries
    assert f"{MARKS.fail} build (exit 3)" in plain_text(tally)


def _fails_saying(*lines: str) -> Callable[[], None]:
    def run() -> None:
        for line in lines:
            console.echo(line, stderr=True, markup=False)
        raise typer.Exit(2)

    return run


class ExplainedFailureBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        return (
            super()
            ._get_ship_steps()
            .replace("lint", run=_fails_saying("checking", "error: no [x] config"))
            .replace("typecheck", run=_fails_saying("type: bad line"))
        )


def test_the_tally_prints_the_end_of_each_failed_steps_output(real_ctx: Context) -> None:
    invoke(ExplainedFailureBakebook(), ["--concurrency", "2"], real_ctx)

    [tally] = real_ctx.summary.entries
    assert plain_text(tally).splitlines()[1:] == [
        f"  {MARKS.fail} lint (exit 2)",
        f"    {MARKS.gutter} error: no [x] config",
        f"  {MARKS.fail} typecheck (exit 2)",
        f"    {MARKS.gutter} type: bad line",
    ]
