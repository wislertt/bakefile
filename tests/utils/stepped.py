from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import ClassVar
from unittest.mock import PropertyMock, patch

import pytest
import typer
from rich.text import Text
from typer.testing import CliRunner, Result

from bake import Bakebook, Context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.summary import SummaryEntry
from bake.utils.settings import PlatformType
from bakelib import (
    BaseSpace,
    DvcSpace,
    LintStep,
    LintSteps,
    ManagedContentSpace,
    PythonSpace,
    SetupDevStage,
    SetupDevStep,
    SetupDevSteps,
    UpdateStage,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.steps import LINT_CHECKPOINTS, LINT_TIERS, StepFunction, Steps


def lint_steps(steps: Mapping[str, LintStep] | None = None) -> LintSteps:
    return LintSteps(steps, checkpoints=LINT_CHECKPOINTS, tiers=LINT_TIERS, default_tier="fast")


def failing(code: int) -> Callable[[], None]:
    def run() -> None:
        raise typer.Exit(code)

    return run


def plain_text(entry: SummaryEntry) -> str:
    return Text.from_markup(entry.message).plain if entry.markup else entry.message


def commands_ran(err: str) -> list[str]:
    echo = f"{MARKS.cmd} echo "
    return [line.split(echo)[1] for line in strip_ansi(err).splitlines() if echo in line]


def padded_step_rows(err: str) -> list[str]:
    # the padding stays, so a test can see every row of a run share one name width
    return [
        line.rsplit("  ", 1)[0]
        for line in strip_ansi(err).splitlines()
        if line.startswith((MARKS.ok, MARKS.fail, f"{MARKS.warn} ", f"{MARKS.skip} "))
    ]


def step_rows(err: str) -> list[str]:
    return [row.rstrip() for row in padded_step_rows(err)]


def invoke(space: Bakebook, args: list[str], ctx: Context) -> Result:
    return CliRunner().invoke(space._app, args, obj=ctx.obj)


def standalone_bakefile(ctx: Context, standalone: bool) -> AbstractContextManager[object]:
    return patch.object(
        type(ctx.obj), "is_standalone_bakefile", new_callable=PropertyMock, return_value=standalone
    )


class NoLive:
    def __init__(self, _frame: object) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


class SteppedSpace(BaseSpace):
    def _echo(self, name: str) -> StepFunction:
        # a dry-run command prints its line and starts no process
        return lambda: self.ctx.run(f"echo {name}", dry_run=True)

    def _get_lint_steps(self) -> LintSteps:
        return lint_steps(
            {
                "check-a": LintStep(self._echo("check-a"), tier="fast", at="check"),
                "format-a": LintStep(self._echo("format-a"), tier="fast", at="format"),
                "slow-check": LintStep(self._echo("slow-check"), at="check"),
                "check-b": LintStep(self._echo("check-b"), tier="fast", at="check"),
            }
        )

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        return Steps(
            {
                "project-a": SetupDevStep(self._echo("project-a")),
                "tools-a": SetupDevStep(self._echo("tools-a"), tier="tools"),
                "platform-a": SetupDevStep(self._echo("platform-a"), tier="platform"),
                "pre": SetupDevStep(self._echo("pre"), priority=SetupDevStage.PRE),
                "project-b": SetupDevStep(self._echo("project-b")),
                "tools-anchor": SetupDevStep(
                    self._echo("tools-anchor"), tier="tools", priority=SetupDevStage.TOOLS - 5
                ),
            }
        )

    def _get_update_steps(self) -> UpdateSteps:
        return Steps(
            {
                "project-a": UpdateStep(self._echo("project-a")),
                "tools-a": UpdateStep(self._echo("tools-a"), tier="tools"),
                "platform-a": UpdateStep(self._echo("platform-a"), tier="platform"),
                "pre": UpdateStep(self._echo("pre"), priority=UpdateStage.PRE),
                "project-b": UpdateStep(self._echo("project-b")),
                "tools-anchor": UpdateStep(
                    self._echo("tools-anchor"), tier="tools", priority=UpdateStage.TOOLS - 5
                ),
            }
        )


class MarkerSpace(BaseSpace):
    def _marker(self, spot: str) -> StepFunction:
        return lambda: self.ctx.run(f"echo {spot}")

    def _echo_step(self, spot: str, at: str = "check") -> LintStep:
        return LintStep(self._marker(spot), tier="fast", at=at)

    def _get_lint_steps(self) -> LintSteps:
        return (
            super()
            ._get_lint_steps()
            .add_checkpoint("after-format", after="format")
            .add(
                {
                    "marker-check": self._echo_step("check"),
                    "marker-after-format": self._echo_step("after-format", "after-format"),
                    "marker-pre-format": self._echo_step("pre-format", "pre-format"),
                }
            )
        )

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        return (
            super()
            ._get_setup_dev_steps()
            .add(
                {
                    "marker-project": SetupDevStep(self._marker("project")),
                    "marker-before-clean": SetupDevStep(
                        self._marker("before-clean"), priority=SetupDevStage.PROJECT - 7
                    ),
                    "marker-after-clean": SetupDevStep(
                        self._marker("after-clean"), priority=SetupDevStage.PROJECT - 2
                    ),
                    "marker-tools": SetupDevStep(
                        self._marker("after-mise-tools"),
                        tier="tools",
                        priority=SetupDevStage.TOOLS - 2,
                    ),
                    "marker-post": SetupDevStep(self._marker("post"), priority=SetupDevStage.POST),
                }
            )
        )

    def _get_update_steps(self) -> UpdateSteps:
        return (
            super()
            ._get_update_steps()
            .add(
                {
                    "marker-project": UpdateStep(self._marker("project")),
                    "marker-pre": UpdateStep(
                        self._marker("before-any-upgrade"), priority=UpdateStage.PRE
                    ),
                    "marker-before-project": UpdateStep(
                        self._marker("before-project"), priority=UpdateStage.PROJECT - 2
                    ),
                    "marker-tools": UpdateStep(
                        self._marker("after-mise-upgrade"),
                        tier="tools",
                        priority=UpdateStage.TOOLS - 2,
                    ),
                    "marker-post": UpdateStep(
                        self._marker("after-upgrade"), priority=UpdateStage.POST
                    ),
                }
            )
        )


class MarkerFirst(MarkerSpace, PythonSpace): ...


class MarkerAfterStack(PythonSpace, MarkerSpace): ...


BOTH_ORDERS = pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)


