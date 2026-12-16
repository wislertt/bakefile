from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.managed_content.engine import LockEntry, Plan, Template, load_templates, plan_sync

PATH = "conf.yml"
HEADER = "# managed by bakefile; run `bake mc view <path>` to see what you may edit\n"

TEMPLATE = "top: 1\n{% editable extra %}\na: 1\n{% endeditable %}\nend: 1\n"
TWO_BLOCKS_UNDER_A_MARKER = (
    "top: 1\n{% editable extra %}\na: 1\n{% endeditable %}\n"
    "# (editable)\n{% editable more %}\nb: 1\n{% endeditable %}\nend: 1\n"
)


def _template(managed_file: ManagedFile) -> Template:
    return load_templates({PATH: managed_file}, {})[PATH]


def _sync(
    tmp_path: Path,
    managed_file: ManagedFile,
    hand_text: str,
    *,
    force: bool,
    lock: dict[str, LockEntry] | None = None,
):
    (tmp_path / PATH).write_text(hand_text, encoding="utf-8")
    return plan_sync(tmp_path, {PATH: _template(managed_file)}, lock or {}, force=force)


def test_take_over_hand_file_into_a_missing_block_fails():
    with pytest.raises(ManagedContentError, match="there is no editable block 'missing'"):
        ManagedFile.from_text(TEMPLATE).take_over_hand_file(into="missing")


def test_take_over_hand_file_until_without_into_fails():
    with pytest.raises(ManagedContentError, match="takeover `until` needs an editable block"):
        ManagedFile.from_text(TEMPLATE).take_over_hand_file(until="end: 1")


def test_move_block_into_a_missing_block_fails():
    with pytest.raises(ManagedContentError, match="there is no editable block 'missing'"):
        ManagedFile.from_text(TEMPLATE).move_block("old", into="missing")


def test_template_with_until_but_no_takeover_block_fails():
    template = replace(_template(ManagedFile.from_text(TEMPLATE)), takeover_until="end: 1")

    with pytest.raises(ManagedContentError, match="takeover `until` needs `into`"):
        template.check_takeover()


def test_takeover_until_a_line_that_is_not_fixed_after_the_block_fails():
    managed_file = ManagedFile.from_text(TEMPLATE).take_over_hand_file(into="extra", until="top: 1")

    with pytest.raises(ManagedContentError, match="'top: 1' is not a fixed line after"):
        _template(managed_file)


@pytest.mark.parametrize(
    "source",
    [
        "top: 1\n# (editable)\n{% editable extra %}\na: 1\n{% endeditable %}\nend: 1\n",
        "top: 1\n\n# (editable)\n{% editable extra %}\na: 1\n{% endeditable %}\nend: 1\n",
        "top: 1\n# (editable)\n\n{% editable extra %}\na: 1\n{% endeditable %}\nend: 1\n",
    ],
    ids=["marker_alone", "blank_line_above", "blank_line_below"],
)
def test_hand_takeover_reads_a_hand_file_without_the_marker_lines(tmp_path: Path, source: str):
    managed_file = ManagedFile.from_text(source).take_over_hand_file()

    plan = _sync(tmp_path, managed_file, "top: 1\nb: 2\nend: 1\n", force=False)

    assert plan.errors == []
    assert plan.notes == [f"{PATH}: taken over, its editable blocks kept"]
    assert plan.lock[PATH].editable == {"extra": "b: 2\n"}


def test_forced_takeover_of_a_locked_file_keeps_blocks_it_can_read(tmp_path: Path):
    managed_file = ManagedFile.from_text(TEMPLATE).take_over_hand_file(into="extra")
    lock = {PATH: LockEntry(template="repo", hash="sha256:stale")}

    plan = _sync(tmp_path, managed_file, "top: 1\nb: 2\nend: 1\n", force=True, lock=lock)

    assert plan.notes == [f"{PATH}: taken over, its editable blocks kept"]
    assert plan.writes[PATH] == HEADER + "top: 1\nb: 2\nend: 1\n"


def test_forced_takeover_into_a_block_followed_only_by_a_marker_keeps_the_rest(tmp_path: Path):
    managed_file = ManagedFile.from_text(TWO_BLOCKS_UNDER_A_MARKER).take_over_hand_file(
        into="extra"
    )

    plan = _sync(tmp_path, managed_file, "top: 1\nmine: 1\nalso: 1\n", force=True)

    assert plan.notes == [f"{PATH}: taken over, its text kept in editable block 'extra'"]
    assert plan.lock[PATH].editable == {"extra": "mine: 1\nalso: 1\n"}


