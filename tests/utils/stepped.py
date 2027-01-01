import re
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from functools import partial
from pathlib import Path
from typing import ClassVar
from unittest.mock import PropertyMock, patch

import pytest
import typer
from filelock import FileLock, Timeout
from rich.text import Text
from typer.main import get_command_name
from typer.testing import CliRunner, Result

from bake import Bakebook, Context, Steps
from bake._typer_compat import give_help_bake_look
from bake.steps import machine_lock as machine_lock_module
from bake.steps.steps import StepFunction
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.summary import SummaryEntry
from bake.utils.constants import BAKE_REDECORATE
from bake.utils.settings import PlatformType
from bakelib import (
    LINT_DEFAULT_TIER,
    LINT_PHASES,
    LINT_TIERS,
    SETUP_DEV_DEFAULT_TIER,
    SETUP_DEV_PHASES,
    SETUP_DEV_TIERS,
    UPDATE_DEFAULT_TIER,
    UPDATE_PHASES,
    UPDATE_TIERS,
    BaseSpace,
    DvcSpace,
    LintStep,
    LintSteps,
    PreCommitSpace,
    PythonSpace,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)

SPACES_DOC = Path(__file__).parents[2] / "docs" / "site" / "bakelib" / "spaces.mdx"
STEPPED_DOC = SPACES_DOC.parents[1] / "concepts" / "stepped-commands.mdx"
PLAN_BRACKETS = {"\u250c", "\u2502", "\u2514", "/", "|", "\\"}


def plan_rows(out: str) -> dict[str, tuple[str, str, str]]:
    lines = strip_ansi(out).splitlines()
    assert lines[0].split() == ["TIERS", "\u25cf", "fast", "\u25cb", "slow"]
    header = ["PHASE", "STEP", "TIER", "WAITS", "FOR", "SELECTED"]
    assert lines[2].split() in (header, [*header, "HELP"])
    rows: dict[str, tuple[str, str, str]] = {}
    phase = ""
    for line in lines[3:]:
        cells = line.split()
        if not line.startswith(" "):
            phase, *cells = cells
        runs = "batch" if cells[0] in PLAN_BRACKETS else "alone"
        # off a terminal a step's help stays on its row: the words after SELECTED
        name, tier, waits, _, *_help = cells[1:] if runs == "batch" else cells
        assert waits == "-"
        rows[name] = (phase, tier, runs)
    return rows


def plan_help(out: str) -> dict[str, str]:
    lines = strip_ansi(out).splitlines()
    header = lines[2]
    if "HELP" not in header:
        return {line[header.index("STEP") :].split()[0]: "" for line in lines[3:]}
    step, help = header.index("STEP"), header.index("HELP")
    return {line[step:].split()[0]: line[help:].strip() for line in lines[3:]}


def documented_lint_steps() -> dict[str, tuple[str | None, set[str]]]:
    text = SPACES_DOC.read_text(encoding="utf-8")
    section = text.split("\n## Lint steps\n", 1)[1].split("\n## ", 1)[0]
    phases: dict[str, str] = {}
    tiers: dict[str, set[str]] = {}
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 2 and cells[0].strip("`") in LINT_PHASES:
            for name in re.findall(r"`([^`]+)`", cells[1]):
                phases[name] = cells[0].strip("`")
        elif len(cells) == 3:
            for tier, cell in zip(LINT_TIERS, cells[1:], strict=True):
                for name in re.findall(r"`([^`]+)`", cell):
                    tiers.setdefault(name, set()).add(tier)
    return {name: (phases.get(name), tiers.get(name, set())) for name in {*phases, *tiers}}


def documented_first_column(heading: str) -> list[str]:
    text = STEPPED_DOC.read_text(encoding="utf-8")
    section = text.split(f"\n{heading}\n", 1)[1]
    table = section.split("\n|", 1)[1].split("\n\n", 1)[0]
    # the header row and the |---| row come first
    return [line.strip("|").split("|")[0].strip() for line in ("|" + table).splitlines()[2:]]


def lint_steps(steps: Mapping[str, LintStep] | None = None) -> LintSteps:
    return LintSteps(steps, phases=LINT_PHASES, tiers=LINT_TIERS, default_tier=LINT_DEFAULT_TIER)


def failing(code: int) -> Callable[[], None]:
    def run() -> None:
        raise typer.Exit(code)

    return run


def plain_text(entry: SummaryEntry) -> str:
    return Text.from_markup(entry.message).plain if entry.markup else entry.message


def commands_ran(err: str) -> list[str]:
    echo = f"{MARKS.cmd} echo "
    return [line.split(echo)[1] for line in strip_ansi(err).splitlines() if echo in line]


def mise_commands(err: str) -> list[str]:
    cmd = f"{MARKS.cmd} "
    return [
        line.split(cmd, 1)[1].strip()
        for line in strip_ansi(err).splitlines()
        if f"{cmd}mise " in line
    ]


