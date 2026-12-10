from dataclasses import replace
from pathlib import Path

import pytest

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.managed_content.engine import LockEntry, Template, load_templates, plan_sync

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
