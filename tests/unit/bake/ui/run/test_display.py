import pytest

from bake.ui.look import UNICODE_MARKS
from bake.ui.run.display import (
    ECHO_WIDTH,
    BatchDisplay,
    Entry,
    EntryEnded,
    EntryStarted,
    EntryWrote,
)


def display(*names: str, command: str = "bake update -ff") -> BatchDisplay:
    return BatchDisplay([Entry(name, command) for name in names], marks=UNICODE_MARKS)


def frame(d: BatchDisplay, *, width: int = 80, height: int = 24, now: float = 2.0) -> list[str]:
    return [line.plain for line in d.frame(width, height, now)]


def test_running_entry_shows_spinner_name_command_and_elapsed_time() -> None:
    d = display("simple", "python-package")
    d.apply(EntryStarted(1, at=0.5))

    (line,) = frame(d, now=2.6)

    assert line[0] in UNICODE_MARKS.spinner
    assert line.startswith(f"{line[0]} python-package  $ bake update -ff")
    assert line.endswith(" 2.1s")


def test_the_spinner_is_blue() -> None:
    d = display("simple")
    d.apply(EntryStarted(0, at=0.0))

    (line,) = d.frame(80, 24, 1.0)

    assert (line.spans[0].start, line.spans[0].end, line.spans[0].style) == (0, 1, "blue")


def test_running_entry_shows_last_output_line_in_place_of_its_command() -> None:
    d = display("simple")
    d.apply(EntryStarted(0, at=0.0))
    d.apply(EntryWrote(0, "Resolving dependencies"))
    d.apply(EntryWrote(0, "\x1b[32mResolved 42 packages\x1b[0m"))
    d.apply(EntryWrote(0, "Downloading 10%\rDownloading 90%"))

    (line,) = frame(d)

    assert "Downloading 90%" in line
    assert "Resolved" not in line
    assert "$ bake update -ff" not in line
    assert "\x1b" not in line


def test_blank_output_line_keeps_the_last_visible_one() -> None:
    d = display("simple")
    d.apply(EntryStarted(0, at=0.0))
    d.apply(EntryWrote(0, "Resolved 42 packages"))
    d.apply(EntryWrote(0, ""))

    (line,) = frame(d)

    assert "Resolved 42 packages" in line


def test_line_wider_than_the_terminal_is_cut_with_an_ellipsis() -> None:
    d = display("simple", "python-package")
    d.apply(EntryStarted(0, at=0.0))
    d.apply(EntryWrote(0, "lorem ipsum dolor sit amet " * 10))

    (line,) = frame(d, width=50, now=1.0)

    assert len(line) == 50 - ECHO_WIDTH
    assert line.startswith(f"{line[0]} simple          lorem ipsum")
    assert "… " in line
    assert line.endswith(" 1.0s")


def test_live_line_never_grows_past_one_hundred_columns() -> None:
    d = display("simple")
    d.apply(EntryStarted(0, at=0.0))
    d.apply(EntryWrote(0, "x" * 300))

    (line,) = frame(d, width=300)

    assert len(line) == 100


def test_finished_and_unstarted_entries_are_not_in_the_frame() -> None:
    d = display("simple", "docs", "python-package")
    d.apply(EntryStarted(0, at=0.0))
    d.apply(EntryStarted(1, at=0.0))
    d.apply(EntryEnded(0, 0, at=1.0))

    lines = frame(d)

    assert [line.split()[1] for line in lines] == ["docs"]


def _kept() -> BatchDisplay:
    entries = [Entry(name, f"get {name}") for name in ("ONE", "TWO", "THREE")]
    d = BatchDisplay(entries, keep_ended=True, marks=UNICODE_MARKS)
    for index in range(3):
        d.apply(EntryStarted(index, at=0.0))
    d.apply(EntryEnded(0, 0, at=1.0, note="fetched"))
    d.apply(EntryEnded(1, 1, at=1.5, note="failed"))
    return d


def test_a_kept_entry_shows_its_dim_note_and_a_stopped_time() -> None:
    lines = frame(_kept(), now=9.0)

    assert [line.split() for line in lines[:2]] == [
        ["✓", "ONE", "fetched", "1.0s"],
        ["✗", "TWO", "failed", "1.5s"],
    ]
    assert lines[2].endswith("9.0s")
    note = next(s for s in _kept().frame(80, 24, 9.0)[0].spans if s.style == "dim" and s.start > 2)
    assert _kept().frame(80, 24, 9.0)[0].plain[note.start : note.end] == "fetched"


@pytest.mark.parametrize(("height", "names"), [(3, ["TWO", "THREE"]), (2, ["THREE"])])
def test_on_a_short_terminal_a_running_entry_goes_before_an_ended_one(
    height: int, names: list[str]
) -> None:
    assert [line.split()[1] for line in frame(_kept(), height=height)] == names


def test_no_frame_when_nothing_runs() -> None:
    assert frame(display("simple")) == []


def test_more_running_entries_than_rows_end_in_a_count_of_the_rest() -> None:
    names = [f"ex-{i:02d}" for i in range(8)]
    d = display(*names)
    for i in range(len(names)):
        d.apply(EntryStarted(i, at=0.0))

    lines = frame(d, height=6)

    assert [line.split()[1] for line in lines[:4]] == names[:4]
    assert lines[4] == "  … 4 more running"
    assert len(lines) == 5


