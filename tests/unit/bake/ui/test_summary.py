import io
from pathlib import Path

import pytest
from rich.console import Console
from rich.markup import escape

from bake.steps.runner import tally_message
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run.step import current_step, step
from bake.ui.summary import RunSummary, StepsResult, SummaryEntry
from bake.utils.settings import bake_settings


def test_each_severity_adds_one_entry_in_the_order_added() -> None:
    summary = RunSummary()

    summary.warning("held back")
    summary.success("published")
    summary.info("[docs] at dist/", markup=False)
    summary.error("failed")

    assert summary.entries == (
        SummaryEntry("warning", "held back"),
        SummaryEntry("success", "published"),
        SummaryEntry("info", "[docs] at dist/", markup=False),
        SummaryEntry("error", "failed"),
    )


@pytest.mark.parametrize(
    ("steps", "severity"),
    [
        (StepsResult(passed=["a"]), "success"),
        (StepsResult(passed=["a"], skipped=["b"]), "success"),
        (StepsResult(passed=["a"], warned=["b"]), "warning"),
        (StepsResult(warned=["a"], failed=[("b", 2)]), "error"),
        (StepsResult(passed=["a"], interrupted=True), "error"),
    ],
    ids=["passed", "skipped", "warned", "failed", "interrupted"],
)
def test_a_tally_takes_its_severity_from_its_steps(steps: StepsResult, severity: str) -> None:
    summary = RunSummary()

    summary.tally("steps", steps)

    [entry] = summary.entries
    assert (entry.severity, entry.steps) == (severity, steps)


def test_a_written_summary_is_absorbed_as_entries_and_step_results(tmp_path: Path) -> None:
    steps = StepsResult(
        passed=["a"], warned=["d"], failed=[("b", 2)], skipped=["c"], seconds=1.5, not_run=["e"]
    )
    child = RunSummary()
    child.warning("held [bold]back[/bold]", markup=False)
    child.tally("child  1 passed, 1 failed, 1 skipped", steps)
    child.write(tmp_path / "run-summary.json")
    parent = RunSummary()
    parent.info("from the parent")

    results = parent.absorb(tmp_path / "run-summary.json")

    assert results == [steps]
    # the tally is left for the parent to word, so only the plain entries come across
    assert parent.entries == (
        SummaryEntry("info", "from the parent"),
        SummaryEntry("warning", "held [bold]back[/bold]", markup=False),
    )


@pytest.mark.parametrize(
    "content",
    [None, "", '{"entries": [', '{"entries": []}', '{"entries": [{}], "step_results": []}'],
    ids=["no file", "empty", "cut", "no step results", "entry without fields"],
)
def test_a_summary_file_that_cannot_be_read_is_absorbed_as_nothing(
    content: str | None, tmp_path: Path
) -> None:
    path = tmp_path / "run-summary.json"
    if content is not None:
        path.write_text(content)
    summary = RunSummary()
    summary.info("kept")

    assert summary.absorb(path) is None
    assert summary.entries == (SummaryEntry("info", "kept"),)


def test_an_empty_summary_prints_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    RunSummary().print()

    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "")


def test_a_warning_added_inside_a_step_marks_that_step_warned() -> None:
    summary = RunSummary()

    with step("Build"):
        summary.warning("held back")
        row = current_step()

    assert row is not None
    assert row.status == "warned"


@pytest.mark.parametrize(
    ("absorbed", "status"),
    [("warning", "warned"), ("error", "passed"), ("info", "passed")],
)
def test_an_entry_absorbed_inside_a_step_marks_that_step_as_adding_it_would(
    absorbed: str, status: str, tmp_path: Path
) -> None:
    child = RunSummary()
    getattr(child, absorbed)("from svc/a")
    path = tmp_path / "run-summary.json"
    child.write(path)
    summary = RunSummary()

    with step("Build"):
        summary.absorb(path, source="svc/a")
        row = current_step()

    assert row is not None
    assert row.status == status


def test_a_long_detail_line_wraps_under_the_indent_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buf = io.StringIO()
    terminal = Console(
        file=buf, force_terminal=True, force_interactive=True, no_color=True, width=24
    )
    monkeypatch.setattr(console, "err", terminal)
    summary = RunSummary()
    summary.warning("first line\n" + " ".join(["word"] * 8), markup=False)

    summary.print()

    detail = buf.getvalue().splitlines()[2:]
    assert len(detail) > 1
    assert all(line.startswith("  word") for line in detail)


def _console(monkeypatch: pytest.MonkeyPatch, *, interactive: bool, **kwargs) -> io.StringIO:
    buf = io.StringIO()
    # legacy_windows: rich would keep the last column free, so a Windows line ends one short
    err = Console(
        file=buf,
        force_terminal=True,
        force_interactive=interactive,
        width=40,
        legacy_windows=False,
        **kwargs,
    )
    monkeypatch.setattr(console, "err", err)
    return buf


