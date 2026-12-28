import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import ClassVar, Unpack

import pytest
import typer

from bake import Bakebook, Context, Step, SteppedOptions, Steps, stepped_command
from tests.utils.interrupt import ctrl_c_once
from tests.utils.stepped import (
    commands_ran,
    echo,
    failing,
    invoke,
    plain_text,
    plan_every_stepped_command,
    step_rows,
)


class Service(Bakebook):
    @contextmanager
    def _impersonation(self) -> Generator[None]:
        self.ctx.run("echo impersonate", dry_run=True)
        try:
            yield
        finally:
            self.ctx.run("echo unset", dry_run=True)

    @stepped_command(help="Upgrade the release")
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_deploy_steps()

    def _get_deploy_steps(self) -> Steps[Step]:
        steps = Steps(
            {
                "read-version": Step(echo(self, "read-version"), at="prepare"),
                "credentials": Step(echo(self, "credentials"), at="release"),
                "upgrade": Step(echo(self, "upgrade"), at="release"),
                "assert-digest": Step(echo(self, "assert-digest"), at="verify"),
                "report": Step(echo(self, "report"), at="report"),
            },
            phases=("prepare", "release", "verify", "report"),
        )
        return steps.add_context("impersonation", self._impersonation, phases=("release", "verify"))


def test_a_context_opens_before_its_first_step_and_closes_after_its_last(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        Service().deploy()

    err = capsys.readouterr().err
    assert commands_ran(err) == [
        "read-version",
        "impersonate",
        "credentials",
        "upgrade",
        "assert-digest",
        "unset",
        "report",
    ]
    assert step_rows(err) == [
        "✓ read-version",
        "✓ open impersonation",
        "✓ credentials",
        "✓ upgrade",
        "✓ assert-digest",
        "✓ close impersonation",
        "✓ report",
    ]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).startswith("deploy  5 passed  ")


