import threading
import time
from contextlib import AbstractContextManager
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import typer
from filelock import FileLock

from bake import Context
from bake.steps import machine_lock as machine_lock_module
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import PlatformType, bake_settings
from bakelib import (
    BaseSpace,
    FnoxSpace,
    GitHubActionsSpace,
    LintStep,
    LintSteps,
    NpmSpace,
    PreCommitSpace,
    PythonSpace,
    RustSpace,
    SetupDevStep,
    SetupDevSteps,
    SubmodulesSpace,
    UpdateSteps,
)
from bakelib.bakebooks.misc import clean
from bakelib.spaces.base.steps import PLATFORM_PHASE, SetupDevTier
from tests.utils.misc import write_pyproject
from tests.utils.stepped import (
    ConfiguredDvcSpace,
    ManagedPythonSpace,
    ManagedSpace,
    MarkerAfterStack,
    MarkerFirst,
    PlatformSpace,
    SteppedSpace,
    commands_ran,
    echo,
    failing,
    invoke,
    lint_steps,
    plain_text,
    plan_table,
    setup_dev_steps,
    standalone_bakefile,
    step_rows,
)

UV_SYNC = "uv sync --all-extras --all-groups --frozen"


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    return tmp_path


class FailingSpace(SteppedSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return super()._get_setup_dev_steps(**options).replace("tools-a", run=failing(3))


def _setup_dev_ran(
    capsys: pytest.CaptureFixture, ctx: Context, space: BaseSpace | None = None, **kwargs: Any
) -> list[str]:
    with ctx, patch.object(bake_settings, "platform", "macos"):
        (space or SteppedSpace()).setup_dev(**kwargs)
    return commands_ran(capsys.readouterr().err)


ALL_IN_ORDER = ["pre", "platform-a", "tools-anchor", "tools-a", "project-a", "project-b"]
WITHOUT_PLATFORM = [name for name in ALL_IN_ORDER if name != "platform-a"]


def test_setup_dev_prints_a_row_per_step_in_phase_order_and_adds_a_passing_tally(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        SteppedSpace().setup_dev()

    err = capsys.readouterr().err
    assert commands_ran(err) == WITHOUT_PLATFORM
    assert step_rows(err) == [f"✓ {name}" for name in WITHOUT_PLATFORM]
    assert "Setting up" not in err
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert plain_text(entry).startswith("setup-dev  5 passed, 1 not run  ")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fast": 1}, ["pre", "project-a", "project-b"]),
        pytest.param(
            {"fast": 2}, ["pre", "project-a", "project-b"], id="fast=2 stops at the lowest tier"
        ),
        ({"tier": ["platform"]}, ["platform-a"]),
        ({"tier": ["tools"]}, ["tools-anchor", "tools-a"]),
        ({"tier": ["platform", "project"]}, ["pre", "platform-a", "project-a", "project-b"]),
        ({"no_tiers": True, "include": ["tools-*", "pre"]}, ["pre", "tools-anchor", "tools-a"]),
        (
            {"fast": 2, "include": ["tools-*"]},
            ["pre", "tools-anchor", "tools-a", "project-a", "project-b"],
        ),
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


EXISTING_STEPS = "Existing steps: project-a, tools-a, platform-a, pre, project-b, tools-anchor."


@pytest.mark.parametrize("option", ["include", "exclude"])
def test_setup_dev_cli_ends_with_one_error_line_for_a_name_that_matches_no_step(
    option: str, real_ctx: Context
) -> None:
    result = invoke(SteppedSpace(), ["setup-dev", f"--{option}", "tols-a"], real_ctx)

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert strip_ansi(result.output).splitlines() == [
        f"{MARKS.fail} --{option} 'tols-a' matches no step. "
        f"Did you mean 'tools-a'? {EXISTING_STEPS}"
    ]
    assert real_ctx.summary.entries == ()


def test_setup_dev_cli_ends_with_one_error_line_for_a_hook_that_names_no_step(
    real_ctx: Context,
) -> None:
    class Misspelt(SteppedSpace):
        def _get_setup_dev_steps(self, **options: object):
            return super()._get_setup_dev_steps(**options).remove("tols-a")

    result = invoke(Misspelt(), ["setup-dev"], real_ctx)

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert strip_ansi(result.output).splitlines() == [
        f"{MARKS.fail} No step named 'tols-a'. Did you mean 'tools-a'? {EXISTING_STEPS}"
    ]


def test_setup_dev_stops_at_the_first_failure_and_counts_the_rest_as_skipped(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().setup_dev(slow=1)

    assert exc_info.value.exit_code == 1
    err = capsys.readouterr().err
    assert commands_ran(err) == ["pre", "platform-a", "tools-anchor"]
    assert step_rows(err)[-1] == "✗ tools-a       exit 3"
    [entry] = real_ctx.summary.entries
    assert entry.severity == "error"
    first, *rest = plain_text(entry).splitlines()
    assert first.startswith("setup-dev  3 passed, 1 failed, 2 skipped  ")
    assert rest == ["  ✗ tools-a (exit 3)"]


def test_setup_dev_no_fail_fast_keeps_going(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with (
        real_ctx,
        patch.object(bake_settings, "platform", "macos"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        FailingSpace().setup_dev(slow=1, fail_fast=False)

    assert exc_info.value.exit_code == 1
    assert commands_ran(capsys.readouterr().err) == [
        "pre",
        "platform-a",
        "tools-anchor",
        "project-a",
        "project-b",
    ]
    [entry] = real_ctx.summary.entries
    assert plain_text(entry).splitlines()[0].startswith("setup-dev  5 passed, 1 failed  ")


def test_setup_dev_plan_prints_every_step_by_phase_and_runs_nothing(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        SteppedSpace().setup_dev(plan=True, exclude=["project-b"])

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "TIERS  ● project  ● tools  ○ platform",
        "",
        "PHASE       STEP          TIER      WAITS FOR     SELECTED",
        "pre         pre           project   -             yes",
        "platform    platform-a    platform  -             no",
        "tools       tools-anchor  tools     -             yes",
        "            tools-a       tools     tools-anchor  yes",
        "project     project-a     project   -             yes",
        "            project-b     project   -             no",
    ]
    assert captured.err == ""
    assert real_ctx.summary.entries == ()


def test_setup_dev_counts_the_steps_of_the_tiers_left_out_as_not_run(real_ctx: Context) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        SteppedSpace().setup_dev(fast=2)

    [entry] = real_ctx.summary.entries
    assert plain_text(entry).startswith("setup-dev  3 passed, 3 not run  ")


def test_setup_dev_dry_run_prints_the_steps_and_adds_no_tally(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _setup_dev_ran(capsys, mock_ctx) == WITHOUT_PLATFORM
    assert mock_ctx.summary.entries == ()


def test_setup_dev_cli_takes_the_selection_flags(real_ctx: Context) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = invoke(
            SteppedSpace(),
            [
                "setup-dev",
                "-n",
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
    assert commands_ran(result.output) == ["tools-anchor", "tools-a", "project-a"]


def test_setup_dev_cli_takes_verbose(real_ctx: Context) -> None:
    result = invoke(SteppedSpace(), ["setup-dev", "-v", "--tier", "tools"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["tools-anchor", "tools-a"]


def test_setup_dev_cli_takes_tier_more_than_once_with_plan(real_ctx: Context) -> None:
    result = invoke(
        SteppedSpace(), ["setup-dev", "--tier", "tools", "--tier", "project", "--plan"], real_ctx
    )

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == "TIERS  ● project  ● tools  ○ platform"
    selected = [line.split()[-4] for line in lines[3:] if line.endswith("yes")]
    assert selected == ["pre", "tools-anchor", "tools-a", "project-a", "project-b"]
    assert commands_ran(result.output) == []


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], {"project", "tools"}),
        (["-s"], {"project", "tools", "platform"}),
        (["-f"], {"project"}),
    ],
    ids=["default", "-s", "-f"],
)
def test_setup_dev_leaves_out_the_platform_tier_and_f_the_tools_tier_too(
    args: list[str], expected: set[str], real_ctx: Context
) -> None:
    result = invoke(PythonSpace(), ["setup-dev", *args, "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    selected = {row["TIER"] for row in plan_table(result.output) if row["SELECTED"] == "yes"}
    assert selected == expected


class ProjectDefaultSpace(SteppedSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return super()._get_setup_dev_steps(**options).set_default_tier("project")


@pytest.mark.parametrize(
    ("space", "args", "expected"),
    [
        (ProjectDefaultSpace, ["-s"], ["pre", "tools-anchor", "tools-a", "project-a", "project-b"]),
        (ProjectDefaultSpace, ["-ss"], ALL_IN_ORDER),
        (ProjectDefaultSpace, ["-sss"], ALL_IN_ORDER),
        (SteppedSpace, ["-s"], ALL_IN_ORDER),
        (SteppedSpace, ["-f", "-s"], ["pre", "tools-anchor", "tools-a", "project-a", "project-b"]),
    ],
    ids=["one tier up", "two tiers up", "clamped", "shipped default", "with -f"],
)
def test_setup_dev_cli_s_adds_one_tier_above_the_default(
    space: type[SteppedSpace], args: list[str], expected: list[str], real_ctx: Context
) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = invoke(space(), ["setup-dev", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (
            ["--tier", "tool"],
            "No tier named 'tool'. Did you mean 'tools'? Tiers: project, tools, platform.",
        ),
        (
            ["--tier", "tools", "-f"],
            "--tier picks tiers outright, so -s and -f cannot be used with it.",
        ),
        (
            ["--tier", "tools", "-s"],
            "--tier picks tiers outright, so -s and -f cannot be used with it.",
        ),
        (
            ["--all-tiers", "-f"],
            "--all-tiers picks every tier, so -s, -f and --tier cannot be used with it.",
        ),
    ],
    ids=["unknown", "with -f", "with -s", "all with -f"],
)
def test_setup_dev_cli_ends_with_one_error_line_for_a_tier_it_cannot_pick(
    args: list[str], error: str, real_ctx: Context
) -> None:
    result = invoke(SteppedSpace(), ["setup-dev", *args], real_ctx)

    assert result.exit_code == 2
    assert strip_ansi(result.output).splitlines() == [f"{MARKS.fail} {error}"]
    assert commands_ran(result.output) == []


def _option_help(output: str, option: str) -> str:
    # the help box wraps an option's text onto indented lines below the option's own
    lines = [line.strip("│") for line in output.splitlines()]
    start = next(i for i, line in enumerate(lines) if option in line.split())
    rest = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.startswith("  ") or not line.strip():
            break
        rest.append(line)
    return " ".join(" ".join(rest).split())


@pytest.mark.parametrize("command", ["lint", "setup-dev", "update"])
@pytest.mark.parametrize("option", ["--tier", "-s", "-f", "-a"])
def test_stepped_command_help_names_no_tier_and_points_to_plan(
    command: str, option: str, real_ctx: Context
) -> None:
    result = invoke(SteppedSpace(), [command, "--help"], real_ctx)

    assert result.exit_code == 0, result.output
    text = _option_help(result.output, option)
    assert "--plan" in text
    tier_names = {"fast", "slow", "project", "tools", "platform", "check", "checks"}
    words = {word.strip(",.:;()") for word in text.split()}
    assert words.isdisjoint(tier_names), text


def test_setup_dev_cli_all_tiers_runs_every_tier_whatever_the_default(real_ctx: Context) -> None:
    with patch.object(bake_settings, "platform", "macos"):
        result = invoke(ProjectDefaultSpace(), ["setup-dev", "-a"], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ALL_IN_ORDER


class ChildSpace(SteppedSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        steps = super()._get_setup_dev_steps(**options)
        steps.add(
            {
                "post": SetupDevStep(echo(self, "post"), at="post"),
                "after-anchor": SetupDevStep(
                    echo(self, "after-anchor"), tier="tools", at="tools", after="tools-anchor"
                ),
                "appended": SetupDevStep(echo(self, "appended"), at="project"),
                "before-b": SetupDevStep(echo(self, "before-b"), at="project"),
            }
        )
        steps.extend("project-b", after="before-b")
        steps.replace("project-b", run=echo(self, "own-project-b"))
        steps.replace("platform-a", tier="project")
        steps.remove("pre")
        return steps


def test_a_child_adds_replaces_removes_and_places_setup_dev_steps_by_phase(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert _setup_dev_ran(capsys, mock_ctx, ChildSpace()) == [
        "platform-a",
        "tools-anchor",
        "tools-a",
        "after-anchor",
        "project-a",
        "before-b",
        "own-project-b",
        "appended",
        "post",
    ]


@pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)
def test_a_sibling_space_places_setup_dev_steps_by_phase_whatever_the_base_order(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        space().setup_dev()

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("mise install")
        < err.index("uv python install")
        < err.index("git ls-files --others")
    )
    order = [
        "echo at-pre",
        "mise install",
        "echo at-tools",
        "echo before-clean",
        "git ls-files --others",
        UV_SYNC,
        "echo at-project",
        "echo at-post",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)


def test_setup_dev_syncs_managed_content_before_the_platform_and_tools_steps(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        ManagedPythonSpace().setup_dev(slow=1)

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("oxfmt.config.ts   would write")
        < err.index("brew update")
        < err.index("mise install")
        < err.index("git ls-files --others")
    )
    assert [path.name for path in project.iterdir()] == ["pyproject.toml"]


def test_setup_dev_runs_the_built_in_project_steps_in_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, standalone_bakefile(mock_ctx, True):
        PythonSpace().setup_dev(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert (
        err.index("git ls-files --others")
        < err.index("bakefile sync --frozen")
        < err.index(UV_SYNC)
    )


def test_setup_dev_clean_keeps_the_running_venv(mock_ctx: Context) -> None:
    with (
        mock_ctx,
        standalone_bakefile(mock_ctx, False),
        patch.object(clean, "remove_git_clean_candidates") as remove,
    ):
        PythonSpace().setup_dev(fast=2)

    assert remove.call_args.kwargs["keep_running_venv"] is True


@pytest.mark.parametrize("standalone", [True, False])
def test_the_pep723_bakefile_step_is_planned_only_for_a_bakefile_with_pep723_metadata(
    standalone: bool, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, standalone_bakefile(mock_ctx, standalone):
        PythonSpace().setup_dev(fast=2)
        PythonSpace().setup_dev(plan=True)

    captured = capsys.readouterr()
    assert ("bakefile sync" in strip_ansi(captured.err)) is standalone
    assert ("pep723-bakefile-sync" in captured.out) is standalone


def test_setup_dev_runs_the_platform_then_the_tools_steps(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        BaseSpace().setup_dev(slow=1)

    err = strip_ansi(capsys.readouterr().err)
    order = [
        "brew update",
        "brew cleanup",
        "brew install mise",
        "mise install",
        "git ls-files --others",
    ]
    assert [err.index(text) for text in order] == sorted(err.index(text) for text in order)


UNSUPPORTED_STARTS = [
    "pre",
    "open unsupported-platform",
    "Detected platform: linux",
    "platform-a",
    "platform-b",
    "at-platform",
    "close unsupported-platform",
    "tools-a",
]
# a dry-run row prints its start only, and the close row starts inside the dry run
UNSUPPORTED_ROWS = ["✓ pre", "! open unsupported-platform", "✓ tools-a"]
UNSUPPORTED_WARNING = (
    "Platform 'linux' is not officially supported, so the platform phase runs as a dry run."
)


def _started_rows(err: str) -> list[str]:
    start = f"{MARKS.start} "
    lines = strip_ansi(err).splitlines()
    return [line.removeprefix(start) for line in lines if line.startswith(start)]


def test_an_unsupported_platform_runs_the_platform_phase_dry_inside_open_and_close_rows(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.setup_dev(slow=1)

    # by phase, not by tier: at-platform is a project-tier step
    assert platform_space.seen == [
        ("pre", "linux", False),
        ("platform-a", "linux", True),
        ("platform-b", "linux", True),
        ("at-platform", "linux", True),
        ("tools-a", "linux", False),
    ]
    captured = capsys.readouterr()
    assert _started_rows(captured.err) == UNSUPPORTED_STARTS
    assert step_rows(captured.err) == UNSUPPORTED_ROWS
    # the warned open row unfolds, so its line shows
    assert strip_ansi(captured.err).splitlines().count("● Detected platform: linux") == 1
    warning, tally = real_ctx.summary.entries
    assert (warning.severity, plain_text(warning)) == ("warning", UNSUPPORTED_WARNING)
    assert plain_text(tally).startswith("setup-dev  5 passed  ")
    assert real_ctx.dry_run is False


@pytest.mark.parametrize("verbose", [False, True], ids=["folded", "verbose"])
def test_a_supported_platform_prints_no_platform_rows_line_or_warning(
    verbose: bool,
    platform_space: PlatformSpace,
    real_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        platform_space.setup_dev(slow=1, verbose=verbose)

    assert ("platform-a", "macos", False) in platform_space.seen
    captured = capsys.readouterr()
    assert "Detected platform" not in captured.out + captured.err
    assert step_rows(captured.err) == [
        "✓ pre",
        "✓ platform-a",
        "✓ platform-b",
        "✓ at-platform",
        "✓ tools-a",
    ]
    assert [entry.severity for entry in real_ctx.summary.entries] == ["success"]


def test_a_supported_platform_plans_no_platform_rows(
    platform_space: PlatformSpace, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "macos"):
        platform_space.setup_dev(plan=True, slow=1)

    assert "unsupported-platform" not in capsys.readouterr().out


def test_an_unsupported_platform_plans_its_open_and_close_rows(
    platform_space: PlatformSpace, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.setup_dev(plan=True, slow=1)

    out = strip_ansi(capsys.readouterr().out)
    order = [
        " pre ",
        "open unsupported-platform",
        " platform-a ",
        " at-platform ",
        "close unsupported-platform",
        " tools-a ",
    ]
    assert [out.index(text) for text in order] == sorted(out.index(text) for text in order)


def test_a_space_can_support_another_platform(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class LinuxSpace(PlatformSpace):
        def _get_supported_platforms(self) -> set[PlatformType]:
            return super()._get_supported_platforms() | {"linux"}

    PlatformSpace.seen = []
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        LinuxSpace().setup_dev(slow=1)

    assert ("platform-a", "linux", False) in PlatformSpace.seen
    assert "unsupported-platform" not in strip_ansi(capsys.readouterr().err)


def test_no_platform_rows_print_when_no_platform_step_is_selected(
    platform_space: PlatformSpace, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx, patch.object(bake_settings, "platform", "linux"):
        platform_space.setup_dev(tier=["tools"])

    assert step_rows(capsys.readouterr().err) == ["✓ tools-a"]
    assert [entry.severity for entry in real_ctx.summary.entries] == ["success"]


@pytest.mark.usefixtures("platform_space")
def test_the_platform_phase_is_skipped_when_its_platform_handling_fails_to_open(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class BrokenPlatformSpace(PlatformSpace):
        def _unsupported_platform(self) -> AbstractContextManager[None]:
            raise RuntimeError("no platform today")

    with (
        real_ctx,
        patch.object(bake_settings, "platform", "linux"),
        pytest.raises(typer.Exit) as exc_info,
    ):
        BrokenPlatformSpace().setup_dev(slow=1, fail_fast=False)

    assert exc_info.value.exit_code == 1
    assert [name for name, *_ in PlatformSpace.seen] == ["pre", "tools-a"]
    assert "RuntimeError: no platform today" in strip_ansi(capsys.readouterr().err)
    [tally] = real_ctx.summary.entries
    first, *rest = plain_text(tally).splitlines()
    assert first.startswith("setup-dev  2 passed, 1 failed, 3 skipped  ")
    assert rest == ["  ✗ open unsupported-platform (exit 1)"]


def test_a_parallel_step_waiting_for_a_machine_lock_says_so_while_it_waits(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    waiting_shown = threading.Event()

    class LockedSpace(BaseSpace):
        def _get_setup_dev_steps(self, **_: object) -> SetupDevSteps:
            tools = partial(SetupDevStep, lambda: None, tier="tools", at="tools", parallel=True)
            return setup_dev_steps({"rustup": tools(machine_lock="rustup"), "other": tools()})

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
    def _get_lint_steps(self, **_: object) -> LintSteps:
        return lint_steps({"check": LintStep(lambda: None, tier="fast", at="check")})

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {}


def test_setup_dev_then_check_setup_dev_ends_with_one_tally_per_stepped_command(
    real_ctx: Context,
) -> None:
    space = LintedSpace()
    with real_ctx, patch.object(bake_settings, "platform", "macos"):
        space.setup_dev()
        space.check_setup_dev(fast=1)

    tallies = [plain_text(entry).split("  ")[0] for entry in real_ctx.summary.entries]
    assert tallies == ["setup-dev", "lint"]


class ThreeLintTiersSpace(LintedSpace):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add_tier("slowest", after="slow")
            .add(
                {
                    "slow": LintStep(echo(self, "slow"), tier="slow", at="check"),
                    "slowest": LintStep(echo(self, "slowest"), tier="slowest", at="check"),
                }
            )
        )


def test_check_setup_dev_lints_every_tier(real_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with real_ctx:
        ThreeLintTiersSpace().check_setup_dev(fast=1)

    assert commands_ran(capsys.readouterr().err) == ["slow", "slowest"]


ALONE = (False, False, None)
PARALLEL = (True, False, None)
BREW = (False, False, "brew")
MISE = (False, False, "mise")
BASE_STEPS = {
    "apply-migrations": ("project", "pre", *MISE),
    "brew-update": ("platform", "platform", *BREW),
    "brew-upgrade": ("platform", "platform", False, True, "brew"),
    "brew-cleanup": ("platform", "platform", *BREW),
    "mise": ("platform", "platform", *BREW),
    "mise-tools": ("tools", "tools", *MISE),
    "clean": ("project", "project", *ALONE),
    "release-age": ("project", "project", *MISE),
    "install-dependencies": ("project", "project", *PARALLEL),
}
MANAGED_STEPS = {**BASE_STEPS, "managed-content-sync": ("project", "pre", *ALONE)}


@pytest.mark.parametrize(
    ("space", "expected"),
    [
        (BaseSpace, BASE_STEPS),
        (ManagedSpace, MANAGED_STEPS),
        (PythonSpace, {**BASE_STEPS, "uv-python-install": ("tools", "tools", *PARALLEL)}),
        (RustSpace, BASE_STEPS),
        (SubmodulesSpace, {**BASE_STEPS, "submodules-sync": ("tools", "tools", *PARALLEL)}),
        (NpmSpace, BASE_STEPS),
        (GitHubActionsSpace, BASE_STEPS),
        (PreCommitSpace, {**BASE_STEPS, "pre-commit-install": ("project", "project", *PARALLEL)}),
        (
            FnoxSpace,
            {
                **BASE_STEPS,
                "fnox-age-key": ("project", "project", False, False, "fnox"),
                "fnox-seed-secrets": ("project", "project", False, False, None),
            },
        ),
        (
            ConfiguredDvcSpace,
            {
                **MANAGED_STEPS,
                "pre-commit-install": ("project", "project", *PARALLEL),
                "dvc-remote": ("project", "project", *ALONE),
            },
        ),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_built_in_setup_dev_steps_match_the_audit(
    space: type[BaseSpace],
    expected: dict[str, tuple[SetupDevTier, str, bool, bool, str | None]],
    mock_ctx: Context,
) -> None:
    with mock_ctx:
        steps = space()._get_setup_dev_steps()

    assert {
        name: (step.tier, step.at, step.parallel, step.interactive, step.machine_lock)
        for name, step in steps.items()
    } == expected
    assert all(not step.after for step in steps.values())


SETUP_DEV_PLAN = [
    "TIERS ● project ● tools ● platform",
    "PHASE STEP TIER WAITS FOR LOCK SELECTED HELP",
    "pre apply-migrations project - mise yes Apply the pending Migrations",
    "managed-content-sync project - - yes Write the managed files from their templates",
    "platform brew-update platform - brew yes",
    "brew-upgrade platform - brew yes",
    "brew-cleanup platform - brew yes",
    "mise platform - brew yes",
    "tools mise-tools tools - mise yes",
    "┌ uv-python-install tools - - yes",
    "└ submodules-sync tools - - yes Check out the git submodules at their pinned commits",
    "project clean project - - yes Remove gitignored files but the default excludes",
    "release-age project - mise yes Add the release_age_days delay to each tool's config file",
    "┌ install-dependencies project - - yes Install the project's dependencies",
    "└ pre-commit-install project - - yes",
    "fnox-age-key project - fnox yes Create the age key fnox decrypts with",
    "fnox-seed-secrets project - - yes Check each seed secret is in env or saved",
    "dvc-remote project - - yes Configure and probe the dvc remote",
]

# on any other platform the platform phase runs inside the unsupported-platform context
SETUP_DEV_PLAN_UNSUPPORTED = [
    *SETUP_DEV_PLAN[:4],
    "platform open unsupported-platform Run the platform phase as a dry run",
    "brew-update platform - brew yes",
    *SETUP_DEV_PLAN[5:8],
    "close unsupported-platform",
    *SETUP_DEV_PLAN[8:],
]


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("macos", SETUP_DEV_PLAN), ("linux", SETUP_DEV_PLAN_UNSUPPORTED)],
    ids=["supported", "unsupported"],
)
def test_built_in_setup_dev_steps_run_in_the_audited_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture, platform: PlatformType, expected: list[str]
) -> None:
    class Everything(
        ConfiguredDvcSpace, FnoxSpace, SubmodulesSpace, RustSpace, PythonSpace, PreCommitSpace
    ):
        bake_manage_content = True

    with mock_ctx, patch.object(bake_settings, "platform", platform):
        Everything().setup_dev(plan=True, slow=1)

    lines = strip_ansi(capsys.readouterr().out).splitlines()
    assert [" ".join(line.split()) for line in lines if line] == expected


class DropsSetupDevPlatform(BaseSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        parent = super()._get_setup_dev_steps(**options)
        parent.remove(*(name for name, step in parent.items() if step.at == PLATFORM_PHASE))
        phases = [phase for phase in parent.phases if phase != PLATFORM_PHASE]
        return SetupDevSteps(
            parent, phases=phases, tiers=parent.tiers, default_tier=parent.default_tier
        )


class DropsUpdatePlatform(BaseSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        parent = super()._get_update_steps(**options)
        parent.remove(*(name for name, step in parent.items() if step.at == PLATFORM_PHASE))
        phases = [phase for phase in parent.phases if phase != PLATFORM_PHASE]
        return UpdateSteps(
            parent, phases=phases, tiers=parent.tiers, default_tier=parent.default_tier
        )


@pytest.mark.parametrize(
    ("space", "command"),
    [(DropsSetupDevPlatform, "setup-dev"), (DropsUpdatePlatform, "update")],
    ids=["setup-dev", "update"],
)
def test_a_child_rebuilding_without_the_platform_phase_fails_by_the_platform_context_name(
    real_ctx: Context, space: type[BaseSpace], command: str
) -> None:
    with patch.object(bake_settings, "platform", "linux"):
        result = invoke(space(), [command, "--plan"], real_ctx)

    assert result.exit_code == 2, result.output
    assert "Context 'unsupported-platform' spans 'platform', which is no phase." in strip_ansi(
        result.output
    )
