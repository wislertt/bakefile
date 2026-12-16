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


def _block(name: str, default: str = "") -> str:
    return f"{{% editable {name} %}}\n{default}{{% endeditable %}}\n"


def _inline(name: str, default: str) -> str:
    return f"{{% editable {name} %}}{default}{{% endeditable %}}"


OWN = f"# own\n{_block('a')}end: 1\n"
OWN_THEN_V = f"# own\n{_block('a')}v: {_inline('v', '1')}\nend: 1\n"
TWO = f"# one\n{_block('a')}# two\n{_block('b')}end: 1\n"


def _sync_after_change(
    tmp_path: Path, old: str, new: str, locked: str, current: str, *, force: bool
) -> Plan:
    first = _sync(tmp_path, ManagedFile.from_text(old), HEADER + locked, force=False)
    assert first.errors == []
    assert first.writes == {}
    return _sync(
        tmp_path, ManagedFile.from_text(new), HEADER + current, force=force, lock=first.lock
    )


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize(
    ("old", "new", "locked", "current", "written"),
    [
        pytest.param(
            OWN,
            "added: 1\n" + OWN,
            "# own\nx: 1\ny: 1\nend: 1\n",
            "# own\ny: 1\nend: 1\n",
            "added: 1\n# own\ny: 1\nend: 1\n",
            id="part_deleted",
        ),
        pytest.param(
            OWN,
            "added: 1\n" + OWN,
            "# own\nx: 1\nend: 1\n",
            "# own\nend: 1\n",
            "added: 1\n# own\nend: 1\n",
            id="emptied",
        ),
        pytest.param(
            OWN_THEN_V,
            "added: 1\n" + OWN_THEN_V.replace("%}1{%", "%}2{%"),
            "# own\nx: 1\nv: 1\nend: 1\n",
            "# own\nx: 2\nv: 1\nend: 1\n",
            "added: 1\n# own\nx: 2\nv: 2\nend: 1\n",
            id="untouched_block_takes_its_new_default",
        ),
        pytest.param(
            OWN_THEN_V,
            "added: 1\n" + OWN_THEN_V,
            "# own\nx: 1\nv: 77\nend: 1\n",
            "# own\nx: 2\nv: 88\nend: 1\n",
            "added: 1\n# own\nx: 2\nv: 88\nend: 1\n",
            id="two_blocks_one_inline",
        ),
        pytest.param(
            f"top: 1\n# own\n{_block('a')}",
            f"top: 2\n# own\n{_block('a')}",
            "top: 1\n# own\nx: 1\n",
            "top: 1\n# own\nx: 2\n",
            "top: 2\n# own\nx: 2\n",
            id="block_ends_the_file",
        ),
        pytest.param(
            f"one:\n  with:\n{_block('a')}end: 1\ntwo:\n  with:\n{_block('b')}last: 1\n",
            f"one:\n  with:\n{_block('a')}end: 1\ntwo:\n  with:\n{_block('b')}last: 1\nadded: 1\n",
            "one:\n  with:\n    x: 1\nend: 1\ntwo:\n  with:\n    y: 1\nlast: 1\n",
            "one:\n  with:\n    x: 1\nend: 1\ntwo:\n  with:\n    y: 2\nlast: 1\n",
            "one:\n  with:\n    x: 1\nend: 1\ntwo:\n  with:\n    y: 2\nlast: 1\nadded: 1\n",
            id="line_above_the_block_repeats",
        ),
    ],
)
def test_block_edit_the_lock_proves_survives_a_template_change(
    tmp_path: Path, old: str, new: str, locked: str, current: str, written: str, force: bool
):
    plan = _sync_after_change(tmp_path, old, new, locked, current, force=force)

    assert plan.errors == []
    assert plan.writes[PATH] == HEADER + written


