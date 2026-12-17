import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Unpack

import pytest
import typer

from bake import Context, Step, SteppedOptions, Steps, Warn, context, stepped_command
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import BaseSpace, LintStep, LintSteps
from tests.utils.stepped import failing, lint_steps, padded_step_rows, plain_text

RERUN = "Running the format phase once more."


class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []

    def step(self, name: str, *codes: int, at: str = "format", parallel: bool = False) -> LintStep:
        left = list(codes)

        def run() -> None:
            self.events.append(name)
            if code := left.pop(0) if left else 0:
                raise typer.Exit(code)

        return LintStep(run, tier="fast", at=at, parallel=parallel)


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


def _space(build: Callable[[], LintSteps]) -> BaseSpace:
    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return build()

    return Space()


def _fixing_space(recorder: Recorder) -> BaseSpace:
    steps = {
        "pre": recorder.step("pre", at="pre-format"),
        "fixes": recorder.step("fixes", 1),
        "formats": recorder.step("formats"),
        "check": recorder.step("check", at="check"),
    }
    return _space(lambda: lint_steps(steps))


def test_a_fix_reruns_the_format_phase_once_and_passes(
    recorder: Recorder, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        _fixing_space(recorder).lint()

    assert recorder.events == ["pre", "fixes", "formats", "fixes", "formats", "check"]
    err = capsys.readouterr().err
    assert padded_step_rows(err) == [
        "✓ pre    ",
        "✗ fixes    exit 1",
        "✓ formats",
        "✓ fixes  ",
        "✓ formats",
        "✓ check  ",
    ]
    assert strip_ansi(err).count(RERUN) == 1
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert plain_text(entry).startswith("lint  4 passed in ")


def test_a_failure_of_the_rerun_fails_lint_and_counts_once(
    recorder: Recorder, real_ctx: Context
) -> None:
    space = _space(lambda: lint_steps({"broken": recorder.step("broken", 1, 2, 0)}))

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        space.lint()

    assert exc_info.value.exit_code == 1
    assert recorder.events == ["broken", "broken"]
    [entry] = real_ctx.summary.entries
    assert plain_text(entry).splitlines()[1:] == ["  ✗ broken (exit 2)"]


@pytest.mark.parametrize("setting", ["pre_commit", "ci", "github_actions"])
def test_a_fix_fails_lint_under_pre_commit_and_in_ci(
    setting: str, recorder: Recorder, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, setting, True)

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        _fixing_space(recorder).lint()

    assert exc_info.value.exit_code == 1
    assert recorder.events == ["pre", "fixes", "formats", "check"]


@pytest.mark.parametrize("at", ["pre-format", "check"])
def test_a_failure_in_another_phase_reruns_nothing(
    at: str, recorder: Recorder, real_ctx: Context
) -> None:
    steps = {"formats": recorder.step("formats"), "fails": recorder.step("fails", 1, at=at)}

    with real_ctx, pytest.raises(typer.Exit):
        _space(lambda: lint_steps(steps)).lint()

    assert sorted(recorder.events) == ["fails", "formats"]


def test_fail_fast_runs_every_formatter_before_the_rerun(
    recorder: Recorder, real_ctx: Context
) -> None:
    steps = {
        "first": recorder.step("first", 1),
        "second": recorder.step("second", 1),
        "check": recorder.step("check", at="check"),
    }

    with real_ctx:
        _space(lambda: lint_steps(steps)).lint(fail_fast=True)

    assert recorder.events == ["first", "second", "first", "second", "check"]


def test_fail_fast_stops_at_a_failure_of_the_rerun(recorder: Recorder, real_ctx: Context) -> None:
    steps = {
        "broken": recorder.step("broken", 1, 1),
        "formats": recorder.step("formats"),
        "check": recorder.step("check", at="check"),
    }

    with real_ctx, pytest.raises(typer.Exit):
        _space(lambda: lint_steps(steps)).lint(fail_fast=True)

    assert recorder.events == ["broken", "formats", "broken"]
    [entry] = real_ctx.summary.entries
    assert plain_text(entry).startswith("lint  0 passed, 1 failed, 2 skipped in ")


def test_fail_fast_after_an_earlier_failure_starts_no_formatter(
    recorder: Recorder, real_ctx: Context
) -> None:
    steps = {"pre": recorder.step("pre", 1, at="pre-format"), "formats": recorder.step("formats")}

    with real_ctx, pytest.raises(typer.Exit):
        _space(lambda: lint_steps(steps)).lint(fail_fast=True)

    assert recorder.events == ["pre"]


def test_a_dry_run_reruns_nothing(recorder: Recorder) -> None:
    with context(dry_run=True), pytest.raises(typer.Exit):
        _fixing_space(recorder).lint()

    assert recorder.events == ["pre", "fixes", "formats", "check"]


def test_the_plan_lists_each_step_once(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with real_ctx:
        _space(lambda: lint_steps({"fixes": LintStep(failing(1), at="format")})).lint(plan=True)

    assert capsys.readouterr().out.count("fixes") == 1


def test_a_context_over_the_phase_stays_open_for_the_rerun(
    recorder: Recorder, real_ctx: Context
) -> None:
    @contextmanager
    def recorded() -> Generator[None]:
        recorder.events.append("open")
        yield
        recorder.events.append("close")

    steps = {"fixes": recorder.step("fixes", 1), "check": recorder.step("check", at="check")}

    with real_ctx:
        _space(lambda: lint_steps(steps).add_context("work", recorded, phases=["format"])).lint()

    assert recorder.events == ["open", "fixes", "fixes", "close", "check"]


def test_a_warning_of_the_first_run_is_not_reported_twice(
    recorder: Recorder, real_ctx: Context
) -> None:
    steps = {
        "warns": LintStep(lambda: Warn("old config"), tier="fast", at="format"),
        "fixes": recorder.step("fixes", 1),
    }

    with real_ctx:
        _space(lambda: lint_steps(steps)).lint()

    messages = [entry.message for entry in real_ctx.summary.entries if entry.steps is None]
    assert messages == ["old config"]


def test_a_warning_of_a_parallel_formatter_is_not_reported_twice(
    recorder: Recorder, real_ctx: Context
) -> None:
    steps = {
        "warns": LintStep(lambda: Warn("old config"), tier="fast", at="format", parallel=True),
        "fixes": recorder.step("fixes", 1, parallel=True),
    }

    with real_ctx:
        _space(lambda: lint_steps(steps)).lint(concurrency=2)

    messages = [entry.message for entry in real_ctx.summary.entries if entry.steps is None]
    assert messages == ["old config"]


def test_a_rerun_keeps_what_a_parallel_step_reported_meanwhile(real_ctx: Context) -> None:
    formatting, reported = threading.Event(), threading.Event()
    codes = [1, 0]

    class Space(BaseSpace):
        def _get_lint_steps(self, **_: object) -> LintSteps:
            return lint_steps({"fixes": LintStep(self._fix, tier="fast", at="format")})

        def _fix(self) -> None:
            self.ctx.summary.warning("from the formatter")
            formatting.set()
            assert reported.wait(timeout=10)
            raise typer.Exit(codes.pop(0))

        def _lint(self) -> None:
            self.lint()

        def _report(self) -> None:
            assert formatting.wait(timeout=10)
            self.ctx.summary.warning("from the sibling")
            self.ctx.summary.error("also from the sibling")
            reported.set()

        @stepped_command()
        def verify(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
            return Steps(
                {
                    "lint": Step(self._lint, parallel=True),
                    "sibling": Step(self._report, parallel=True),
                }
            )

    with real_ctx:
        Space().verify(concurrency=2)

    messages = [entry.message for entry in real_ctx.summary.entries if entry.steps is None]
    assert sorted(messages) == ["also from the sibling", "from the formatter", "from the sibling"]


def test_ctrl_c_in_the_first_run_keeps_its_results(recorder: Recorder, real_ctx: Context) -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    steps = {
        "formats": recorder.step("formats"),
        "stopped": LintStep(interrupt, tier="fast", at="format"),
        "check": recorder.step("check", at="check"),
    }

    with real_ctx, pytest.raises(KeyboardInterrupt):
        _space(lambda: lint_steps(steps)).lint()

    [entry] = real_ctx.summary.entries
    assert plain_text(entry).startswith("lint  1 passed, 1 failed, 1 skipped in ")


def test_a_rebuild_without_a_format_phase_still_runs(recorder: Recorder, real_ctx: Context) -> None:
    steps = {"fixes": recorder.step("fixes", 1, at="only")}

    with real_ctx, pytest.raises(typer.Exit):
        _space(lambda: Steps(steps, phases=["only"], tiers=["fast"], default_tier="fast")).lint()

    assert recorder.events == ["fixes"]