class ManagedFirst(ManagedContentSpace, PythonSpace): ...


class ManagedAfterStack(PythonSpace, ManagedContentSpace): ...


BOTH_MANAGED_ORDERS = pytest.mark.parametrize(
    "space", [ManagedFirst, ManagedAfterStack], ids=["managed-first", "managed-after-stack"]
)


class PlatformSpace(BaseSpace):
    seen: ClassVar[list[tuple[str, PlatformType, bool]]] = []

    def _record(self, name: str) -> Callable[[], None]:
        return lambda: self.seen.append((name, self.ctx.platform, self.ctx.dry_run))

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        return Steps(
            {
                "pre": SetupDevStep(self._record("pre"), priority=SetupDevStage.PRE),
                "platform-a": SetupDevStep(self._record("platform-a"), tier="platform"),
                "platform-b": SetupDevStep(
                    self._record("platform-b"), tier="platform", parallel=True
                ),
                "at-platform": SetupDevStep(
                    self._record("at-platform"), priority=SetupDevStage.PLATFORM, parallel=True
                ),
                "tools-a": SetupDevStep(self._record("tools-a"), tier="tools"),
            }
        )

    def _get_update_steps(self) -> UpdateSteps:
        return Steps(
            {
                "pre": UpdateStep(self._record("pre"), priority=UpdateStage.PRE),
                "platform-a": UpdateStep(self._record("platform-a"), tier="platform"),
                "platform-b": UpdateStep(
                    self._record("platform-b"), tier="platform", parallel=True
                ),
                "at-platform": UpdateStep(
                    self._record("at-platform"), priority=UpdateStage.PLATFORM, parallel=True
                ),
                "tools-a": UpdateStep(self._record("tools-a"), tier="tools"),
            }
        )


class ConfiguredDvcSpace(DvcSpace):
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"
