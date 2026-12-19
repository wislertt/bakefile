import re
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from tests.unit.bakelib.factories.utils import (
    BASE_SKILLS,
    COMMANDS,
    HAND_AGENTS,
    HAND_AGENTS_BODY,
    HAND_INTRO,
    HAND_POINTERS,
    HAND_RULES,
    HEADER,
    INTRO_STUB,
    POINTERS_BODY,
    POINTERS_STUB,
    POINTERS_TITLE_NOTE,
    RULES_HEADING,
    RULES_NOTE,
    RULES_STUB,
    SKILLS_HEAD,
    TITLE,
    TRACKER_SKILLS,
    MyBakebook,
    _agents_md,
    _bake,
    _editable,
    _plain,
    _with_template,
)

INTRO_MARKER = "<!-- (editable) the title and what this repo is -->\n\n"
POINTERS = f"{POINTERS_BODY}\n"
POINTERS_MARKER = "<!-- (editable) this repo's pointers -->\n\n"
SKILLS = f"{SKILLS_HEAD}{TRACKER_SKILLS}{BASE_SKILLS}"
# the old-template fixtures carry the hook under its new name, and their fixed text keeps the
# tracker lines: a bakebook that swaps the template in drops the inserts `mc sync` would apply
FIXTURE_SKILLS = f"{SKILLS_HEAD}{{% hook skills %}}\n{TRACKER_SKILLS}{BASE_SKILLS}"
INTRO_WITHOUT_TITLE = "My repo does things.\n"
INTRO_TITLE_NOTE = (
    "AGENTS.md: editable block 'intro' opens with a title; "
    "the title is bake's, delete it from the block"
)
MOVED_BODY_NOTE = "AGENTS.md: editable block 'body' moved to 'pointers', its content kept there"
ONE_BLOCK_AGENTS_STUB = "# AGENTS.md\n\nSay what this repo is.\n"
ONE_BLOCK_AGENTS = (
    '<!-- (editable) this repo\'s own instructions, down to "Agent skills" -->\n\n'
    f"{{% editable body %}}\n{ONE_BLOCK_AGENTS_STUB}{{% endeditable %}}\n\n"
    "## Agent skills\n\n{% hook skills %}\n### Domain docs\n\nMulti-context.\n"
)
# the template as tickets 01 to 26 wrote it, whose repo blocks are `intro` and `body`
BODY_LAYOUT_BODY = f"{POINTERS_STUB}\n## Rules\n\n{RULES_STUB}"
BODY_LAYOUT_AGENTS = f"""\
# AGENTS.md

<!-- (editable) the title and what this repo is -->

{{% editable intro %}}
{INTRO_STUB}{{% endeditable %}}

{COMMANDS}{POINTERS}<!-- (editable) this repo's pointers and rules -->

{{% editable body %}}
{BODY_LAYOUT_BODY}{{% endeditable %}}

{FIXTURE_SKILLS}"""


class OneBlockAgentsBakebook(MyBakebook):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return _with_template(super()._get_managed_files(), "AGENTS.md", ONE_BLOCK_AGENTS)


class BodyLayoutBakebook(MyBakebook):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return _with_template(super()._get_managed_files(), "AGENTS.md", BODY_LAYOUT_AGENTS)


# the template tickets 13 and 14 wrote: the same blocks, each opening with its (editable) comment
COMMENTS_LAYOUT_AGENTS = f"""\
{TITLE}{INTRO_MARKER}{{% editable intro %}}
{INTRO_STUB}{{% endeditable %}}

{COMMANDS}{POINTERS_BODY}{{% hook shared_pointers %}}

{POINTERS_MARKER}{{% editable pointers %}}
{POINTERS_STUB}{{% endeditable %}}

{RULES_HEADING}{{% hook shared_rules %}}
{{% editable rules %}}
{RULES_STUB}{{% endeditable %}}

{FIXTURE_SKILLS}"""


class CommentsLayoutBakebook(MyBakebook):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        shipped = files["AGENTS.md"]
        own = ManagedFile.from_text(
            COMMENTS_LAYOUT_AGENTS, package=shipped.package, name=shipped.name
        )
        return {
            **files,
            "AGENTS.md": own.take_over_hand_file(
                into="pointers", until="## Agent skills"
            ).move_block("body", into="pointers"),
        }


