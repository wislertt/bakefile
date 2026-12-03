import io
from pathlib import Path

import pytest
from rich.console import Console

from bake.ui import console
from bake.ui.run.step import current_step, step
from bake.ui.summary import RunSummary, StepsResult, SummaryEntry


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
    steps = StepsResult(passed=["a"], warned=["d"], failed=[("b", 2)], skipped=["c"], seconds=1.5)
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
