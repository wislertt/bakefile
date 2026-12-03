import io

import pytest

from bake import Bakebook, Context, command
from bake.ui import console
from bake.ui.look import MARKS
from bakelib import Step, Steps, params, run_stepped
from bakelib.spaces.base import step_runner
from bakelib.spaces.base.steps import StepFunction
from tests.utils.stepped import commands_ran, failing, invoke, plain_text

BLUE, BOLD, DIM, BOLD_DIM, RESET = "\x1b[34m", "\x1b[1m", "\x1b[2m", "\x1b[1;2m", "\x1b[0m"


class ShipBakebook(Bakebook):
    def _echo(self, name: str) -> StepFunction:
        return lambda: self.ctx.run(f"echo {name}", dry_run=True)

    @command(name="ship", help="Build, test and publish")
    def ship(
        self,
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
            include=include,
            exclude=exclude,
            plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
        )

    def _get_ship_steps(self) -> Steps[Step]:
        return Steps(
            {
                "publish": Step(self._echo("publish"), at="release"),
                "test": Step(self._echo("test"), at="check", after="build"),
                "lint": Step(self._echo("lint"), at="check", parallel=True),
                "build": Step(self._echo("build"), at="build"),
                "typecheck": Step(self._echo("typecheck"), at="check", parallel=True),
            },
            checkpoints=["build", "check", "release"],
        )


class FlatBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        return Steps({"second": Step(self._echo("second")), "first": Step(self._echo("first"))})


class MisplacedBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        steps = super()._get_ship_steps()
        steps.add({"tag": Step(self._echo("tag"), at="relase")})
        return steps


class LockedBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        steps = super()._get_ship_steps()
        steps.add(
            {
                "docs": Step(self._echo("docs"), at="check", parallel=True),
                "format": Step(self._echo("format"), at="check", machine_lock="cargo"),
            }
        )
        return steps.extend("lint", after="format")


class FailingBakebook(ShipBakebook):
    def _get_ship_steps(self) -> Steps[Step]:
        return super()._get_ship_steps().replace("build", run=failing(3))


def test_own_command_runs_steps_by_checkpoint_and_adds_a_tally(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--concurrency", "1"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == [
        "build",
        "lint",
        "typecheck",
        "test",
        "publish",
    ]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("ship  5 passed")


def test_own_command_without_checkpoints_runs_in_declared_order(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), [], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["second", "first"]


def test_own_command_plan_groups_steps_by_checkpoint_and_runs_nothing(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--plan", "--exclude", "publish"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "CHECKPOINT    STEP       WAITS FOR  SELECTED",
        "build         build      -          yes",
        "check       ┌ lint       -          yes",
        "            └ typecheck  -          yes",
        "              test       build      yes",
        "release       publish    -          no",
    ]
    assert commands_ran(result.output) == []


def test_own_command_plan_shows_extended_waits_a_lock_and_a_three_step_bracket(
    real_ctx: Context,
) -> None:
    result = invoke(LockedBakebook(), ["--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "CHECKPOINT    STEP       WAITS FOR  LOCK   SELECTED",
        "build         build      -          -      yes",
        "check         format     -          cargo  yes",
        "              test       build      -      yes",
        "            ┌ lint       format     -      yes",
        "            │ typecheck  -          -      yes",
        "            └ docs       -          -      yes",
        "release       publish    -          -      yes",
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

    header, build, fmt, test, lint, *_ = colour_out.getvalue().splitlines()
    assert header == f"{DIM}CHECKPOINT    STEP       WAITS FOR  LOCK   SELECTED{RESET}"
    assert build.startswith(f"{BLUE}build{RESET}       {BLUE}  {RESET}{BOLD}build{RESET}")
    assert f"{DIM}-{RESET}" in build
    assert lint.startswith(f"            {BLUE}┌ {RESET}{BOLD}lint{RESET}")
    assert f"{BOLD_DIM}format{RESET}" in fmt
    assert fmt.endswith(f"{DIM}          cargo  no{RESET}")
    assert f"{DIM}format{RESET}" in lint
    assert f"{RESET}       build      " in test


def test_own_command_plan_without_unicode_draws_the_bracket_in_ascii(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(step_runner, "supports_unicode", lambda: False)

    result = invoke(LockedBakebook(), ["--plan"], real_ctx)

    assert [line[12:23] for line in result.output.splitlines()[4:7]] == [
        "/ lint     ",
        "| typecheck",
        "\\ docs     ",
    ]


def test_own_command_plan_without_checkpoints_has_no_checkpoint_column(real_ctx: Context) -> None:
    result = invoke(FlatBakebook(), ["--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "  STEP    WAITS FOR  SELECTED",
        "  second  -          yes",
        "  first   -          yes",
    ]


def test_own_command_include_runs_only_the_named_steps(real_ctx: Context) -> None:
    result = invoke(ShipBakebook(), ["--include", "test", "--include", "build"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["build", "test"]


def test_own_command_placement_error_fails_before_any_step_runs(real_ctx: Context) -> None:
    result = invoke(MisplacedBakebook(), [], real_ctx)

    assert result.exit_code == 2
    err = result.output
    assert commands_ran(err) == []
    assert "'tag' is at 'relase', which is no checkpoint. Did you mean 'release'?" in err


def test_own_command_failed_step_exits_1_and_fail_fast_stops_the_rest(real_ctx: Context) -> None:
    result = invoke(FailingBakebook(), ["--fail-fast"], real_ctx)

    assert result.exit_code == 1
    assert commands_ran(result.output) == []
    [tally] = real_ctx.summary.entries
    assert f"{MARKS.fail} build (exit 3)" in plain_text(tally)