def padded_step_rows(err: str) -> list[str]:
    # the padding stays, so a test can see every row of a run share one name width
    return [
        line.rsplit("  ", 1)[0]
        for line in strip_ansi(err).splitlines()
        if line.startswith((MARKS.ok, MARKS.fail, f"{MARKS.warn} ", f"{MARKS.skip} "))
    ]


def step_rows(err: str) -> list[str]:
    return [row.rstrip() for row in padded_step_rows(err)]


_DIM_LINE = re.compile(r"^\x1b\[2m(\S[^\x1b]*)\x1b\[0m$")


def rows_and_phase_lines(out: str) -> list[str]:
    # a phase line is a whole dim line, so the output must come from a colour terminal
    lines: list[str] = []
    for line in out.splitlines():
        if dim := _DIM_LINE.match(line):
            lines.append(f"[{dim[1]}]")
        else:
            lines += step_rows(line)
    return lines


def plan_table(out: str) -> list[dict[str, str]]:
    # read by the header's columns: a phase is named once, a bracket may lead the step
    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("PHASE"))
    header = lines[start]
    columns = [
        name
        for name in ("PHASE", "STEP", "TIER", "WAITS FOR", "LOCK", "SELECTED", "HELP")
        if name in header
    ]
    edges = [header.index(name) for name in columns]
    rows: list[dict[str, str]] = []
    for line in lines[start + 1 :]:
        cells = [line[a:b].strip() for a, b in zip(edges, [*edges[1:], None], strict=True)]
        row = dict(zip(columns, cells, strict=True))
        row["STEP"] = row["STEP"].lstrip("┌│└ ")
        row["PHASE"] = row["PHASE"] or rows[-1]["PHASE"]
        rows.append(row)
    return rows


def setup_dev_steps(steps: dict[str, SetupDevStep]) -> SetupDevSteps:
    return Steps(
        steps,
        phases=SETUP_DEV_PHASES,
        tiers=SETUP_DEV_TIERS,
        default_tier=SETUP_DEV_DEFAULT_TIER,
    )


def update_steps(steps: Mapping[str, UpdateStep]) -> UpdateSteps:
    # a test Space that starts from scratch still needs update's phases and tiers
    return Steps(
        steps,
        phases=UPDATE_PHASES,
        tiers=UPDATE_TIERS,
        default_tier=UPDATE_DEFAULT_TIER,
    )


def invoke(bakebook: Bakebook, args: list[str], ctx: Context) -> Result:
    # the group `bake` runs a bakebook under does this; here the book runs alone
    give_help_bake_look()
    return CliRunner().invoke(bakebook._app, args, obj=ctx.obj)


def plan_every_stepped_command(bakebook: Bakebook, ctx: Context) -> dict[str, int]:
    # a join's clash shows only when it plans, never at load: plan each stepped command
    names = [
        command.name or get_command_name(getattr(command.callback, "__name__", ""))
        for command in bakebook._app.registered_commands
        if command.callback is not None and hasattr(command.callback, BAKE_REDECORATE)
    ]
    return {name: invoke(bakebook, [name, "--plan"], ctx).exit_code for name in names}


def standalone_bakefile(ctx: Context, standalone: bool) -> AbstractContextManager[object]:
    return patch.object(
        type(ctx.obj), "is_standalone_bakefile", new_callable=PropertyMock, return_value=standalone
    )


def echo(bakebook: Bakebook, text: str) -> StepFunction:
    # a dry-run command prints its line and starts no process
    return lambda: bakebook.ctx.run(f"echo {text}", dry_run=True)


class NoLive:
    def __init__(self, _frame: object) -> None: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


class SteppedSpace(BaseSpace):
    def _get_lint_steps(self, **_: object) -> LintSteps:
        return lint_steps(
            {
                "check-a": LintStep(echo(self, "check-a"), tier="fast", at="check"),
                "format-a": LintStep(echo(self, "format-a"), tier="fast", at="format"),
                "slow-check": LintStep(echo(self, "slow-check"), at="check"),
                "check-b": LintStep(echo(self, "check-b"), tier="fast", at="check"),
            }
        )

    def _get_setup_dev_steps(self, **_: object) -> SetupDevSteps:
        return setup_dev_steps(
            {
                "project-a": SetupDevStep(echo(self, "project-a"), at="project"),
                "tools-a": SetupDevStep(
                    echo(self, "tools-a"), tier="tools", at="tools", after="tools-anchor"
                ),
                "platform-a": SetupDevStep(
                    echo(self, "platform-a"), tier="platform", at="platform"
                ),
                "pre": SetupDevStep(echo(self, "pre"), at="pre"),
                "project-b": SetupDevStep(echo(self, "project-b"), at="project"),
                "tools-anchor": SetupDevStep(echo(self, "tools-anchor"), tier="tools", at="tools"),
            }
        )

    def _get_update_steps(self, **_: object) -> UpdateSteps:
        return update_steps(
            {
                "project-a": UpdateStep(echo(self, "project-a"), at="project"),
                "tools-a": UpdateStep(
                    echo(self, "tools-a"), tier="tools", at="tools", after="tools-anchor"
                ),
                "platform-a": UpdateStep(echo(self, "platform-a"), tier="platform", at="platform"),
                "pre": UpdateStep(echo(self, "pre"), at="pre"),
                "project-b": UpdateStep(echo(self, "project-b"), at="project"),
                "tools-anchor": UpdateStep(echo(self, "tools-anchor"), tier="tools", at="tools"),
            }
        )


