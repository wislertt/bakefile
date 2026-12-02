import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import PropertyMock, patch

import pytest
import typer
from filelock import FileLock
from rich.text import Text
from typer.testing import CliRunner, Result

from bake import Context, console
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.summary import SummaryEntry
from bake.utils.settings import PlatformType, bake_settings
from bakelib import (
    BaseSpace,
    DvcSpace,
    FnoxSpace,
    GitHubActionsSpace,
    LintStep,
    LintSteps,
    ManagedContentSpace,
    NpmSpace,
    PythonSpace,
    RustSpace,
    SetupDevStage,
    SetupDevStep,
    SetupDevSteps,
    SubmodulesSpace,
)
from bakelib.spaces.base import machine_lock as machine_lock_module
from bakelib.spaces.base.steps import Steps

UV_SYNC = "uv sync --all-extras --all-groups --frozen"


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def real_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Context:
    # FORCE_COLOR makes the console interactive at import; these tests read the log shape
    monkeypatch.setattr(console.err, "is_interactive", False)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return context(chdir=tmp_path, dry_run=False)


def _fail(code: int) -> Callable[[], None]:
    def run() -> None:
        raise typer.Exit(code)

    return run


class SteppedSpace(BaseSpace):
    def _echo(self, name: str) -> Callable[[], object]:
        # a dry-run command prints its line and starts no process
        return lambda: self.ctx.run(f"echo {name}", dry_run=True)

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


class FailingSpace(SteppedSpace):
    def _get_setup_dev_steps(self) -> SetupDevSteps:
        return super()._get_setup_dev_steps().replace("tools-a", run=_fail(3))


def _plain(entry: SummaryEntry) -> str:
    return Text.from_markup(entry.message).plain if entry.markup else entry.message


def _ran(err: str) -> list[str]:
    echo = f"{MARKS.cmd} echo "
    return [line.split(echo)[1] for line in strip_ansi(err).splitlines() if echo in line]


def _rows(err: str) -> list[str]:
    return [
        line.rsplit("  ", 1)[0].rstrip()
        for line in strip_ansi(err).splitlines()
        if line.startswith(("✓", "✗"))
    ]


def _setup_dev_ran(
    capsys: pytest.CaptureFixture, ctx: Context, space: BaseSpace | None = None, **kwargs: Any
) -> list[str]:
    with ctx, patch.object(bake_settings, "platform", "macos"):
        (space or SteppedSpace()).setup_dev(**kwargs)
    return _ran(capsys.readouterr().err)


def _invoke(space: BaseSpace, args: list[str], ctx: Context) -> Result:
    return CliRunner().invoke(space._app, args, obj=ctx.obj)


ALL_IN_ORDER = ["pre", "platform-a", "tools-anchor", "tools-a", "project-a", "project-b"]