def _comments_layout_md(intro: str, pointers: str, rules: str) -> str:
    # the file tickets 13 and 14 wrote, with the blocks edited by hand
    return (
        _agents_md(intro, pointers, rules)
        .replace(f"{TITLE}", f"{TITLE}{INTRO_MARKER}", 1)
        .replace(POINTERS_BODY, f"{POINTERS_BODY}\n{POINTERS_MARKER}", 1)
    )


def _body_layout_md(body: str) -> str:
    # the render of the template before ticket 13, whose repo blocks are `intro` and `body`
    return (
        f"{HEADER}{TITLE}{INTRO_MARKER}{INTRO_STUB}\n{COMMANDS}{POINTERS}"
        f"<!-- (editable) this repo's pointers and rules -->\n\n{body}\n{SKILLS}"
    )


class TestSync:
    def test_writes_agents_md_with_its_parts_in_the_design_doc_order(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md()
        assert "opens with a title" not in _plain(result.output)
        assert RULES_NOTE not in _plain(result.output)

    @pytest.mark.parametrize(
        ("path", "title", "expected"),
        [
            (
                "docs/agents/issue-tracker.md",
                "# Issue tracker: local markdown in `.tracker/`\n",
                "Specs and tickets live as markdown files in `.tracker/`, committed to git.",
            ),
            (
                "docs/agents/triage-labels.md",
                "# Triage Labels\n",
                "| `ready-for-agent`          | `ready-for-agent`    |",
            ),
            (
                "docs/agents/domain.md",
                "# Domain Docs\n",
                "- **`GLOSSARY-MAP.md`** at the repo root, and every glossary it lists.",
            ),
            (
                "docs/agents/domain.md",
                "# Domain Docs\n",
                "never edit it or add terms to it",
            ),
        ],
    )
    def test_writes_the_docs_agents_files(
        self, project: Path, path: str, title: str, expected: str
    ) -> None:
        _bake(project, "mc", "sync")

        text = (project / path).read_text(encoding="utf-8")
        assert text.startswith(HEADER + title)
        assert expected in text

    def test_github_issues_are_not_mentioned_by_the_local_markdown_variant(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        for path in ["AGENTS.md", "docs/agents/issue-tracker.md"]:
            assert "GitHub" not in (project / path).read_text(encoding="utf-8"), path

    def test_a_second_sync_changes_nothing(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert "CLAUDE.md" not in strip_ansi(result.output)
        assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before

    def test_both_edited_blocks_survive_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        agents = project / "AGENTS.md"
        agents.write_text(_agents_md(HAND_INTRO, HAND_POINTERS, HAND_RULES), encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert agents.read_text(encoding="utf-8") == _agents_md(
            HAND_INTRO, HAND_POINTERS, HAND_RULES
        )
        assert _editable(project, "AGENTS.md") == {
            "intro": HAND_INTRO,
            "pointers": HAND_POINTERS,
            "rules": HAND_RULES,
        }

    def test_an_upgrade_from_the_one_block_agents_md_keeps_the_body_and_says_to_delete_the_title(
        self, project: Path
    ) -> None:
        agents = project / "AGENTS.md"
        _bake(project, "mc", "sync", bakebook=OneBlockAgentsBakebook)
        agents.write_text(
            agents.read_text(encoding="utf-8").replace(ONE_BLOCK_AGENTS_STUB, HAND_AGENTS),
            encoding="utf-8",
        )
        _bake(project, "mc", "lock", bakebook=OneBlockAgentsBakebook)

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert agents.read_text(encoding="utf-8") == _agents_md(pointers=HAND_AGENTS)
        assert _editable(project, "AGENTS.md") == {"pointers": HAND_AGENTS}
        assert MOVED_BODY_NOTE in _plain(result.output)
        assert POINTERS_TITLE_NOTE in _plain(result.output)
        assert RULES_NOTE in _plain(result.output)
        assert "move the title lines" not in _plain(result.output)

    def test_an_upgrade_from_the_body_layout_moves_its_content_to_pointers(
        self, project: Path
    ) -> None:
        agents = project / "AGENTS.md"
        _bake(project, "mc", "sync", bakebook=BodyLayoutBakebook)
        agents.write_text(_body_layout_md(HAND_AGENTS_BODY), encoding="utf-8")
        _bake(project, "mc", "lock", bakebook=BodyLayoutBakebook)

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert agents.read_text(encoding="utf-8") == _agents_md(pointers=HAND_AGENTS_BODY)
        assert _editable(project, "AGENTS.md") == {"pointers": HAND_AGENTS_BODY}
        assert MOVED_BODY_NOTE in _plain(result.output)
        assert RULES_NOTE in _plain(result.output)
        assert "opens with a title" not in _plain(result.output)

    def test_an_upgrade_from_the_file_with_comments_keeps_every_block_and_is_stable(
        self, project: Path
    ) -> None:
        agents = project / "AGENTS.md"
        _bake(project, "mc", "sync", bakebook=CommentsLayoutBakebook)
        agents.write_text(
            _comments_layout_md(HAND_INTRO, HAND_POINTERS, HAND_RULES), encoding="utf-8"
        )
        _bake(project, "mc", "lock", bakebook=CommentsLayoutBakebook)

        result = _bake(project, "mc", "sync")
        after = agents.read_text(encoding="utf-8")
        second = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert after == _agents_md(HAND_INTRO, HAND_POINTERS, HAND_RULES)
        assert "(editable)" not in after
        assert _editable(project, "AGENTS.md") == {
            "intro": HAND_INTRO,
            "pointers": HAND_POINTERS,
            "rules": HAND_RULES,
        }
        assert INTRO_TITLE_NOTE in _plain(result.output)
        assert second.exit_code == 0, second.output
        assert "managed content up to date" in strip_ansi(second.output)
        assert agents.read_text(encoding="utf-8") == after

    def test_an_upgrade_from_the_file_with_comments_edited_and_not_locked_keeps_the_text(
        self, project: Path
    ) -> None:
        agents = project / "AGENTS.md"
        _bake(project, "mc", "sync", bakebook=CommentsLayoutBakebook)
        agents.write_text(
            _comments_layout_md(HAND_INTRO, HAND_POINTERS, HAND_RULES), encoding="utf-8"
        )
        before = agents.read_text(encoding="utf-8")

        result = _bake(project, "mc", "sync")
        second = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        # the old comment line is read as repo text of the block it sat above, not dropped
        assert agents.read_text(encoding="utf-8") == before
        assert _editable(project, "AGENTS.md")["intro"] == f"{INTRO_MARKER}{HAND_INTRO}"
        assert second.exit_code == 0, second.output
        assert agents.read_text(encoding="utf-8") == before

    def test_the_upgrade_note_stops_once_the_rules_moved_under_the_fixed_heading(
        self, project: Path
    ) -> None:
        agents = project / "AGENTS.md"
        _bake(project, "mc", "sync", bakebook=BodyLayoutBakebook)
        agents.write_text(_body_layout_md(HAND_AGENTS_BODY), encoding="utf-8")
        _bake(project, "mc", "lock", bakebook=BodyLayoutBakebook)
        noted = _bake(project, "mc", "sync")
        agents.write_text(_agents_md(pointers=HAND_POINTERS, rules=HAND_RULES), encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert noted.exit_code == 0, noted.output
        assert RULES_NOTE in _plain(noted.output)
        assert result.exit_code == 0, result.output
        assert agents.read_text(encoding="utf-8") == _agents_md(
            pointers=HAND_POINTERS, rules=HAND_RULES
        )
        assert _editable(project, "AGENTS.md") == {
            "pointers": HAND_POINTERS,
            "rules": HAND_RULES,
        }
        assert "holds rules" not in _plain(result.output)

    def test_an_intro_that_opens_with_a_title_keeps_its_text_and_is_told_to_delete_it(
        self, project: Path
    ) -> None:
        agents = project / "AGENTS.md"
        _bake(project, "mc", "sync")
        agents.write_text(_agents_md(HAND_INTRO, HAND_POINTERS), encoding="utf-8")
        noted = _bake(project, "mc", "sync")
        agents.write_text(_agents_md(INTRO_WITHOUT_TITLE, HAND_POINTERS), encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert noted.exit_code == 0, noted.output
        assert agents.read_text(encoding="utf-8") == _agents_md(INTRO_WITHOUT_TITLE, HAND_POINTERS)
        assert INTRO_TITLE_NOTE in _plain(noted.output)
        assert result.exit_code == 0, result.output
        assert "opens with a title" not in _plain(result.output)

    def test_every_pointer_bake_writes_names_its_case(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        text = (project / "AGENTS.md").read_text(encoding="utf-8")
        pointers = re.findall(r"[^.\n]*`[^`\n]+\.md`[^.\n]*", text)
        assert re.findall(r"`([^`]+\.md)`", "\n".join(pointers)) == [
            "CONTRIBUTING.md",
            "CODING_STANDARDS.md",
            "docs/agents/steering.md",
            "docs/agents/issue-tracker.md",
            "docs/agents/triage-labels.md",
            "docs/agents/domain.md",
            "docs/agents/debrief.md",
            "docs/agents/steering.md",
        ]
        for pointer in pointers:
            assert re.search(r"[Rr]ead (\"[^\"]+\" in )?`[^`]+` before \w", pointer), pointer


GUIDE_POINTER = "- Read `docs/guide.md` before working.\n"
KINDNESS_RULE = "- Be kind.\n"
TESTS_SKILL = "- **Tests**: read `tests/README.md` before writing a test.\n"


class SeamedBakebook(MyBakebook):
    def _get_agents_pointers(self) -> dict[str, str]:
        return {**super()._get_agents_pointers(), "guide": GUIDE_POINTER}

    def _get_agents_rules(self) -> dict[str, str]:
        return {**super()._get_agents_rules(), "kindness": KINDNESS_RULE}

    def _get_agents_skills(self) -> dict[str, str]:
        return {**super()._get_agents_skills(), "tests": TESTS_SKILL}


class TestAgentSeams:
    def test_a_class_line_lands_in_each_section_of_the_synced_file(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=SeamedBakebook)
        again = _bake(project, "mc", "sync", bakebook=SeamedBakebook)

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md(
            seam_pointers=GUIDE_POINTER,
            seam_rules=KINDNESS_RULE,
            skills=f"{TRACKER_SKILLS}{TESTS_SKILL}",
        )
        assert "managed content up to date" in strip_ansi(again.output)

    def test_a_child_that_drops_an_inherited_id_loses_its_line(self, project: Path) -> None:
        class Child(SeamedBakebook):
            def _get_agents_pointers(self) -> dict[str, str]:
                lines = super()._get_agents_pointers()
                del lines["guide"]
                return lines

        result = _bake(project, "mc", "sync", bakebook=Child)

        assert result.exit_code == 0, result.output
        text = (project / "AGENTS.md").read_text(encoding="utf-8")
        assert GUIDE_POINTER not in text
        assert KINDNESS_RULE in text

    def test_a_parent_line_comes_before_a_child_line(self, project: Path) -> None:
        class Parent(MyBakebook):
            def _get_agents_rules(self) -> dict[str, str]:
                return {**super()._get_agents_rules(), "parent": "- Sleep well.\n"}

        class Child(Parent):
            def _get_agents_rules(self) -> dict[str, str]:
                return {**super()._get_agents_rules(), "child": "- Drink water.\n"}

        _bake(project, "mc", "sync", bakebook=Child)

        rules = (project / "AGENTS.md").read_text(encoding="utf-8").split(RULES_HEADING, 1)[1]
        assert rules.index("- Sleep well.\n") < rules.index("- Drink water.\n")

    def test_a_class_that_returns_an_empty_dict_from_every_seam_still_gets_bakes_lines(
        self, project: Path
    ) -> None:
        class Empty(MyBakebook):
            def _get_agents_pointers(self) -> dict[str, str]:
                return {}

            def _get_agents_rules(self) -> dict[str, str]:
                return {}

            def _get_agents_skills(self) -> dict[str, str]:
                return {}

        result = _bake(project, "mc", "sync", bakebook=Empty)

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md(skills="")

    def test_dropping_the_tracker_ids_loses_the_tracker_lines(self, project: Path) -> None:
        class NoTrackerSkills(MyBakebook):
            def _get_agents_skills(self) -> dict[str, str]:
                lines = super()._get_agents_skills()
                return {
                    id: line
                    for id, line in lines.items()
                    if id not in ("issue-tracker", "triage-labels")
                }

        result = _bake(project, "mc", "sync", bakebook=NoTrackerSkills)

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md(skills="")