def _tallied(steps: StepsResult) -> RunSummary:
    summary = RunSummary()
    summary.info("before")
    summary.warning(
        "upgrade failed\nsee the docs", markup=False, output=("error: why",), under="mise-upgrade"
    )
    summary.tally("update  1 warned", steps)
    return summary


def test_a_warning_given_a_step_prints_under_the_tally_that_counts_the_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    summary = _tallied(StepsResult(warned=["mise-upgrade"]))
    buf = _console(monkeypatch, interactive=False, no_color=True)

    summary.print()

    assert strip_ansi(buf.getvalue()).splitlines() == [
        "",
        f"{MARKS.start} before",
        f"{MARKS.warn} update  1 warned",
        f"  {MARKS.warn} mise-upgrade: upgrade failed",
        "    see the docs",
        f"    {MARKS.gutter} error: why",
    ]


def test_a_warning_given_a_step_no_tally_counts_stays_where_it_was_added(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    summary = _tallied(StepsResult(passed=["other"]))
    buf = _console(monkeypatch, interactive=False, no_color=True)

    summary.print()

    assert strip_ansi(buf.getvalue()).splitlines()[2:4] == [
        f"{MARKS.warn} upgrade failed",
        "  see the docs",
    ]


def test_a_warning_inside_a_step_is_not_moved_unless_the_caller_says_where(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    summary = RunSummary()
    with step("lint"):
        summary.warning("held back")
    summary.tally("lint  1 warned", StepsResult(warned=["lint"]))
    buf = _console(monkeypatch, interactive=False, no_color=True)

    summary.print()

    assert summary.entries[0].under is None
    assert strip_ansi(buf.getvalue()).splitlines()[1:] == [
        f"{MARKS.warn} held back",
        f"{MARKS.warn} lint  1 warned",
    ]


def test_warning_output_prints_dimmed_in_its_own_colours(monkeypatch: pytest.MonkeyPatch) -> None:
    buf = _console(monkeypatch, interactive=False, color_system="standard", no_color=False)
    summary = RunSummary()
    summary.warning("failed", output=("\x1b[31mred error\x1b[0m",))

    summary.print()

    assert f"  \x1b[2m{MARKS.gutter} \x1b[0m\x1b[2;31mred error\x1b[0m\n" in buf.getvalue()


def test_a_warned_tally_colours_its_mark_only(monkeypatch: pytest.MonkeyPatch) -> None:
    buf = _console(monkeypatch, interactive=False, color_system="standard", no_color=False)
    summary = RunSummary()
    summary.tally("[bold]lint[/bold]  1 warned", StepsResult(warned=["ty"]))

    summary.print()

    line = buf.getvalue().splitlines()[1]
    assert line == f"\x1b[1;33m{MARKS.warn}\x1b[0m \x1b[1mlint\x1b[0m  1 warned"


def test_output_in_a_tally_keeps_an_emoji_shortcode_as_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buf = _console(monkeypatch, interactive=True, no_color=True)
    steps = StepsResult(failed=[("kid", 5)], failed_output={"kid": ["plain :smile:"]})
    summary = RunSummary()
    summary.tally(tally_message("lint", steps), steps)

    summary.print()

    assert strip_ansi(buf.getvalue()).splitlines()[-1].endswith(f"{MARKS.gutter} plain :smile:")


@pytest.mark.parametrize("interactive", [True, False], ids=["terminal", "log"])
def test_a_long_output_line_ends_at_the_edge_of_a_terminal_and_stays_whole_in_a_log(
    interactive: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    buf = _console(monkeypatch, interactive=interactive, no_color=True)
    long = " ".join(["word"] * 20)
    summary = RunSummary()
    summary.warning("failed", output=(long,))

    summary.print()

    [line] = strip_ansi(buf.getvalue()).splitlines()[2:]
    if interactive:
        assert len(line) == 40
        assert line.endswith(MARKS.ellipsis)
    else:
        assert line == f"  {MARKS.gutter} {long}"


def test_a_long_nested_warning_wraps_under_its_step_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buf = _console(monkeypatch, interactive=True, no_color=True)
    summary = RunSummary()
    summary.warning(" ".join(["word"] * 12), markup=False, under="mise-upgrade")
    summary.tally("update  1 warned", StepsResult(warned=["mise-upgrade"]))

    summary.print()

    head, *tail = strip_ansi(buf.getvalue()).splitlines()[2:]
    assert head.startswith(f"  {MARKS.warn} mise-upgrade: word")
    assert tail
    assert all(line.startswith("    word") and len(line) <= 40 for line in tail)


def test_a_nested_warning_in_github_actions_is_an_annotation_that_names_its_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    summary = _tallied(StepsResult(warned=["mise-upgrade"]))
    buf = _console(monkeypatch, interactive=False, no_color=True)
    monkeypatch.setattr(bake_settings, "github_actions", True)

    summary.print()

    assert "::warning::mise-upgrade: upgrade failed" in buf.getvalue().splitlines()


def test_a_written_summary_keeps_the_step_and_output_of_its_entries(tmp_path: Path) -> None:
    child = _tallied(StepsResult(warned=["mise-upgrade"]))
    child.write(tmp_path / "run-summary.json")
    parent = RunSummary()

    parent.absorb(tmp_path / "run-summary.json")

    [_, warning] = parent.entries
    assert (warning.under, warning.output) == ("mise-upgrade", ("error: why",))


def _absorbed_from(tmp_path: Path, source: str) -> RunSummary:
    child = RunSummary()
    child.warning("lock is [bold]stale[/bold]")
    child.warning("2 issues\nrun bake lint", markup=False, under="ty")
    child.tally("lint  1 warned", StepsResult(passed=["ruff"], warned=["ty"]))
    child.write(tmp_path / "run-summary.json")
    parent = RunSummary()
    [steps] = parent.absorb(tmp_path / "run-summary.json", source=source) or []
    parent.tally(f"{escape(source)}: lint  1 warned", steps.qualified(source))
    return parent


def test_entries_absorbed_from_a_source_print_named_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = _absorbed_from(tmp_path, "svc/a")
    buf = _console(monkeypatch, interactive=False, no_color=True)

    parent.print()

    assert strip_ansi(buf.getvalue()).splitlines() == [
        "",
        f"{MARKS.warn} svc/a: lock is stale",
        f"{MARKS.warn} svc/a: lint  1 warned",
        f"  {MARKS.warn} svc/a: ty: 2 issues",
        "    run bake lint",
    ]


def test_entries_absorbed_from_a_source_are_annotations_that_name_it_in_github_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = _absorbed_from(tmp_path, "svc/[a]")
    buf = _console(monkeypatch, interactive=False, no_color=True)
    monkeypatch.setattr(bake_settings, "github_actions", True)

    parent.print()

    lines = strip_ansi(buf.getvalue()).splitlines()
    assert "::warning::svc/[a]: lock is stale" in lines
    assert "::warning::svc/[a]: ty: 2 issues" in lines


@pytest.mark.parametrize("github_actions", [False, True], ids=["log", "github-actions"])
def test_entries_absorbed_without_their_tallies_name_the_source_and_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, github_actions: bool
) -> None:
    child = RunSummary()
    child.warning("2 issues\nrun bake lint", markup=False, under="ty")
    child.tally("lint  1 warned", StepsResult(warned=["ty"]))
    child.write(tmp_path / "run-summary.json")
    parent = RunSummary()
    parent.absorb(tmp_path / "run-summary.json", source="svc/[a]", keep_under=False)
    buf = _console(monkeypatch, interactive=False, no_color=True)
    monkeypatch.setattr(bake_settings, "github_actions", github_actions)

    parent.print()

    first = "::warning::" if github_actions else f"{MARKS.warn} "
    assert strip_ansi(buf.getvalue()).splitlines()[1:3] == [
        f"{first}svc/[a]: ty: 2 issues",
        "  run bake lint",
    ]


def test_step_results_qualified_by_a_source_name_each_step_after_it() -> None:
    steps = StepsResult(
        passed=["a"], warned=["b"], failed=[("c", 2)], skipped=["d"], seconds=1.5, not_run=["e"]
    )

    assert steps.qualified("x") == StepsResult(
        passed=["x: a"],
        warned=["x: b"],
        failed=[("x: c", 2)],
        skipped=["x: d"],
        seconds=1.5,
        not_run=["x: e"],
    )


@pytest.mark.parametrize("nested", [True, False])
def test_no_line_of_an_entry_from_outside_is_a_live_command(
    nested: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", True)
    monkeypatch.setattr(bake_settings, "bake_nested", nested)
    summary = RunSummary()
    summary.warning("a\n::error::x", markup=False, output=("b\n::error::y",), under="c\n::error::z")
    summary.tally("1 warned", StepsResult(warned=["c\n::error::z"]))
    summary.warning("d\n::error::w", markup=False)

    summary.print()

    err = capsys.readouterr().err
    live = [line for line in err.splitlines() if line.lstrip().startswith("::")]
    own = ["::warning::1 warned", "::warning::c%0A::error::z: a", "::warning::d"]
    assert live == ([] if nested else own)
    assert all(f"::error::{end}" in err for end in "wxyz")