def test_setup_dev_prints_a_row_per_step_in_stage_order_and_adds_a_passing_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        SteppedSpace().setup_dev()

    err = capsys.readouterr().err
    assert _ran(err) == ALL_IN_ORDER
    assert _rows(err) == [f"✓ {name}" for name in ALL_IN_ORDER]
    assert "Setting up" not in err
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert _plain(entry).startswith("setup-dev  6 passed in ")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 1}, ["pre", "tools-anchor", "tools-a", "project-a", "project-b"]),
        ({"fast": 2}, ["pre", "project-a", "project-b"]),
        ({"tier": "platform"}, ["platform-a"]),
        ({"tier": "tools"}, ["tools-anchor", "tools-a"]),
        ({"fast": 2, "tier": "tools"}, ["tools-anchor", "tools-a"]),
        ({"include": ["tools-*", "pre"]}, ["pre", "tools-anchor", "tools-a"]),
        ({"fast": 2, "include": ["tools-*", "pre"]}, ["pre"]),
        ({"exclude": ["*-a"]}, ["pre", "tools-anchor", "project-b"]),
    ],
    ids=lambda value: (
        " ".join(f"{k}={v}" for k, v in value.items()) if isinstance(value, dict) else ""
    ),
)
def test_setup_dev_selects_steps_by_tier_then_include_and_exclude(
    kwargs: dict[str, Any], expected: list[str], real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _setup_dev_ran(capsys, real_ctx, **kwargs) == expected


@pytest.mark.parametrize("option", ["include", "exclude"])
def test_setup_dev_fails_on_an_include_or_exclude_name_that_matches_no_step(
    option: str, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        pytest.raises(
            ValueError, match=rf"--{option} 'tols-a' matches no step\. Existing steps: project-a,"
        ),
    ):
        if option == "include":
            SteppedSpace().setup_dev(include=["tols-a"])
        else:
            SteppedSpace().setup_dev(exclude=["tols-a"])

    assert _ran(capsys.readouterr().err) == []
    assert real_ctx.summary.entries == ()


def test_setup_dev_stops_at_the_first_failure_and_counts_the_rest_as_skipped(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().setup_dev()

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert _ran(err) == ["pre", "platform-a", "tools-anchor"]
    assert _rows(err)[-1] == "✗ tools-a       exit 3"
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = _plain(entry).splitlines()
    assert first.startswith("setup-dev  3 passed, 1 failed, 2 skipped in ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_setup_dev_no_fail_fast_keeps_going(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().setup_dev(fail_fast=False)

    assert exc_info.value.exit_code == 1
    assert _ran(capsys.readouterr().err) == [
        "pre",
        "platform-a",
        "tools-anchor",
        "project-a",
        "project-b",
    ]
    [entry] = real_ctx.summary.entries
    assert _plain(entry).splitlines()[0].startswith("setup-dev  5 passed, 1 failed in ")


def test_setup_dev_plan_prints_every_step_in_run_order_and_runs_nothing(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        SteppedSpace().setup_dev(plan=True, fast=1, exclude=["project-b"])

    captured = capsys.readouterr()
    assert [line.split() for line in captured.out.splitlines()] == [
        ["STEP", "TIER", "PRIORITY", "STAGE", "SELECTED"],
        ["pre", "project", "10", "PRE", "yes"],
        ["platform-a", "platform", "20", "PLATFORM", "no"],
        ["tools-anchor", "tools", "25", "TOOLS-5", "yes"],
        ["tools-a", "tools", "30", "TOOLS", "yes"],
        ["project-a", "project", "40", "PROJECT", "yes"],
        ["project-b", "project", "40", "PROJECT", "no"],
    ]
    assert captured.err == ""
    assert real_ctx.summary.entries == ()


def test_setup_dev_dry_run_prints_the_steps_and_adds_no_tally(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _setup_dev_ran(capsys, mock_ctx) == ALL_IN_ORDER
    assert mock_ctx.summary.entries == ()


def test_setup_dev_cli_takes_the_selection_flags(real_ctx: Context) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = _invoke(
            SteppedSpace(),
            [
                "setup-dev",
                "-f",
                "--include",
                "tools-*",
                "--include",
                "project-*",
                "--exclude",
                "project-b",
                "-c",
                "1",
                "--no-fail-fast",
            ],
            real_ctx,
        )

    assert result.exit_code == 0, result.output
    assert _ran(result.output) == ["tools-anchor", "tools-a", "project-a"]


def test_setup_dev_cli_tier_and_plan(real_ctx: Context) -> None:
    result = _invoke(SteppedSpace(), ["setup-dev", "--tier", "tools", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    selected = {row.split()[0] for row in result.output.splitlines()[1:] if row.endswith("yes")}
    assert selected == {"tools-anchor", "tools-a"}


def test_setup_dev_cli_rejects_an_unknown_tier(real_ctx: Context) -> None:
    result = _invoke(SteppedSpace(), ["setup-dev", "--tier", "fast"], real_ctx)

    assert result.exit_code == 2


class ChildSpace(SteppedSpace):
    def _get_setup_dev_steps(self) -> SetupDevSteps:
        steps = super()._get_setup_dev_steps()
        steps.add(
            {
                "after-anchor": SetupDevStep(
                    self._echo("after-anchor"), tier="tools", priority=SetupDevStage.TOOLS - 2
                ),
                "post": SetupDevStep(self._echo("post"), priority=SetupDevStage.POST),
                "appended": SetupDevStep(self._echo("appended")),
            }
        )
        steps.add({"between": SetupDevStep(self._echo("between"))}, after="project-a")
        steps.replace("project-b", run=self._echo("own-project-b"))
        steps.replace("platform-a", tier="project")
        steps.remove("pre")
        return steps


def test_a_child_adds_replaces_removes_and_places_setup_dev_steps_by_name(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _setup_dev_ran(capsys, mock_ctx, ChildSpace()) == [
        "tools-anchor",
        "after-anchor",
        "tools-a",
        "project-a",
        "between",
        "platform-a",
        "own-project-b",
        "appended",
        "post",
    ]


class MarkerSpace(BaseSpace):
    def _echo_step(self, spot: str, **kwargs: Any) -> SetupDevStep:
        return SetupDevStep(lambda: self.ctx.run(f"echo {spot}"), **kwargs)

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        return (
            super()
            ._get_setup_dev_steps()
            .add(
                {
                    "marker-project": self._echo_step("project"),
                    "marker-before-clean": self._echo_step(
                        "before-clean", priority=SetupDevStage.PROJECT - 7
                    ),
                    "marker-after-clean": self._echo_step(
                        "after-clean", priority=SetupDevStage.PROJECT - 2
                    ),
                    "marker-tools": self._echo_step(
                        "after-mise-tools", tier="tools", priority=SetupDevStage.TOOLS - 2
                    ),
                    "marker-post": self._echo_step("post", priority=SetupDevStage.POST),
                }
            )
        )


class MarkerFirst(MarkerSpace, PythonSpace): ...


class MarkerAfterStack(PythonSpace, MarkerSpace): ...


@pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)
def test_a_sibling_space_places_setup_dev_steps_by_stage_whatever_the_base_order(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        space().setup_dev(fast=1)

    err = strip_ansi(capsys.readouterr().err)
    order = [
        "mise install",
        "echo after-mise-tools",
        "uv python upgrade",
        "echo before-clean",
        "git clean",
        "echo after-clean",
        "pre-commit install",
        UV_SYNC,
        "echo project",
        "echo post",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)


class ManagedFirst(ManagedContentSpace, PythonSpace): ...


class ManagedAfterStack(PythonSpace, ManagedContentSpace): ...


@pytest.mark.parametrize(
    "space", [ManagedFirst, ManagedAfterStack], ids=["managed-first", "managed-after-stack"]
)
def test_setup_dev_syncs_managed_content_before_the_platform_and_tools_steps(
    space: type[BaseSpace], project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        space().setup_dev()

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("would write oxfmt.config.ts")
        < err.index("brew update")
        < err.index("mise install")
        < err.index("git clean")
    )
    assert list(project.iterdir()) == []


def _standalone(ctx: Context, standalone: bool):
    return patch.object(
        type(ctx.obj), "is_standalone_bakefile", new_callable=PropertyMock, return_value=standalone
    )


def test_setup_dev_runs_the_built_in_project_steps_in_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, _standalone(mock_ctx, True):
        PythonSpace().setup_dev(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("git clean")
        < err.index("pre-commit install")
        < err.index("bakefile sync --frozen")
        < err.index(UV_SYNC)
    )


def test_bakefile_sync_step_skips_a_bakefile_that_is_not_standalone(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, _standalone(mock_ctx, False):
        PythonSpace().setup_dev(fast=2)

    assert "bakefile sync" not in strip_ansi(capsys.readouterr().err)


def test_setup_dev_runs_the_platform_then_the_tools_steps(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        BaseSpace().setup_dev()

    err = strip_ansi(capsys.readouterr().err)
    order = ["brew update", "brew leaves", "brew install mise", "mise install", "git clean"]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)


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


@pytest.fixture
def platform_space() -> PlatformSpace:
    PlatformSpace.seen = []
    return PlatformSpace()


def test_an_unsupported_platform_runs_every_platform_step_dry_and_warns_once(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.setup_dev()

    assert sorted(platform_space.seen) == [
        ("at-platform", "linux", False),
        ("platform-a", "linux", True),
        ("platform-b", "linux", True),
        ("pre", "linux", False),
        ("tools-a", "linux", False),
    ]
    captured = capsys.readouterr()
    err = strip_ansi(captured.err)
    assert captured.out.count("Detected platform: linux") == 1
    assert err.count("is not officially supported") == 1
    assert err.index("pre") < err.index("is not officially supported") < err.index("platform-a")
    assert real_ctx.dry_run is False


def test_a_supported_platform_prints_the_detected_line_once_and_no_warning(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        platform_space.setup_dev()

    assert ("platform-a", "macos", False) in platform_space.seen
    captured = capsys.readouterr()
    assert captured.out.count("Detected platform: macos") == 1
    assert "not officially supported" not in strip_ansi(captured.err)


def test_a_space_can_support_another_platform(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class LinuxSpace(PlatformSpace):
        def _get_supported_platforms(self) -> set[PlatformType]:
            return super()._get_supported_platforms() | {"linux"}

    PlatformSpace.seen = []
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        LinuxSpace().setup_dev()

    assert ("platform-a", "linux", False) in PlatformSpace.seen
    assert "not officially supported" not in strip_ansi(capsys.readouterr().err)


def test_no_platform_line_prints_when_no_platform_step_is_selected(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.setup_dev(fast=1)

    captured = capsys.readouterr()
    assert "Detected platform" not in captured.out
    assert "not officially supported" not in strip_ansi(captured.err)


def test_a_parallel_step_waiting_for_a_machine_lock_says_so_while_it_waits(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    waiting_shown = threading.Event()

    class LockedSpace(BaseSpace):
        def _get_setup_dev_steps(self) -> SetupDevSteps:
            return Steps(
                {
                    "rustup": SetupDevStep(
                        lambda: None, tier="tools", parallel=True, machine_lock="rustup"
                    ),
                    "other": SetupDevStep(lambda: None, tier="tools", parallel=True),
                }
            )

    holder = FileLock(
        machine_lock_module.machine_locks_dir() / "rustup.lock",
        preserve_lock_file=True,
        fallback_to_soft=False,
        thread_local=False,
    )
    holder.acquire()
    seen: list[str] = []

    def release_once_the_line_shows() -> None:
        deadline = time.monotonic() + 5
        while not waiting_shown.wait(0.01) and time.monotonic() < deadline:
            seen.append(capsys.readouterr().err)
            if 'waiting for machine lock "rustup"' in "".join(seen):
                waiting_shown.set()
        holder.release()

    releaser = threading.Thread(target=release_once_the_line_shows)
    releaser.start()
    try:
        with real_ctx:
            LockedSpace().setup_dev(concurrency=2)
    finally:
        waiting_shown.set()
        releaser.join()

    before_the_row = strip_ansi("".join(seen))
    assert 'waiting for machine lock "rustup"' in before_the_row
    assert "✓ rustup" not in before_the_row


class LintedSpace(SteppedSpace):
    def _get_lint_steps(self) -> LintSteps:
        return Steps({"check": LintStep(lambda: None, tier="fast")})

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {}


def test_setup_dev_then_assert_setup_dev_ends_with_one_tally_per_stepped_command(
    real_ctx: Context,
) -> None:
    space = LintedSpace()
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        space.setup_dev()
        space.assert_setup_dev(fast=1)

    tallies = [_plain(entry).split("  ")[0] for entry in real_ctx.summary.entries]
    assert tallies == ["setup-dev", "lint"]


ALONE = ("alone", None, False)
PARALLEL = ("parallel", None, False)
BASE_STEPS = {
    "apply-migrations": ("project", "PRE", *ALONE),
    "brew": ("platform", "PLATFORM", "alone", "brew", True),
    "mise": ("platform", "PLATFORM", "alone", "brew", False),
    "mise-tools": ("tools", "TOOLS-5", *ALONE),
    "clean": ("project", "PROJECT-5", *ALONE),
    "pre-commit-install": ("project", "PROJECT", *PARALLEL),
    "bakefile-sync": ("project", "PROJECT", *PARALLEL),
    "install-dependencies": ("project", "PROJECT", *PARALLEL),
}
MANAGED_STEPS = {**BASE_STEPS, "managed-content-sync": ("project", "PRE", *ALONE)}


class ConfiguredDvcSpace(DvcSpace):
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"


@pytest.mark.parametrize(
    ("space", "expected"),
    [
        (BaseSpace, BASE_STEPS),
        (ManagedContentSpace, MANAGED_STEPS),
        (PythonSpace, {**BASE_STEPS, "uv-python-upgrade": ("tools", "TOOLS", *PARALLEL)}),
        (RustSpace, {**BASE_STEPS, "rustup": ("tools", "TOOLS", "parallel", "rustup", False)}),
        (SubmodulesSpace, {**BASE_STEPS, "submodules-sync": ("tools", "TOOLS", *PARALLEL)}),
        (NpmSpace, BASE_STEPS),
        (GitHubActionsSpace, MANAGED_STEPS),
        (
            FnoxSpace,
            {
                **BASE_STEPS,
                "fnox-age-key": ("project", "PROJECT", "alone", "fnox", False),
                "fnox-bootstrap-secrets": ("project", "PROJECT", "alone", None, True),
            },
        ),
        (
            ConfiguredDvcSpace,
            {
                **MANAGED_STEPS,
                "dvc-remote": ("project", "PROJECT", *ALONE),
                "pre-commit-install-pre-push": ("project", "PROJECT", *ALONE),
            },
        ),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_built_in_setup_dev_steps_match_the_audit(
    space: type[BaseSpace],
    expected: dict[str, tuple[str, str, str, str | None, bool]],
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space().setup_dev(plan=True)
        # --plan has no column for the flags: they never change the order
        steps = space()._get_setup_dev_steps()

    rows = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert rows[0] == ["STEP", "TIER", "PRIORITY", "STAGE", "SELECTED"]
    assert {
        name: (
            tier,
            stage,
            "parallel" if steps[name].parallel else "alone",
            steps[name].machine_lock,
            steps[name].interactive,
        )
        for name, tier, _, stage, _ in rows[1:]
    } == expected


def test_built_in_setup_dev_steps_run_in_the_audited_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Everything(ConfiguredDvcSpace, FnoxSpace, SubmodulesSpace, RustSpace, PythonSpace): ...

    with mock_ctx:
        Everything().setup_dev(plan=True)

    names = [line.split()[0] for line in capsys.readouterr().out.splitlines()[1:]]
    assert names == [
        "apply-migrations",
        "managed-content-sync",
        "brew",
        "mise",
        "mise-tools",
        "uv-python-upgrade",
        "rustup",
        "submodules-sync",
        "clean",
        "pre-commit-install",
        "bakefile-sync",
        "install-dependencies",
        "fnox-age-key",
        "fnox-bootstrap-secrets",
        "dvc-remote",
        "pre-commit-install-pre-push",
    ]