V1 = (
    "name: one\n# own jobs\n{% editable jobs %}\n{% endeditable %}\n"
    "version: {% editable version %}1.0{% endeditable %}\nend: 1\n"
)
V1_WRITTEN = HEADER + "name: one\n# own jobs\nversion: 1.0\nend: 1\n"
V2 = V1.replace("name: one\n", "name: one\nadded: 1\n")
FROM_LOCK = f"{PATH}: editable blocks 'jobs', 'version' written from bake.lock"


def _locked(tmp_path: Path, source: str, written: str) -> dict[str, LockEntry]:
    plan = _sync(tmp_path, ManagedFile.from_text(source), written, force=False)
    assert plan.errors == []
    assert plan.writes == {}
    return plan.lock


def _sync_locked(
    tmp_path: Path, locked: str, current: str, *, old: str = V1, new: str = V1, force: bool = False
) -> Plan:
    lock = _locked(tmp_path, old, locked)
    return _sync(tmp_path, ManagedFile.from_text(new), current, force=force, lock=lock)


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize(
    ("locked", "edited"),
    [
        pytest.param("# own jobs\na: 1\nb: 1\n", "# own jobs\nb: 1\n", id="part_deleted"),
        pytest.param("# own jobs\na: 1\n", "# own jobs\n", id="emptied"),
        pytest.param("# own jobs\n", "# own jobs\na: 1\n", id="first_edit"),
    ],
)
def test_block_edit_not_in_the_lock_survives_a_template_change(
    tmp_path: Path, locked: str, edited: str, force: bool
):
    current = V1_WRITTEN.replace("# own jobs\n", edited)

    plan = _sync_locked(
        tmp_path, V1_WRITTEN.replace("# own jobs\n", locked), current, new=V2, force=force
    )

    assert plan.errors == []
    assert plan.notes == []
    assert plan.writes[PATH] == current.replace("name: one\n", "name: one\nadded: 1\n")


def test_block_edit_survives_while_an_untouched_block_takes_its_new_default(tmp_path: Path):
    locked = V1_WRITTEN.replace("# own jobs\n", "# own jobs\na: 1\n")
    current = locked.replace("a: 1", "a: 2")

    plan = _sync_locked(tmp_path, locked, current, new=V2.replace("1.0", "2.0"))

    assert plan.errors == []
    assert plan.writes[PATH] == current.replace("1.0", "2.0").replace(
        "name: one\n", "name: one\nadded: 1\n"
    )
    assert plan.lock[PATH].editable == {"jobs": "a: 2\n"}


@pytest.mark.parametrize(
    ("old", "new", "locked", "current"),
    [
        pytest.param(
            V1,
            V2,
            "name: one\n# own jobs\na: 1\nversion: 1.0\nend: 1\n",
            "name: mine\n# own jobs\nversion: 1.0\nend: 1\n",
            id="edit_outside_a_block_too",
        ),
        pytest.param(
            V1.replace("# own jobs\n", "# own jobs\nbake: 1\n"),
            V2,
            "name: one\n# own jobs\nbake: 1\na: 1\nversion: 1.0\nend: 1\n",
            "name: one\n# own jobs\nbake: 1\na: 2\nversion: 1.0\nend: 1\n",
            id="fixed_line_beside_the_block_left_the_template",
        ),
    ],
)
def test_block_edit_the_lock_cannot_prove_is_refused_and_force_takes_the_lock(
    tmp_path: Path, old: str, new: str, locked: str, current: str
):
    refused = _sync_locked(tmp_path, HEADER + locked, HEADER + current, old=old, new=new)
    forced = _sync_locked(tmp_path, HEADER + locked, HEADER + current, old=old, new=new, force=True)

    assert "bake mc sync --force" in refused.errors[0]
    assert refused.writes == {}
    assert forced.lock[PATH].editable == {"jobs": "a: 1\n"}
    assert forced.notes[0].startswith(FROM_LOCK)


@pytest.mark.parametrize("header", [HEADER, ""], ids=["with_header", "without_header"])
def test_force_overwrites_an_edit_outside_the_blocks_and_keeps_block_edits(
    tmp_path: Path, header: str
):
    body = "name: {}\n# own jobs\na: 1\nversion: 1.5\nend: 1\n"

    plan = _sync_locked(tmp_path, V1_WRITTEN, header + body.format("mine"), force=True)

    assert plan.errors == []
    assert plan.notes == []
    assert plan.writes[PATH] == HEADER + body.format("one")
    assert plan.lock[PATH].editable == {"jobs": "a: 1\n", "version": "1.5"}


