from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from tests.unit.bakelib.factories.utils import (
    CODING_STANDARDS,
    HAND_RULES,
    HEADER,
    STANDARDS_STUB,
    MyBakebook,
    _bake,
    _editable,
    _lint,
    _plain,
    _standards_body,
    _with_template,
)

STANDARDS_OPENING = (
    "# CODING_STANDARDS.md\n\n"
    "Mechanical rules live in the automated checks (`bake lint --all-tiers`). "
    "This file holds the judgement calls.\n\n"
)
STANDARDS_COMMENTS = (
    "## Comments\n\n"
    "- A comment is one line, and only for a non-obvious why.\n"
    "- A review checks every comment the diff adds against `docs/agents/pstack/comment-sicko.md` "
    "and reports each one that fails.\n"
    "- A constraint comment says `do not remove`, `do not change wording`, or "
    "`talk to X before changing`. Keep it only when its rule is about something we cannot "
    "change. Otherwise offer the cheapest type, runtime check, test, or CI lint that enforces "
    "the rule, and wait for approval. If approved, encode the rule, then delete the comment. "
    "If not, delete the comment and report the constraint as open.\n"
    "- `TODO`, `WAITING` and `SOMEDAY` comments stay. They override `comment-sicko.md`. "
    "Each names the work concisely in the form `MARKER(fields): text`, "
    "with any date as `YYYY-MM-DD`.\n"
    "- `TODO` may name an owner, a date or both: `TODO(owner, 2027-03-01): text`.\n"
    "- `WAITING` must name a revisit date and should link what it waits on: "
    "`WAITING(2027-03-01): drop the flag once https://github.com/org/repo/pull/123 ships`.\n"
    "- `SOMEDAY` carries no commitment and may name an owner: `SOMEDAY(owner): text`.\n\n"
)
STANDARDS_PROSE = (
    "## Prose\n\n"
    "- One name per thing. One idea per sentence. Name the mechanism or the number.\n"
    "- A review checks the prose the diff adds (docs, commit messages, PR bodies, tickets) "
    "against `docs/agents/pstack/unslop.md` and reports each line that fails.\n"
)
# the fixed tail the one-block template before ticket 24 wrote, kept for the upgrade fixture
STANDARDS_STEERING = (
    "## Steering files\n\n"
    "A diff that changes a Steering file is reviewed against `docs/agents/steering.md`.\n"
)
STANDARDS_FIXED_END = f"{STANDARDS_COMMENTS}{STANDARDS_PROSE}"
HAND_STANDARDS = f"# CODING_STANDARDS.md\n\n{HAND_RULES}"
DELETE_TITLE_NOTE = (
    "CODING_STANDARDS.md: editable block 'body' opens with a title; delete the title and the "
    "opening line under it from the block, bake writes both above it"
)
ONE_BLOCK_STUB = (
    "# CODING_STANDARDS.md\n\n"
    "Write here the judgement calls review applies; mechanical rules belong in "
    "the lint command.\n"
)
ONE_BLOCK_TEMPLATE = (
    '<!-- (editable) this repo\'s own standards, down to "Steering files" -->\n\n'
    f"{{% editable body %}}\n{ONE_BLOCK_STUB}{{% endeditable %}}\n\n"
    f"{STANDARDS_STEERING}"
)


class OneBlockStandardsBakebook(MyBakebook):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return _with_template(super()._get_managed_files(), CODING_STANDARDS, ONE_BLOCK_TEMPLATE)