class MarkerSpace(BaseSpace):
    def _marker(self, spot: str) -> StepFunction:
        return lambda: self.ctx.run(f"echo {spot}")

    def _echo_step(self, spot: str, at: str = "check") -> LintStep:
        return LintStep(self._marker(spot), tier="fast", at=at)

    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add_phase("after-format", after="format")
            .add(
                {
                    "marker-check": self._echo_step("check"),
                    "marker-after-format": self._echo_step("after-format", "after-format"),
                    "marker-pre-format": self._echo_step("pre-format", "pre-format"),
                }
            )
        )

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return (
            super()
            ._get_setup_dev_steps(**options)
            .add(
                {
                    "marker-pre": SetupDevStep(self._marker("at-pre"), at="pre"),
                    "marker-tools": SetupDevStep(
                        self._marker("at-tools"), tier="tools", at="tools"
                    ),
                    "marker-before-clean": SetupDevStep(self._marker("before-clean"), at="project"),
                    "marker-project": SetupDevStep(self._marker("at-project"), at="project"),
                    "marker-post": SetupDevStep(self._marker("at-post"), at="post"),
                }
            )
            .extend("clean", after="marker-before-clean")
        )

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return (
            super()
            ._get_update_steps(**options)
            .add(
                {
                    "marker-project": UpdateStep(self._marker("project"), at="project"),
                    "marker-pre": UpdateStep(self._marker("before-any-upgrade"), at="pre"),
                    "marker-tools": UpdateStep(
                        self._marker("after-mise-upgrade"), tier="tools", at="tools"
                    ),
                    "marker-post": UpdateStep(self._marker("after-upgrade"), at="post"),
                }
            )
        )


class MarkerFirst(MarkerSpace, PythonSpace): ...


class MarkerAfterStack(PythonSpace, MarkerSpace): ...


BOTH_ORDERS = pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)


class ManagedSpace(BaseSpace):
    bake_manage_content = True


class ManagedPythonSpace(PythonSpace):
    bake_manage_content = True


class PlatformSpace(BaseSpace):
    seen: ClassVar[list[tuple[str, PlatformType, bool]]] = []

    def _record(self, name: str) -> Callable[[], None]:
        return lambda: self.seen.append((name, self.ctx.platform, self.ctx.dry_run))

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        # emptied, not built from scratch: the base's platform context stays
        steps = super()._get_setup_dev_steps(**options)
        return steps.remove(*steps).add(
            {
                "pre": SetupDevStep(self._record("pre"), at="pre"),
                "platform-a": SetupDevStep(
                    self._record("platform-a"), tier="platform", at="platform"
                ),
                "platform-b": SetupDevStep(
                    self._record("platform-b"), tier="platform", at="platform", parallel=True
                ),
                "at-platform": SetupDevStep(
                    self._record("at-platform"), at="platform", parallel=True
                ),
                "tools-a": SetupDevStep(self._record("tools-a"), tier="tools", at="tools"),
            }
        )

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        platform = partial(UpdateStep, at="platform", parallel=True)
        steps = super()._get_update_steps(**options)
        return steps.remove(*steps).add(
            {
                "pre": UpdateStep(self._record("pre"), at="pre"),
                "platform-a": UpdateStep(
                    self._record("platform-a"), tier="platform", at="platform"
                ),
                "platform-b": platform(self._record("platform-b"), tier="platform"),
                "at-platform": platform(self._record("at-platform")),
                "tools-a": UpdateStep(self._record("tools-a"), tier="tools", at="tools"),
            }
        )


# DVC declares a git hook, so it loads only with a hook tool that can write it
class ConfiguredDvcSpace(DvcSpace, PreCommitSpace):
    bake_manage_content = True
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"


def is_machine_lock_held(name: str) -> bool:
    lock = FileLock(
        machine_lock_module.machine_locks_dir() / f"{name}.lock",
        preserve_lock_file=True,
        fallback_to_soft=False,
    )
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return True
    lock.release()
    return False
