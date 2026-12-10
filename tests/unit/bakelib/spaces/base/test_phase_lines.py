import io
from collections.abc import Generator
from contextlib import contextmanager
from typing import Unpack

import pytest
import typer

from bake import Bakebook, Context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bakelib import Step, SteppedOptions, Steps, stepped_command
from bakelib.spaces.base.steps import StepFunction
from tests.utils.stepped import SteppedSpace, failing, rows_and_phase_lines


class Service(Bakebook):
    def _echo(self, text: str) -> StepFunction:
        return lambda: self.ctx.run(f"echo {text}")

    @contextmanager
    def _impersonation(self) -> Generator[None]:
        yield

    @stepped_command(help="Upgrade the release")
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        steps = Steps(
            {
                "read-version": Step(self._echo("read-version"), at="prepare"),
                "credentials": Step(self._echo("credentials"), at="release"),
                "upgrade": Step(self._echo("upgrade"), at="release"),
                "assert-digest": Step(self._echo("assert-digest"), at="verify"),
            },
            phases=("prepare", "release", "verify"),
        )
        return steps.add_context("impersonation", self._impersonation, phases=("release",))


def test_a_run_names_each_phase_once_before_its_first_step_and_its_open_row(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx:
        Service().deploy()

    assert rows_and_phase_lines(terminal.getvalue()) == [
        "[prepare]",
        "✓ read-version",
        "[release]",
        "✓ open impersonation",
        "✓ credentials",
        "✓ upgrade",
        "✓ close impersonation",
        "[verify]",
        "✓ assert-digest",
    ]


class Library(Service):
    @stepped_command(help="Build the wheels")
    def build(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps(
            {
                "clean": Step(self._echo("clean"), at="prepare"),
                "wheel": Step(self._echo("wheel"), at="compile", parallel=True),
                "sdist": Step(self._echo("sdist"), at="compile", parallel=True),
            },
            phases=("prepare", "compile"),
        )

    @stepped_command(help="Build, then deploy")
    def bd(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.build(), self.deploy())


def test_a_joined_run_names_the_prefixed_phases_and_a_parallel_batch_once(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx:
        Library().bd(concurrency=2)

    lines = rows_and_phase_lines(terminal.getvalue())
    assert lines[:3] == ["[build:prepare]", "✓ clean", "[build:compile]"]
    assert sorted(lines[3:5]) == ["✓ sdist", "✓ wheel"]
    assert lines[5:] == [
        "[deploy:prepare]",
        "✓ read-version",
        "[deploy:release]",
        "✓ open impersonation",
        "✓ credentials",
        "✓ upgrade",
        "✓ close impersonation",
        "[deploy:verify]",
        "✓ assert-digest",
    ]


def test_lint_names_its_phases_like_any_stepped_command(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx:
        SteppedSpace().lint(all_tiers=True)

    assert rows_and_phase_lines(terminal.getvalue()) == [
        "[format]",
        "✓ format-a",
        "[check]",
        "✓ check-a",
        "✓ slow-check",
        "✓ check-b",
    ]


def test_a_dry_run_names_its_phases_as_a_run_does(mock_ctx: Context, terminal: io.StringIO) -> None:
    with mock_ctx:
        Service().deploy()

    assert [line for line in rows_and_phase_lines(terminal.getvalue()) if "[" in line] == [
        "[prepare]",
        "[release]",
        "[verify]",
    ]


class Halting(Bakebook):
    @contextmanager
    def _broken(self) -> Generator[None]:
        raise RuntimeError("no impersonation today")
        yield

    @stepped_command(help="Fail early")
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        steps = Steps(
            {
                "read-version": Step(failing(3), at="prepare"),
                "upgrade": Step(lambda: None, at="release"),
                "assert-digest": Step(lambda: None, at="verify"),
                "report": Step(lambda: None, at="report"),
            },
            phases=("prepare", "release", "verify", "report"),
        )
        return steps.add_context("impersonation", self._broken, phases=("release", "verify"))


def test_a_fail_fast_stop_names_no_phase_after_the_failure(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        Halting().deploy(fail_fast=True)

    assert _squeezed(terminal) == ["[prepare]", "✗ read-version exit 3"]


def test_a_context_that_fails_to_open_names_only_the_phase_of_its_open_row(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        Halting().deploy(fail_fast=False)

    assert _squeezed(terminal) == [
        "[prepare]",
        "✗ read-version exit 3",
        "[release]",
        "✗ open impersonation exit 1",
        "[report]",
        "✓ report",
    ]


def _squeezed(terminal: io.StringIO) -> list[str]:
    return [" ".join(line.split()) for line in rows_and_phase_lines(terminal.getvalue())]


class LongPhase(Bakebook):
    @stepped_command(help="One long phase")
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps({"upgrade": Step(lambda: None, at=LONG)}, phases=(LONG,))


LONG = "release-" + "x" * 120


def test_a_phase_line_wider_than_the_terminal_prints_whole_on_one_line(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    with real_ctx:
        LongPhase().deploy()

    assert rows_and_phase_lines(terminal.getvalue()) == [f"[{LONG}]", "✓ upgrade"]


def test_a_run_inside_a_step_indents_its_phase_lines_with_its_rows(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx, console.step("outer"):
        Service().deploy(exclude=["credentials", "upgrade", "assert-digest"])

    lines = strip_ansi(capsys.readouterr().err).splitlines()
    assert [line for line in lines if line.strip() in {"prepare", "release", "verify"}] == [
        "  prepare"
    ]
    assert any(line.startswith("  ✓ read-version") for line in lines)