@pytest.mark.parametrize(
    ("current", "from_lock", "kept"),
    [
        pytest.param(
            "name: one\n# mine\nb: 1\nversion: 1.5\nend: 1\n",
            "editable block 'jobs' ",
            {"jobs": "a: 1\n", "version": "1.5"},
            id="line_above_a_block_edited",
        ),
        pytest.param(
            "name: one\n# own jobs\nb: 1\nversions: 1.5\nend: 1\n",
            "editable blocks 'jobs', 'version' ",
            {"jobs": "a: 1\n"},
            id="line_below_a_block_edited",
        ),
        pytest.param(
            "name: two\n# own jobs\nb: 1\n# own jobs\nversion: 1.5\nend: 1\n",
            "editable block 'jobs' ",
            {"jobs": "a: 1\n", "version": "1.5"},
            id="line_above_a_block_repeated",
        ),
        pytest.param(
            "version: 1.5\nname: one\n# own jobs\nb: 1\nend: 1\n",
            "editable block 'jobs' ",
            {"jobs": "a: 1\n", "version": "1.5"},
            id="line_below_a_block_moved_above_it",
        ),
    ],
)
def test_force_takes_a_block_it_cannot_place_from_the_lock_with_a_note(
    tmp_path: Path, current: str, from_lock: str, kept: dict[str, str]
):
    locked = V1_WRITTEN.replace("# own jobs\n", "# own jobs\na: 1\n")

    plan = _sync_locked(tmp_path, locked, HEADER + current, force=True)

    assert plan.notes[0].startswith(f"{PATH}: {from_lock}written from bake.lock")
    assert plan.lock[PATH].editable == kept


def test_force_takes_every_block_from_the_lock_when_they_overlap_in_the_file(tmp_path: Path):
    source = (
        "# one\n{% editable a %}\n{% endeditable %}\n# one ends\n"
        "# two\n{% editable b %}\n{% endeditable %}\n# two ends\n"
    )
    moved = "# one\n# two\nx: 1\n# two ends\n# one ends\n"

    plan = _sync_locked(
        tmp_path,
        HEADER + "# one\n# one ends\n# two\n# two ends\n",
        HEADER + moved,
        old=source,
        new=source,
        force=True,
    )

    assert plan.lock[PATH].editable == {}
    assert plan.notes[0].startswith(f"{PATH}: editable blocks 'a', 'b' written from bake.lock")


def test_force_places_blocks_under_a_repeated_line_by_the_lines_around_it(tmp_path: Path):
    source = (
        "top: 1\none:\n  with:\n{% editable a %}\n{% endeditable %}\n  end: 1\n"
        "two:\n  with:\n{% editable b %}\n{% endeditable %}\n  end: 1\n"
    )
    text = "top: {}\none:\n  with:\n{}  end: 1\ntwo:\n  with:\n{}  end: 1\n"

    plan = _sync_locked(
        tmp_path,
        HEADER + text.format(1, "", ""),
        HEADER + text.format(2, "    x: 1\n", "    y: 1\n"),
        old=source,
        new=source,
        force=True,
    )

    assert plan.notes == []
    assert plan.writes[PATH] == HEADER + text.format(1, "    x: 1\n", "    y: 1\n")


def test_force_takes_two_inline_blocks_on_one_line_from_the_lock(tmp_path: Path):
    source = "top: 1\nv: {% editable a %}1{% endeditable %}-{% editable b %}2{% endeditable %}\n"

    plan = _sync_locked(
        tmp_path,
        HEADER + "top: 1\nv: 1-2\n",
        HEADER + "top: 2\nv: 3-4\n",
        old=source,
        new=source,
        force=True,
    )

    assert plan.writes[PATH] == HEADER + "top: 1\nv: 1-2\n"
    assert plan.notes[0].startswith(f"{PATH}: editable blocks 'a', 'b' written from bake.lock")


def test_force_keeps_the_block_that_ends_the_file(tmp_path: Path):
    source = "top: 1\n# own\n{% editable repo %}\n{% endeditable %}\n"

    plan = _sync_locked(
        tmp_path,
        HEADER + "top: 1\n# own\n",
        HEADER + "top: 2\n# own\nmine: 1\n",
        old=source,
        new=source,
        force=True,
    )

    assert plan.notes == []
    assert plan.writes[PATH] == HEADER + "top: 1\n# own\nmine: 1\n"


def test_force_says_a_failed_check_read_blocks_from_the_lock(tmp_path: Path):
    def check(blocks: Mapping[str, str]) -> None:
        raise ManagedContentError(f"clash in {blocks['jobs']!r}")

    lock = _locked(tmp_path, V1, V1_WRITTEN.replace("# own jobs\n", "# own jobs\na: 1\n"))
    (tmp_path / PATH).write_text(V1_WRITTEN.replace("name: one", "name: mine"), encoding="utf-8")
    templates = {PATH: _template(ManagedFile.from_text(V2))}

    plan = plan_sync(tmp_path, templates, lock, force=True, checks={PATH: check})

    assert "clash in 'a: 1\\n'" in plan.errors[0]
    assert "editable blocks 'jobs', 'version' written from bake.lock" in plan.errors[0]