@pytest.mark.parametrize(
    ("old", "new", "locked", "current"),
    [
        pytest.param(
            OWN,
            f"# own\n{_block('b')}end: 1\n# more\n{_block('a')}last: 1\n",
            "# own\nend: 1\n",
            "# own\nmine: 1\nend: 1\n",
            id="block_moved_and_another_put_in_its_place",
        ),
        pytest.param(
            OWN,
            f"# own\n{_block('b')}end: 1\n# more\n{_block('a')}last: 1\n",
            "# own\nx: 1\nend: 1\n",
            "# own\nx: 2\nend: 1\n",
            id="locked_block_moved_and_another_put_in_its_place",
        ),
        pytest.param(
            TWO,
            f"# one\n{_block('b')}# two\n{_block('a')}end: 1\nnew: 1\n",
            "# one\n# two\nend: 1\n",
            "# one\nmine: 1\n# two\nend: 1\n",
            id="blocks_swapped",
        ),
        pytest.param(
            TWO,
            f"# one\n{_block('b')}# two\n{_block('a')}end: 1\nnew: 1\n",
            "# one\nx: 1\n# two\nx: 1\nend: 1\n",
            "# one\nx: 2\n# two\nx: 1\nend: 1\n",
            id="blocks_with_the_same_locked_content_swapped",
        ),
        pytest.param(
            f"x: 1\nend: 1\n# own\n{_block('a')}last: 1\n",
            f"# top\n{_block('a')}end: 1\n# own\nlast: 1\n",
            "x: 1\nend: 1\n# own\nx: 1\nlast: 1\n",
            "x: 2\nend: 1\n# own\nx: 1\nlast: 1\n",
            id="edited_fixed_line_equals_the_locked_content",
        ),
        pytest.param(
            OWN,
            OWN.replace("end: 1", "over: 1"),
            "# own\nx: 1\nend: 1\n",
            "# own\nx: 2\nend: 1\n",
            id="line_below_the_block_gone_from_the_template",
        ),
        pytest.param(
            OWN,
            "# own\nend: 1\nadded: 1\n",
            "# own\nx: 1\nend: 1\n",
            "# own\nx: 2\nend: 1\n",
            id="block_removed",
        ),
        pytest.param(
            OWN,
            "added: 1\n" + OWN,
            "# own\nend: 1\n",
            "# own\nx: 1\nend: 1\n",
            id="first_edit",
        ),
        pytest.param(
            OWN,
            "added: 1\n" + OWN,
            "# own\nx: 1\nend: 1\n",
            "# own\nx: 2\nend: 2\n",
            id="edit_outside_the_block_too",
        ),
        pytest.param(
            OWN,
            "added: 1\n" + OWN,
            "# own\nx: 1\nend: 1\n",
            "# own\nx: 2\n# own\nend: 1\n",
            id="line_above_the_block_repeated",
        ),
        pytest.param(
            TWO,
            "added: 1\n# one\n" + _block("a") + "# two\nb: 1\n" + _block("b") + "end: 1\n",
            "# one\nx: 1\n# two\nb: 1\nend: 1\n",
            "# one\nx: 2\n# two\ny: 1\n# two\nb: 1\nend: 1\n",
            id="line_below_the_block_repeated_in_the_edit",
        ),
        pytest.param(
            f"top: 1\nv: [{_inline('v', '1')}]\n",
            f"top: 2\nv: [{_inline('v', '1')}]\n",
            "top: 1\nv: [77]\n",
            "top: 1\nv: [8]8]\n",
            id="inline_edit_holds_the_text_after_it",
        ),
        pytest.param(
            f"top: 1\nv: {_inline('v', '1')}-{_inline('w', '2')}\n",
            f"top: 2\nv: {_inline('v', '1')}-{_inline('w', '2')}\n",
            "top: 1\nv: 77-88\n",
            "top: 1\nv: 78-89\n",
            id="two_inline_blocks_on_one_line",
        ),
        pytest.param(
            f"top: 1\nv: {_inline('v', '1')} # end\n",
            f"top: 2\nv: {_inline('v', '1')} # END\n",
            "top: 1\nv: 77 # end\n",
            "top: 1\nv: 78 # end\n",
            id="text_after_an_inline_block_changed",
        ),
        pytest.param(
            f"top: 1\n# one\n{_block('a')}mid: 1\n# two\n{_block('b')}last: 1\n",
            f"top: 2\n# one\n{_block('a')}last: 1\n# two\n{_block('b')}mid: 1\nlast: 1\n",
            "top: 1\n# one\nx: 1\nmid: 1\n# two\ny: 1\nlast: 1\n",
            "top: 1\n# one\nx: 2\nmid: 1\n# two\ny: 1\nlast: 1\n",
            id="blocks_overlap_in_the_file",
        ),
    ],
)
def test_block_edit_the_lock_does_not_prove_is_refused_and_force_writes_the_lock(
    tmp_path: Path, old: str, new: str, locked: str, current: str
):
    refused = _sync_after_change(tmp_path, old, new, locked, current, force=False)
    forced = _sync_after_change(tmp_path, old, new, locked, current, force=True)
    upgraded = _sync_after_change(tmp_path, old, new, locked, locked, force=False)

    assert "bake mc sync --force" in refused.errors[0]
    assert refused.writes == {}
    assert forced.errors == []
    assert forced.writes[PATH] == upgraded.writes[PATH]


@pytest.mark.parametrize(
    ("locked", "current"),
    [
        pytest.param(
            "# own\nx: 1\nend: 1\ny: 1\nend: 1\n",
            "# own\nx: 1\nend: 1\ny: 1\nend: 2\n",
            id="line_below",
        ),
        pytest.param(
            "# own\nx: 1\n# own\ny: 1\nend: 1\n",
            "# mine\nx: 1\n# own\ny: 1\nend: 1\n",
            id="line_above",
        ),
    ],
)
def test_force_keeps_a_locked_block_that_holds_a_copy_of_an_edited_fixed_line(
    tmp_path: Path, locked: str, current: str
):
    plan = _sync_after_change(tmp_path, OWN, OWN, locked, current, force=True)

    assert plan.writes[PATH] == HEADER + locked