class TestCodingStandards:
    def test_sync_writes_the_parts_in_the_design_doc_order(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / CODING_STANDARDS).read_text(encoding="utf-8") == (
            f"{HEADER}{STANDARDS_OPENING}{STANDARDS_STUB}\n{STANDARDS_FIXED_END}"
        )

    def test_a_second_sync_changes_nothing(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        before = (project / CODING_STANDARDS).read_bytes()

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / CODING_STANDARDS).read_bytes() == before

    def test_force_keeps_a_hand_coding_standards_md_in_body_under_one_title(
        self, project: Path
    ) -> None:
        path = project / CODING_STANDARDS
        path.write_text(HAND_STANDARDS, encoding="utf-8")

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code != 0
        assert forced.exit_code == 0, forced.output
        assert path.read_text(encoding="utf-8") == (
            f"{HEADER}{STANDARDS_OPENING}{HAND_RULES}\n{STANDARDS_FIXED_END}"
        )
        assert _editable(project, CODING_STANDARDS) == {"body": HAND_RULES}

    def test_an_upgrade_from_the_one_block_template_keeps_the_body(self, project: Path) -> None:
        path = project / CODING_STANDARDS
        _bake(project, "mc", "sync", bakebook=OneBlockStandardsBakebook)
        path.write_text(
            path.read_text(encoding="utf-8").replace(ONE_BLOCK_STUB, HAND_STANDARDS),
            encoding="utf-8",
        )
        _bake(project, "mc", "lock", bakebook=OneBlockStandardsBakebook)

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert path.read_text(encoding="utf-8") == (
            f"{HEADER}{STANDARDS_OPENING}{HAND_STANDARDS}\n{STANDARDS_FIXED_END}"
        )
        assert _editable(project, CODING_STANDARDS) == {"body": HAND_STANDARDS}
        assert DELETE_TITLE_NOTE in _plain(result.output)

    def test_the_note_stops_once_the_title_is_deleted_from_the_block(self, project: Path) -> None:
        path = project / CODING_STANDARDS
        _bake(project, "mc", "sync")
        _standards_body(project, HAND_STANDARDS)
        noted = _bake(project, "mc", "sync")
        path.write_text(
            path.read_text(encoding="utf-8").replace(HAND_STANDARDS, HAND_RULES), encoding="utf-8"
        )

        result = _bake(project, "mc", "sync")

        assert DELETE_TITLE_NOTE in _plain(noted.output)
        assert result.exit_code == 0, result.output
        assert "opens with a title" not in _plain(result.output)

    def test_a_bakebook_class_replaces_one_fixed_line(self, project: Path) -> None:
        theirs = "- One name per thing. One idea per sentence. Name the mechanism or the number.\n"
        mine = "- Keep a sentence under 25 words.\n"

        class OwnProseLineBakebook(MyBakebook):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                source = files[CODING_STANDARDS].read_template()
                return _with_template(files, CODING_STANDARDS, source.replace(theirs, mine))

        assert theirs in MyBakebook()._get_managed_files()[CODING_STANDARDS].read_template()
        result = _bake(project, "mc", "sync", bakebook=OwnProseLineBakebook)
        again = _bake(project, "mc", "sync", bakebook=OwnProseLineBakebook)

        assert result.exit_code == 0, result.output
        assert (project / CODING_STANDARDS).read_text(encoding="utf-8") == (
            f"{HEADER}{STANDARDS_OPENING}{STANDARDS_STUB}\n"
            f"{STANDARDS_COMMENTS}{STANDARDS_PROSE.replace(theirs, mine)}"
        )
        assert "managed content up to date" in strip_ansi(again.output)

    def test_a_second_sync_after_takeover_changes_nothing(self, project: Path) -> None:
        (project / CODING_STANDARDS).write_text(HAND_STANDARDS, encoding="utf-8")
        _bake(project, "mc", "sync", "--force")
        before = (project / CODING_STANDARDS).read_bytes()

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / CODING_STANDARDS).read_bytes() == before

    def test_lint_reports_a_hand_edit_to_a_fixed_section(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        path = project / CODING_STANDARDS
        path.write_text(
            path.read_text(encoding="utf-8").replace("reports each one that fails", "reports none"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"✗ {CODING_STANDARDS}" in strip_ansi(capsys.readouterr().err)
