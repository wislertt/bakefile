import io
from collections.abc import Generator
from contextlib import contextmanager
from typing import Unpack

import pytest

from bake import Bakebook, Context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bakelib import (
    LintStep,
    SetupDevStep,
    Step,
    SteppedOptions,
    Steps,
    UpdateStep,
    stepped_command,
)
from bakelib.spaces.base.steps import StepFunction


class Deploy(Bakebook):
    def _echo(self, text: str) -> StepFunction:
        return lambda: self.ctx.run(f"echo {text}", dry_run=True)

    @contextmanager
    def _impersonation(self) -> Generator[None]:
        yield

    @stepped_command(help="Upgrade the release")
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_deploy_steps()

    @stepped_command(help="Deploy, joined")
    def ship(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.deploy())

    def _get_deploy_steps(self) -> Steps[Step]:
        steps = Steps(
            {
                "cluster-credentials": Step(self._echo("credentials"), at="configure"),
                "rollout-api": Step(
                    self._echo("api"),
                    at="verify",
                    parallel=True,
                    help="Wait for the api rollout to finish",
                ),
                "rollout-worker": Step(self._echo("worker"), at="verify", parallel=True),
                "warning": Step(
                    self._echo("warning"), at="report", help="Warn when the sync left jobs behind"
                ),
            },
            phases=("configure", "verify", "report"),
        )
        return steps.add_context(
            "impersonation",
            self._impersonation,
            phases=("configure",),
            help="Act as the deploy service account",
        )


@pytest.fixture
def stdout_terminal(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    buf = io.StringIO()
    tty = console.Console(
        file=buf, force_terminal=True, color_system="standard", width=88, legacy_windows=False
    )
    monkeypatch.setattr(console, "out", tty)
    return buf


def test_the_plan_wraps_help_inside_its_column_on_a_narrow_terminal(
    real_ctx: Context, stdout_terminal: io.StringIO
) -> None:
    with real_ctx:
        Deploy().ship(plan=True)

    assert strip_ansi(stdout_terminal.getvalue()).splitlines() == [
        "PHASE               STEP                 WAITS FOR  SELECTED  HELP",
        "deploy:configure    open impersonation                        Act as the deploy service",
        "                                                              account",
        "                    cluster-credentials  -          yes",
        "                    close impersonation",
        "deploy:verify     ┌ rollout-api          -          yes       Wait for the api rollout",
        "                  │                                           to finish",
        "                  └ rollout-worker       -          yes",
        "deploy:report       warning              -          yes       Warn when the sync left",
        "                                                              jobs behind",
    ]


def test_an_unselected_rows_wrapped_lines_are_dimmed(
    real_ctx: Context, stdout_terminal: io.StringIO
) -> None:
    with real_ctx:
        Deploy().ship(plan=True, exclude=["warning"])

    lines = stdout_terminal.getvalue().splitlines()
    assert strip_ansi(lines[-1]).strip() == "jobs behind"
    assert "\x1b[2mjobs behind" in lines[-1]
    assert strip_ansi(lines[2]).strip() == "account"
    assert "\x1b[2m" not in lines[2]


def test_off_a_terminal_each_row_stays_on_one_line(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        Deploy().deploy(plan=True)

    assert capsys.readouterr().out.splitlines() == [
        "PHASE        STEP                 WAITS FOR  SELECTED  HELP",
        "configure    open impersonation                        Act as the deploy service account",
        "             cluster-credentials  -          yes",
        "             close impersonation",
        "verify     ┌ rollout-api          -          yes       Wait for the api rollout to finish",
        "           └ rollout-worker       -          yes",
        "report       warning              -          yes       "
        "Warn when the sync left jobs behind",
    ]


def test_a_plan_with_no_help_has_no_help_column(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    class Bare(Deploy):
        def _get_deploy_steps(self) -> Steps[Step]:
            steps = super()._get_deploy_steps()
            steps.replace("rollout-api", help=None).replace("warning", help="")
            return steps.replace_context("impersonation", help=None)

    with real_ctx:
        Bare().deploy(plan=True)

    assert capsys.readouterr().out.splitlines()[0].split() == [
        "PHASE",
        "STEP",
        "WAITS",
        "FOR",
        "SELECTED",
    ]


def test_a_context_help_shows_with_no_step_help(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    class ContextOnly(Deploy):
        def _get_deploy_steps(self) -> Steps[Step]:
            steps = super()._get_deploy_steps()
            return steps.replace("rollout-api", help=None).replace("warning", help=None)

    with real_ctx:
        ContextOnly().deploy(plan=True)

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split()[-1] == "HELP"
    assert lines[1].endswith(
        "open impersonation                        Act as the deploy service account"
    )
    assert lines[3].endswith("close impersonation")


def test_the_help_column_is_never_narrower_than_20(
    real_ctx: Context, stdout_terminal: io.StringIO
) -> None:
    console.out.width = 30

    with real_ctx:
        Deploy().deploy(plan=True)

    lines = strip_ansi(stdout_terminal.getvalue()).splitlines()
    assert [line.strip() for line in lines[1:3]] == [
        "configure    open impersonation                        Act as the deploy",
        "service account",
    ]


@pytest.mark.parametrize("step_type", [Step, LintStep, SetupDevStep, UpdateStep])
def test_a_line_break_in_a_steps_help_raises_where_the_step_is_written(
    step_type: type[Step],
) -> None:
    with pytest.raises(ValueError, match="one line"):
        step_type(lambda: None, help="Warn when\nthe sync left jobs behind")


def test_a_line_break_in_a_contexts_help_raises_where_it_is_written() -> None:
    steps = Steps({"x": Step(lambda: None)})

    with pytest.raises(ValueError, match="one line"):
        steps.add_context("impersonation", contextmanager(_nothing), help="Act as\r\nthe account")
    steps.add_context("impersonation", contextmanager(_nothing))
    with pytest.raises(ValueError, match="one line"):
        steps.replace_context("impersonation", help="Act as\nthe account")


def _nothing() -> Generator[None]:
    yield


def test_an_empty_help_is_the_same_as_none() -> None:
    steps = Steps({"x": Step(lambda: None, help="")})
    steps.add_context("impersonation", contextmanager(_nothing), help="")

    assert steps["x"].help is None
    assert steps.contexts["impersonation"].help is None


def test_replace_keeps_overrides_and_clears_a_steps_help() -> None:
    steps = Steps({"warning": Step(lambda: None, help="Warn when the sync left jobs behind")})

    steps.replace("warning", run=lambda: None)
    assert steps["warning"].help == "Warn when the sync left jobs behind"
    steps.replace("warning", run=lambda: None, help="Fail when the sync left jobs behind")
    assert steps["warning"].help == "Fail when the sync left jobs behind"
    steps.replace("warning", help=None)
    assert steps["warning"].help is None