def test_output_began_names_the_entry_without_its_command() -> None:
    d = display("examples/a", "b")

    assert [line.plain for line in d.output_began(1)] == ["● b"]


class TestWindow:
    def _running(self, command: str | None = "bake build", *, window: int = 3) -> BatchDisplay:
        d = BatchDisplay([Entry("app", command)], window=window, marks=UNICODE_MARKS)
        d.apply(EntryStarted(0, at=0.0))
        return d

    def test_live_line_keeps_the_command_and_the_last_lines_show_under_a_gutter(self) -> None:
        d = self._running()
        for i in range(5):
            d.apply(EntryWrote(0, f"step {i}"))

        live, *window = frame(d)

        assert live.startswith(f"{live[0]} app  $ bake build")
        assert window == ["  │ step 2", "  │ step 3", "  │ step 4"]

    def test_live_line_without_a_command_shows_the_name_alone(self) -> None:
        d = self._running(None)
        d.apply(EntryWrote(0, "step"))

        live, *_ = frame(d)

        assert live[2:].split() == ["app", "2.0s"]

    def test_window_lines_are_dimmed(self) -> None:
        d = self._running()
        d.apply(EntryWrote(0, "step"))

        _, line = d.frame(80, 24, 2.0)

        assert all(span.style == "dim" for span in line.spans)

    def test_progress_line_shows_its_last_state_without_ansi(self) -> None:
        d = self._running()
        d.apply(EntryWrote(0, "\x1b[32mDownloading 10%\rDownloading 90%\x1b[0m"))

        assert frame(d)[1:] == ["  │ Downloading 90%"]

    def test_long_line_is_cut_with_an_ellipsis_not_wrapped(self) -> None:
        d = self._running()
        d.apply(EntryWrote(0, "x" * 200))

        _, line = frame(d, width=40)

        assert len(line) == 40 - ECHO_WIDTH
        assert line.endswith(UNICODE_MARKS.ellipsis)

    @pytest.mark.parametrize(("height", "rows"), [(24, 3), (4, 2), (2, 0)])
    def test_short_terminal_shows_fewer_rows(self, height: int, rows: int) -> None:
        d = self._running()
        for i in range(5):
            d.apply(EntryWrote(0, f"step {i}"))

        assert len(frame(d, height=height)) == 1 + rows

    def test_no_window_until_the_entry_writes(self) -> None:
        assert len(frame(self._running())) == 1

    def test_window_zero_keeps_the_last_line_in_place_of_the_command(self) -> None:
        d = self._running(window=0)
        d.apply(EntryWrote(0, "step"))

        (live,) = frame(d)

        assert "  step" in live
        assert "$ bake build" not in live

    def _several(self, count: int) -> BatchDisplay:
        d = BatchDisplay(
            [Entry(f"ex-{i}", None) for i in range(count)], window=3, marks=UNICODE_MARKS
        )
        for i in range(count):
            d.apply(EntryStarted(i, at=0.0))
            for line in range(5):
                d.apply(EntryWrote(i, f"ex-{i} line {line}"))
        return d

    @pytest.mark.parametrize(("height", "rows"), [(24, 3), (8, 2), (5, 1)])
    def test_running_entries_share_the_screen_so_each_shows_fewer_lines(
        self, height: int, rows: int
    ) -> None:
        lines = frame(self._several(2), height=height)

        assert len(lines) == 2 * (1 + rows)
        assert lines[1 : 1 + rows] == [f"  │ ex-0 line {line}" for line in range(5 - rows, 5)]

    def test_entries_with_no_room_for_lines_show_the_last_one_on_their_row(self) -> None:
        lines = frame(self._several(3), height=4)

        assert len(lines) == 3
        assert all(line.split()[2:4] == [line.split()[1], "line"] for line in lines)


@pytest.mark.parametrize(
    ("code", "skipped", "expected", "colour"),
    [
        (0, 1, "✓ 1 passed, 1 skipped  2.4s", "green"),
        (3, 0, "✗ 0 passed, 1 failed  2.4s", "red"),
    ],
)
def test_the_total_colours_its_mark_and_leaves_the_counts_plain(
    code: int, skipped: int, expected: str, colour: str
) -> None:
    d = display("simple")
    d.apply(EntryStarted(0, at=0.0))
    d.apply(EntryEnded(0, code, at=2.4))

    total = d.summary(2.4, skipped=skipped)[1]

    assert total.plain == expected
    assert [(span.start, span.style) for span in total.spans] == [
        (0, colour),
        (expected.index("  2.4s"), "dim"),
    ]


def test_a_group_name_from_outside_stays_on_its_own_line() -> None:
    d = BatchDisplay([Entry("a\n::error::50%", "true")], group=True)
    d.apply(EntryStarted(0, 0.0))
    d.apply(EntryWrote(0, "::warning::from the tool"))

    lines = [line.plain for line in d.apply(EntryEnded(0, 1, 1.0))]

    assert lines[:3] == ["::group::a%0A::error::50%25", "::warning::from the tool", "::endgroup::"]