def test_a_context_with_no_selected_step_is_not_opened(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        Service().deploy(exclude=["credentials", "upgrade", "assert-digest"])

    assert step_rows(capsys.readouterr().err) == ["✓ read-version", "✓ report"]


def test_a_context_opens_around_the_one_selected_step_of_its_span(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        Service().deploy(exclude=["read-version", "credentials", "assert-digest", "report"])

    assert commands_ran(capsys.readouterr().err) == ["impersonate", "upgrade", "unset"]


class Witness(Service):
    seen: ClassVar[list[str]] = []

    @contextmanager
    def _impersonation(self) -> Generator[None]:
        try:
            yield
        except BaseException as exc:
            self.seen.append(type(exc).__name__)
            raise
        else:
            self.seen.append("no exception")


class UpgradeFails(Witness):
    def _get_deploy_steps(self) -> Steps[Step]:
        return super()._get_deploy_steps().replace("upgrade", run=failing(3))


def test_a_failed_step_is_not_raised_into_the_context_and_the_span_runs_on(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    Witness.seen = []

    with real_ctx, pytest.raises(typer.Exit):
        UpgradeFails().deploy()

    assert Witness.seen == ["no exception"]
    assert step_rows(capsys.readouterr().err) == [
        "✓ read-version",
        "✓ open impersonation",
        "✓ credentials",
        "✗ upgrade              exit 3",
        "✓ assert-digest",
        "✓ close impersonation",
        "✓ report",
    ]


def test_with_fail_fast_a_failed_step_closes_the_context_at_once(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        UpgradeFails().deploy(fail_fast=True)

    assert step_rows(capsys.readouterr().err) == [
        "✓ read-version",
        "✓ open impersonation",
        "✓ credentials",
        "✗ upgrade              exit 3",
        "✓ close impersonation",
    ]
    [tally] = real_ctx.summary.entries
    assert plain_text(tally).splitlines()[0].startswith("deploy  2 passed, 1 failed, 2 skipped")


class OpenFails(Service):
    @contextmanager
    def _impersonation(self) -> Generator[None]:
        self.ctx.run("echo no permission to impersonate", dry_run=True)
        raise typer.Exit(4)
        yield


@pytest.mark.parametrize(
    ("fail_fast", "rows", "counts"),
    [
        (False, ["✓ read-version", "✗ open impersonation   exit 4", "✓ report"], "2 passed"),
        (True, ["✓ read-version", "✗ open impersonation   exit 4"], "1 passed"),
    ],
    ids=["keeps-going", "fail-fast"],
)
def test_a_context_that_fails_to_open_skips_its_steps_and_is_the_failed_line(
    fail_fast: bool,
    rows: list[str],
    counts: str,
    real_ctx: Context,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        OpenFails().deploy(fail_fast=fail_fast)

    assert step_rows(capsys.readouterr().err) == rows
    [tally] = real_ctx.summary.entries
    first, *failed = plain_text(tally).splitlines()
    assert first.startswith(f"deploy  {counts}, 1 failed, ")
    assert failed == ["  ✗ open impersonation (exit 4)"]


class CloseFails(Service):
    @contextmanager
    def _impersonation(self) -> Generator[None]:
        yield
        raise RuntimeError("could not unset the impersonation")


def test_a_context_that_fails_to_close_fails_the_run_with_its_row_name(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx, pytest.raises(typer.Exit):
        CloseFails().deploy()

    err = capsys.readouterr().err
    assert step_rows(err)[-2:] == ["✗ close impersonation  exit 1", "✓ report"]
    assert "RuntimeError: could not unset the impersonation" in err
    [tally] = real_ctx.summary.entries
    first, *failed = plain_text(tally).splitlines()
    assert first.startswith("deploy  5 passed, 1 failed  ")
    assert failed == ["  ✗ close impersonation (exit 1)"]


def _interrupt() -> None:
    raise KeyboardInterrupt


class Interrupted(Witness):
    @contextmanager
    def _port_forward(self) -> Generator[None]:
        try:
            yield
        finally:
            self.seen.append("port-forward closed")

    def _get_deploy_steps(self) -> Steps[Step]:
        return (
            super()
            ._get_deploy_steps()
            .replace("assert-digest", run=_interrupt)
            .add_context("port-forward", self._port_forward, phases=("verify",))
        )


class Stubborn(Bakebook):
    folder: ClassVar[Path]

    @stepped_command(help="Ignore the first Ctrl-C twice at once")
    def rest(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_rest_steps()

    def _get_rest_steps(self) -> Steps[Step]:
        def wait(name: str) -> None:
            pid = self.folder / name
            self.ctx.run(f"trap '' INT; echo $$ > '{pid}'; while :; do sleep 0.1; done")

        return Steps(
            {name: Step(partial(wait, name), parallel=True) for name in ("first", "second")}
        )


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
def test_a_second_ctrl_c_ends_parallel_steps_that_ignore_the_first(
    real_ctx: Context, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(Stubborn, "folder", tmp_path, raising=False)
    pids = [tmp_path / "first", tmp_path / "second"]
    ctrl_c_once(lambda: all(pid.exists() and pid.read_text() for pid in pids), times=2)

    with real_ctx, pytest.raises(KeyboardInterrupt):
        Stubborn().rest(concurrency=2)

    # alone, the first one waits 3.5 s before its next step
    assert time.time() - max(pid.stat().st_mtime for pid in pids) < 3
    for pid in pids:
        found = subprocess.run(["ps", "-p", pid.read_text().strip()], capture_output=True)
        assert found.returncode == 1


def test_ctrl_c_closes_every_open_context_innermost_first_with_keyboard_interrupt(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    Witness.seen = []

    with real_ctx, pytest.raises(KeyboardInterrupt):
        Interrupted().deploy()

    assert Witness.seen == ["port-forward closed", "KeyboardInterrupt"]
    assert step_rows(capsys.readouterr().err)[-2:] == [
        "✓ close port-forward",
        "✓ close impersonation",
    ]
    [tally] = real_ctx.summary.entries
    first, *_ = plain_text(tally).splitlines()
    assert first.startswith("deploy  3 passed, 1 failed, 1 skipped  ")
    assert first.endswith("(interrupted)")


@pytest.mark.usefixtures("log_console")
def test_a_dry_run_opens_contexts_as_any_run_does(
    mock_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with mock_ctx:
        Service().deploy()

    assert commands_ran(capsys.readouterr().err) == [
        "read-version",
        "impersonate",
        "credentials",
        "upgrade",
        "assert-digest",
        "unset",
        "report",
    ]


class Parallel(Service):
    opened: ClassVar[list[str]] = []

    @contextmanager
    def _impersonation(self) -> Generator[None]:
        self.opened.append("open")
        yield

    def _get_deploy_steps(self) -> Steps[Step]:
        rollout = {
            name: Step(echo(self, name), at="release", parallel=True)
            for name in ("rollout-api", "rollout-worker")
        }
        return (
            super()
            ._get_deploy_steps()
            .add(rollout)
            .replace_context("impersonation", phases=("release",))
        )


def test_parallel_steps_inside_share_one_opening(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    Parallel.opened = []

    with real_ctx:
        Parallel().deploy(concurrency=2)

    assert Parallel.opened == ["open"]
    rows = step_rows(capsys.readouterr().err)
    assert rows[:2] == ["✓ read-version", "✓ open impersonation"]
    assert sorted(rows[2:6]) == ["✓ credentials", "✓ rollout-api", "✓ rollout-worker", "✓ upgrade"]
    assert rows[6:] == ["✓ close impersonation", "✓ assert-digest", "✓ report"]


def _plan(
    bakebook: Service, ctx: Context, capsys: pytest.CaptureFixture[str], exclude: list[str]
) -> str:
    with ctx:
        bakebook.deploy(plan=True, exclude=exclude)
    return capsys.readouterr().out


@pytest.mark.parametrize(
    ("excluded", "middle"),
    [
        (
            "read-version",
            [
                "prepare    read-version         -          no",
                "release    open impersonation",
                "           credentials          -          yes",
            ],
        ),
        (
            "credentials",
            [
                "prepare    read-version         -          yes",
                "release    credentials          -          no",
                "           open impersonation",
            ],
        ),
    ],
    ids=["first-of-phase", "mid-phase"],
)
def test_the_plan_shows_open_and_close_rows_where_they_happen_and_starts_nothing(
    excluded: str, middle: list[str], real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    Parallel.opened = []

    out = _plan(Parallel(), real_ctx, capsys, exclude=[excluded])

    assert Parallel.opened == []
    assert out.splitlines() == [
        "PHASE      STEP                 WAITS FOR  SELECTED",
        *middle,
        "           upgrade              -          yes",
        "         ┌ rollout-api          -          yes",
        "         └ rollout-worker       -          yes",
        "           close impersonation",
        "verify     assert-digest        -          yes",
        "report     report               -          yes",
    ]


def test_the_plan_names_a_context_that_is_not_opened_under_the_table(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _plan(Service(), real_ctx, capsys, exclude=["credentials", "upgrade", "assert-digest"])

    assert out.splitlines()[-2:] == [
        "",
        "impersonation is not opened: no step from release to verify is selected.",
    ]


def test_a_plan_with_overlapping_contexts_fails_with_exit_2_naming_both(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    class Overlap(Service):
        def _get_deploy_steps(self) -> Steps[Step]:
            steps = super()._get_deploy_steps()
            return steps.add_context("audit-log", self._impersonation, phases=("verify", "report"))

    with real_ctx, pytest.raises(typer.Exit) as exc_info:
        Overlap().deploy()

    assert exc_info.value.exit_code == 2
    err = capsys.readouterr().err
    assert commands_ran(err) == []
    assert "Contexts 'impersonation' (release to verify) and 'audit-log' (verify to report)" in (
        " ".join(err.split())
    )


class Child(Service):
    @contextmanager
    def _port_forward(self) -> Generator[None]:
        self.ctx.run("echo port-forward", dry_run=True)
        try:
            yield
        finally:
            self.ctx.run("echo stop-port-forward", dry_run=True)

    def _get_deploy_steps(self) -> Steps[Step]:
        steps = super()._get_deploy_steps()
        steps.add({"sync-jobs": Step(echo(self, "sync-jobs"), at="verify")})
        return steps.add_context("port-forward", self._port_forward, phases=("verify",))


def test_a_childs_step_in_a_spanned_phase_is_inside_and_its_context_nests(
    real_ctx: Context, capsys: pytest.CaptureFixture[str]
) -> None:
    with real_ctx:
        Child().deploy()

    assert commands_ran(capsys.readouterr().err) == [
        "read-version",
        "impersonate",
        "credentials",
        "upgrade",
        "port-forward",
        "assert-digest",
        "sync-jobs",
        "stop-port-forward",
        "unset",
        "report",
    ]


class Crate(Bakebook):
    upload_context: str = "upload-version"

    @contextmanager
    def _version_bump(self, version: str) -> Generator[None]:
        self.ctx.run(f"echo bump-{version}", dry_run=True)
        try:
            yield
        finally:
            self.ctx.run("echo restore", dry_run=True)

    @stepped_command(help="Build the crate")
    def build(self) -> Steps[Step]:
        steps = Steps(
            {
                "version-tool": Step(echo(self, "version-tool"), at="prepare"),
                "compile": Step(echo(self, "compile"), at="compile"),
                "package": Step(echo(self, "package"), at="check"),
            },
            phases=("prepare", "compile", "check"),
        )
        return steps.add_context(
            "build-version", lambda: self._version_bump("1.0"), phases=("compile", "check")
        )

    @stepped_command(help="Publish the crate")
    def deploy(self) -> Steps[Step]:
        steps = Steps({"publish": Step(echo(self, "publish")), "tag": Step(echo(self, "tag"))})
        return steps.add_context(self.upload_context, lambda: self._version_bump("1.0"))

    @stepped_command(help="Build, then deploy")
    def bd(self) -> Steps[Step]:
        return Steps.join(self.build(), self.deploy())


def test_a_joined_command_opens_each_member_commands_contexts_over_its_phases(
    real_ctx: Context,
) -> None:
    result = invoke(Crate(), ["bd"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == [
        "version-tool",
        "bump-1.0",
        "compile",
        "package",
        "restore",
        "bump-1.0",
        "publish",
        "tag",
        "restore",
    ]


def test_a_joined_plan_shows_the_member_contexts_at_the_prefixed_phases(
    real_ctx: Context,
) -> None:
    result = invoke(Crate(), ["bd", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "PHASE            STEP                  WAITS FOR  SELECTED",
        "build:prepare    version-tool          -          yes",
        "build:compile    open build-version",
        "                 compile               -          yes",
        "build:check      package               -          yes",
        "                 close build-version",
        "deploy           open upload-version",
        "                 publish               -          yes",
        "                 tag                   -          yes",
        "                 close upload-version",
    ]


class Clash(Crate):
    upload_context: str = "build-version"


@pytest.mark.parametrize("flags", [[], ["--plan"]], ids=["run", "plan"])
def test_a_context_name_in_two_member_commands_fails_the_joined_command_with_exit_2(
    flags: list[str], real_ctx: Context
) -> None:
    result = invoke(Clash(), ["bd", *flags], real_ctx)

    assert result.exit_code == 2
    assert commands_ran(result.output) == []
    assert " ".join(result.output.split()).endswith(
        "Context 'build-version' is in both 'build' and 'deploy', so they cannot be joined. "
        "Rename one of the two after what it serves."
    )


def test_the_plan_names_an_unopened_context_of_a_command_without_phases(
    real_ctx: Context,
) -> None:
    result = invoke(
        Crate(), ["deploy", "--plan", "--exclude", "publish", "--exclude", "tag"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[-1] == "upload-version is not opened: no step is selected."


def test_planning_every_stepped_command_catches_a_context_clash(real_ctx: Context) -> None:
    assert plan_every_stepped_command(Clash(), real_ctx) == {"build": 0, "deploy": 0, "bd": 2}
