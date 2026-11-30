from bake.ui.look import UNICODE_MARKS
from bake.ui.run.display import BatchDisplay, Entry, EntryEnded, EntryStarted, EntryWrote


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

    assert len(line) == 50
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
