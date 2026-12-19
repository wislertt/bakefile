import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseFactory,
    LocalMarkdownTrackerFactory,
)
from bakelib.factories import (
    BAKEFILE_TOPIC,
    FACTORY,
    FACTORY_SLOT,
    FACTORY_TERMS,
    BaseTicketTrackerFactory,
    GlossaryTerm,
    GlossaryTopic,
)
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import ManagedSyncStep
from tests.utils.cli import exit_code
from tests.utils.markdown import section
from tests.utils.stepped import documented_lint_steps, plan_rows

HEADER = "<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->\n\n"
TITLE = "# AGENTS.md\n\n"
INTRO_MARKER = "<!-- (editable) the title and what this repo is -->\n\n"
INTRO_STUB = (
    "Say what this repo is in one to three sentences, with the fact a newcomer gets wrong.\n"
)
COMMANDS = (
    "## Commands\n\n"
    "- Quick automated checks (before you commit): `bake lint`.\n"
    "- Automated checks (before you open a pull request): `bake lint --all-tiers`, "
    "then `bake test`.\n"
    "- Read `CONTRIBUTING.md` before running any other command.\n\n"
)
POINTERS_BODY = (
    "## Read before\n\n"
    "- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.\n"
    "- Read `docs/agents/steering.md` before editing a Steering file.\n"
)
POINTERS = f"{POINTERS_BODY}\n"
POINTERS_MARKER = "<!-- (editable) this repo's pointers -->\n\n"
POINTERS_STUB = "- Read `path` before case: one line for each doc only this repo has.\n"
RULES_HEADING = "## Rules\n\n"
RULES_STUB = (
    "- Write each rule as one line, verb first: the wanted behaviour, with the exact command "
    "where one exists.\n"
)
TRACKER_SKILLS = (
    "- **Issue tracker**: local markdown in `.tracker/`, committed. "
    "Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.\n"
    "- **Triage labels**: canonical names, unchanged. "
    "Read `docs/agents/triage-labels.md` before labelling a ticket.\n"
)
BASE_SKILLS = (
    "- **Domain docs**: multi-context. "
    "Read `docs/agents/domain.md` before naming a new class, command, option or step, "
    "or exploring code.\n"
    "- **Debrief**: every session that changes the repo writes one before it reports "
    "its work done, unless it has no fact to report. "
    "Read `docs/agents/debrief.md` before writing it.\n"
    '- **Retro**: read "Running a retro" in `docs/agents/steering.md` before a retro; '
    "it replaces steps 2 to 4 of the retro skill, so its step 1 "
    "(load `writing-for-agents`) still runs.\n"
)
SKILLS_HEAD = "## Agent skills\n\n"
SKILLS = f"{SKILLS_HEAD}{TRACKER_SKILLS}{BASE_SKILLS}"
# the old-template fixtures carry the hook under its new name, and their fixed text keeps the
# tracker lines: a bakebook that swaps the template in drops the inserts `mc sync` would apply
FIXTURE_SKILLS = f"{SKILLS_HEAD}{{% hook skills %}}\n{TRACKER_SKILLS}{BASE_SKILLS}"
HAND_INTRO = "# My repo\n\nMy repo does things.\n"
INTRO_WITHOUT_TITLE = "My repo does things.\n"
HAND_POINTERS = "- Read `docs/guide.md` before working.\n"
HAND_RULES = "- Be kind.\n"
# what the body block held before ticket 13: the pointers, then the rules under a heading of its own
HAND_AGENTS_BODY = f"{HAND_POINTERS}\n## Rules\n\n{HAND_RULES}"
HAND_AGENTS = f"{HAND_INTRO}\n{HAND_AGENTS_BODY}"
INTRO_TITLE_NOTE = (
    "AGENTS.md: editable block 'intro' opens with a title; "
    "the title is bake's, delete it from the block"
)
POINTERS_TITLE_NOTE = (
    "AGENTS.md: editable block 'pointers' opens with a title; "
    "the title is bake's, delete it from the block"
)
MOVED_BODY_NOTE = "AGENTS.md: editable block 'body' moved to 'pointers', its content kept there"
RULES_NOTE = (
    "AGENTS.md: editable block 'pointers' holds rules under a '##' heading; "
    "move them under bake's '## Rules'"
)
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


def _agents_md(
    intro: str = INTRO_STUB,
    pointers: str = POINTERS_STUB,
    rules: str = RULES_STUB,
    seam_pointers: str = "",
    seam_rules: str = "",
    skills: str = TRACKER_SKILLS,
) -> str:
    return (
        f"{HEADER}{TITLE}{intro}\n{COMMANDS}{POINTERS_BODY}"
        f"{seam_pointers}{pointers}\n{RULES_HEADING}{seam_rules}{rules}\n"
        f"{SKILLS_HEAD}{skills}{BASE_SKILLS}"
    )


def _plain(output: str) -> str:
    return " ".join(strip_ansi(output).split())


needs_links = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows makes links only in developer mode"
)


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _with_template(files: dict[str, ManagedFile], path: str, source: str) -> dict[str, ManagedFile]:
    shipped = files[path]
    own = ManagedFile.from_text(source, package=shipped.package, name=shipped.name)
    return {**files, path: own.take_over_hand_file(into="body")}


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


def _bake(project: Path, *args: str, bakebook: type[BaseFactory] = MyBakebook) -> Result:
    obj = context(chdir=project).obj
    return CliRunner().invoke(bakebook()._app, list(args), obj=obj)


def _editable(project: Path, path: str) -> dict[str, str]:
    lock = tomllib.loads((project / "bake.lock").read_text(encoding="utf-8"))["managed-content"]
    return lock[path].get("editable", {})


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


KEPT_FOLDERS = [
    "docs/adr",
    ".tracker/backlog",
    ".tracker/active",
    ".tracker/archive",
    ".tracker/state/retro",
]
GITKEEP_TEXT = "# managed by bakefile; run `bake mc view <path>` to see what you may edit\n"


class TestRequiredFolders:
    @pytest.mark.parametrize("folder", KEPT_FOLDERS)
    def test_sync_on_an_empty_project_writes_a_gitkeep_in_each_required_folder(
        self, project: Path, folder: str
    ) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / folder / ".gitkeep").read_text(encoding="utf-8") == GITKEEP_TEXT

    def test_a_second_sync_leaves_the_gitkeep_files_alone(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        lock = (project / "bake.lock").read_bytes()

        result = _bake(project, "mc", "sync")

        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / "bake.lock").read_bytes() == lock
        assert [(project / f / ".gitkeep").read_text(encoding="utf-8") for f in KEPT_FOLDERS] == [
            GITKEEP_TEXT
        ] * len(KEPT_FOLDERS)

    @pytest.mark.parametrize("folder", KEPT_FOLDERS)
    def test_a_folder_with_files_gains_the_gitkeep_and_keeps_them(
        self, project: Path, folder: str
    ) -> None:
        _write(project, f"{folder}/0001-mine.md", "# Mine\n")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / folder / ".gitkeep").read_text(encoding="utf-8") == GITKEEP_TEXT
        assert (project / folder / "0001-mine.md").read_text(encoding="utf-8") == "# Mine\n"

    def test_an_empty_hand_gitkeep_gains_the_header_without_force(self, project: Path) -> None:
        _write(project, "docs/adr/.gitkeep", "")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "docs/adr/.gitkeep").read_text(encoding="utf-8") == GITKEEP_TEXT

    def test_domain_md_says_the_adr_folder_exists_instead_of_creating_it_lazily(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        domain = (project / "docs/agents/domain.md").read_text(encoding="utf-8")
        assert "lazily" not in domain
        assert "`docs/adr/` always exists: bake keeps it with a `.gitkeep`" in domain


class TestTakeOver:
    def test_force_keeps_a_hand_agents_md_in_pointers(self, project: Path) -> None:
        (project / "AGENTS.md").write_text(
            f"{HAND_AGENTS}\n## Agent skills\n\nMy own skills.\n", encoding="utf-8"
        )

        result = _bake(project, "mc", "sync", "--force")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md(
            pointers=HAND_AGENTS
        )
        assert _editable(project, "AGENTS.md") == {"pointers": HAND_AGENTS}
        assert POINTERS_TITLE_NOTE in _plain(result.output)
        assert RULES_NOTE in _plain(result.output)

    def test_force_keeps_a_hand_agents_md_put_where_bake_wrote_one(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        (project / "AGENTS.md").write_text(HAND_AGENTS, encoding="utf-8")

        result = _bake(project, "mc", "sync", "--force")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md(
            pointers=HAND_AGENTS
        )

    def test_a_hand_agents_md_matching_the_template_is_taken_over_without_force(
        self, project: Path
    ) -> None:
        (project / "AGENTS.md").write_text(
            _agents_md(HAND_INTRO, HAND_POINTERS).removeprefix(HEADER), encoding="utf-8"
        )

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text(encoding="utf-8") == _agents_md(
            HAND_INTRO, HAND_POINTERS
        )

    def test_hand_docs_agents_files_gain_only_the_header(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        written = {
            path: (project / path).read_text(encoding="utf-8")
            for path in ["docs/agents/issue-tracker.md", "docs/agents/triage-labels.md"]
        }
        (project / "bake.lock").unlink()
        for path, text in written.items():
            (project / path).write_text(text.removeprefix(HEADER), encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        for path, text in written.items():
            assert (project / path).read_text(encoding="utf-8") == text, path


ISSUE_TRACKER = "docs/agents/issue-tracker.md"
TRIAGE_LABELS = "docs/agents/triage-labels.md"


class TestTrackerLayout:
    @pytest.mark.parametrize("bakebook", [MyBakebook])
    @pytest.mark.parametrize(
        "expected",
        [
            "- `.tracker/backlog/<slug>.md`:",
            "`.tracker/backlog/<slug>/notes.md`",
            "- `.tracker/active/<slug>/`:",
            "`spec.md` (or `map.md` for `/wayfinder`)",
            "- `.tracker/archive/<slug>/`: a completed spec, the same shape as in `active/`",
            "- `.tracker/.scratch/` (gitignored)",
            "Wherever a skill says `.scratch/`, it means `.tracker/active/`",
            "The session that resolves a spec's last ticket moves its folder",
            "A retro moves any completed spec still in `active/`",
            "stays in `active/` on `main`",
            "run `/grill-with-docs`, then `/to-spec`",
            "- **Small**: do it, then delete the item.",
            "`.tracker/active/<slug>/issues/<NN>-<slug>.md`",
            "- **Map**: `.tracker/active/<effort>/map.md`",
        ],
    )
    def test_issue_tracker_md_describes_the_layout(
        self, project: Path, bakebook: type[BaseFactory], expected: str
    ) -> None:
        _bake(project, "mc", "sync", bakebook=bakebook)

        assert expected in (project / ISSUE_TRACKER).read_text(encoding="utf-8")

    @pytest.mark.parametrize("bakebook", [MyBakebook])
    @pytest.mark.parametrize(
        "gone",
        ["delete `.tracker/<feature-slug>/`", "until a spec takes it", "(editable)"],
    )
    def test_the_old_rules_and_editable_blocks_are_gone(
        self, project: Path, bakebook: type[BaseFactory], gone: str
    ) -> None:
        _bake(project, "mc", "sync", bakebook=bakebook)

        for path in [ISSUE_TRACKER, TRIAGE_LABELS]:
            assert gone not in (project / path).read_text(encoding="utf-8"), path
            assert _editable(project, path) == {}, path

    def test_triage_labels_md_ends_with_the_status_note(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        text = (project / TRIAGE_LABELS).read_text(encoding="utf-8")
        assert text.endswith("these are `Status:` values; `resolved` is the terminal state.\n")


SHARED = "docs/reference/SHARED-GLOSSARY.md"


def _topics(project: Path) -> list[str]:
    return re.findall(r"^## (.+)$", (project / SHARED).read_text(encoding="utf-8"), re.MULTILINE)


def _terms(project: Path, topic: str) -> list[str]:
    topic_text = section((project / SHARED).read_text(encoding="utf-8"), topic)
    return re.findall(r"^\*\*(.+)\*\*:$", topic_text, re.MULTILINE)


class WithBakefileTopic(MyBakebook):
    def _get_glossary_topics(self) -> list[GlossaryTopic]:
        return [BAKEFILE_TOPIC]


class TestSharedGlossary:
    def test_ships_no_shared_glossary_by_default(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert not (project / SHARED).exists()
        assert "Shared glossary" not in (project / "GLOSSARY-MAP.md").read_text(encoding="utf-8")

    def test_a_topic_writes_the_shared_glossary(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=WithBakefileTopic)

        assert result.exit_code == 0, result.output
        text = (project / SHARED).read_text(encoding="utf-8")
        assert text.startswith(f"{HEADER}# Shared glossary\n")
        assert "Add new terms to this repo's own glossary" in text
        assert _topics(project) == ["Bakefile"]
        assert _terms(project, "Bakefile") == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
            "Managed block",
        ]
        assert "https://bakefile.wisl.dev" in text

    def test_dropping_every_topic_deletes_the_shared_glossary(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=WithBakefileTopic)

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert not (project / SHARED).exists()

    def test_bakefile_expands_its_topic_with_the_factory_terms(self, project: Path) -> None:
        class BakefileRepo(MyBakebook):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                return [BAKEFILE_TOPIC.with_terms(FACTORY, FACTORY_SLOT, *FACTORY_TERMS)]

        _bake(project, "mc", "sync", bakebook=BakefileRepo)

        assert _topics(project) == ["Bakefile"]
        assert _terms(project, "Bakefile") == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
            "Managed block",
            "Factory",
            "Factory slot",
            "Ticket tracker",
            "Steering file",
            "Steering map",
            "Debrief",
        ]

    def test_with_terms_replaces_in_place_and_appends_in_order(self) -> None:
        sharper = GlossaryTerm("Space", "A Space, as this repo says it.", avoid="mixin")
        task = GlossaryTerm("Factory task", "One kind of agent run.")

        topic = BAKEFILE_TOPIC.with_terms(sharper, task)

        assert [t.name for t in topic.terms] == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
            "Managed block",
            "Factory task",
        ]
        assert topic.terms[1] == sharper

    def test_with_terms_keeps_the_last_of_two_terms_with_one_name(self) -> None:
        first = GlossaryTerm("Widget", "A thing.")
        last = GlossaryTerm("Widget", "A better thing.")

        topic = GlossaryTopic("Mine").with_terms(first, last)

        assert topic.terms == (last,)

    def test_without_terms_removes_several(self) -> None:
        topic = BAKEFILE_TOPIC.without_terms("Space", "Managed block")

        assert [t.name for t in topic.terms] == ["Bakebook", "Managed file", "Editable block"]

    def test_without_terms_with_a_missing_name_fails_and_removes_nothing(self) -> None:
        topic = GlossaryTopic("Mine", terms=(GlossaryTerm("Widget", "A thing."),))

        with pytest.raises(ValueError, match="glossary topic 'Mine' has no term 'Gadget'"):
            topic.without_terms("Widget", "Gadget")
        assert [t.name for t in topic.terms] == ["Widget"]

    def test_a_child_factory_adds_a_topic_through_super(self, project: Path) -> None:
        class ChildFactory(WithBakefileTopic):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                mine = GlossaryTopic(
                    "Billing",
                    intro="Words for money.",
                    terms=(GlossaryTerm("Invoice", "A request for payment.", avoid="bill"),),
                )
                return [*super()._get_glossary_topics(), mine]

        _bake(project, "mc", "sync", bakebook=ChildFactory)

        assert _topics(project) == ["Bakefile", "Billing"]
        assert (
            (project / SHARED)
            .read_text(encoding="utf-8")
            .endswith(
                "## Billing\n\nWords for money.\n\n**Invoice**:\nA request for payment.\n"
                "_Avoid_: bill\n"
            )
        )


MAP_HEAD = "# Glossary Map\n\n## Contexts\n\n"
SHARED_LINE = (
    "- [Shared glossary](./docs/reference/SHARED-GLOSSARY.md): the terms this repo shares with "
    "other repos, managed by bake; add new terms to one of this repo's own glossaries below, "
    "never to it\n"
)
HAND_MAP_ENTRIES = (
    "- `<vault>/repos/a/GLOSSARY.md`: the a repo\n- `<vault>/repos/b/GLOSSARY.md`: the b repo\n"
)
ROOT_ENTRY = "- [GLOSSARY.md](./GLOSSARY.md): this repo's own terms\n"


class TestGlossaryMap:
    def test_lists_only_the_root_glossary_by_default(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "GLOSSARY-MAP.md").read_text(
            encoding="utf-8"
        ) == f"{HEADER}{MAP_HEAD}{ROOT_ENTRY}"

    def test_lists_the_shared_glossary_first_when_there_is_one(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=WithBakefileTopic)

        assert (project / "GLOSSARY-MAP.md").read_text(encoding="utf-8") == (
            f"{HEADER}{MAP_HEAD}{SHARED_LINE}{ROOT_ENTRY}"
        )

    def test_never_writes_the_repo_glossary(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        assert not (project / "GLOSSARY.md").exists()

    def test_edited_entries_survive_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        (project / "GLOSSARY-MAP.md").write_text(
            f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}", encoding="utf-8"
        )

        _bake(project, "mc", "sync")

        assert (project / "GLOSSARY-MAP.md").read_text(
            encoding="utf-8"
        ) == f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}"
        assert _editable(project, "GLOSSARY-MAP.md") == {"repo": HAND_MAP_ENTRIES}

    def test_takes_over_an_existing_map_and_keeps_its_entries(self, project: Path) -> None:
        (project / "GLOSSARY-MAP.md").write_text(f"{MAP_HEAD}{HAND_MAP_ENTRIES}", encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "GLOSSARY-MAP.md").read_text(
            encoding="utf-8"
        ) == f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}"

    def test_force_adds_the_shared_line_to_an_existing_map(self, project: Path) -> None:
        (project / "GLOSSARY-MAP.md").write_text(f"{MAP_HEAD}{HAND_MAP_ENTRIES}", encoding="utf-8")

        refused = _bake(project, "mc", "sync", bakebook=WithBakefileTopic)
        forced = _bake(project, "mc", "sync", "--force", bakebook=WithBakefileTopic)

        assert refused.exit_code == 2
        assert forced.exit_code == 0, forced.output
        assert (project / "GLOSSARY-MAP.md").read_text(encoding="utf-8") == (
            f"{HEADER}{MAP_HEAD}{SHARED_LINE}{HAND_MAP_ENTRIES}"
        )


STEERING = "docs/agents/steering.md"
DEBRIEF = "docs/agents/debrief.md"
STEERING_HEADING = "| File | Load | Read by | Edit when |"
HAND_ROWS = (
    "| File              | Load    | Read by   | Edit when  |\n"
    "| ----------------- | ------- | --------- | ---------- |\n"
    "| `CONTRIBUTING.md` | pointed | Implement | Navigation |\n"
)


def _map_rows(project: Path) -> list[str]:
    steering_map = _section(project, "Steering map")
    return re.findall(r"^\| (`[^`]+`[^|]*?) +\|", steering_map, re.MULTILINE)


def _section(project: Path, heading: str) -> str:
    return section((project / STEERING).read_text(encoding="utf-8"), heading)


def _step(project: Path, name: str) -> str:
    steps = re.split(r"^- ", _section(project, "Running a retro"), flags=re.MULTILINE)
    return next(step for step in steps if step.startswith(f"**{name}**: "))


class TestSteering:
    def test_sync_writes_steering_md_with_its_sections_in_order(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        text = (project / STEERING).read_text(encoding="utf-8")
        assert text.startswith(f"{HEADER}# Steering files\n")
        headings = re.findall(r"^## (.+)$", text, re.MULTILINE)
        assert headings == [
            "Maintenance rules",
            "Running a retro",
            "Which home for which content",
            "Steering map",
        ]

    def test_sync_writes_debrief_md_with_the_format_and_labels(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        text = (project / DEBRIEF).read_text(encoding="utf-8")
        assert text.startswith(f"{HEADER}# Debrief\n")
        assert re.findall(r"^## (.+)$", text, re.MULTILINE) == ["Labels"]

    def test_the_debrief_lists_every_label(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        labels_text = section((project / DEBRIEF).read_text(encoding="utf-8"), "Labels")
        labels = re.findall(r"^- \*\*([^*]+)\*\*: ", labels_text, re.M)
        assert labels == [
            "Navigation",
            "Automated checks",
            "Coding standards",
            "Global AGENTS.md",
            "Tool economy",
            "No-ops",
            "Information access",
            "Stale steering",
            "Human correction",
            "Repeated work",
        ]
        route = "a bake command, else a skill, else a doc behind a pointer"
        assert re.search(rf"^- \*\*Repeated work\*\*: {route}\. ", labels_text, re.M)

    def test_the_debrief_describes_the_read_line(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        text = (project / DEBRIEF).read_text(encoding="utf-8")
        assert "`- **Read**: <files>`" in text
        assert not re.search(r"^- \*\*Read\*\*", section(text, "Labels"), re.M)

    def test_the_local_markdown_variant_says_where_notes_go_and_how_retro_archives(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        text = (project / DEBRIEF).read_text(encoding="utf-8")
        assert "`.tracker/active/<slug>/debriefs/<YYYY-MM-DD>-<NN>-<task>.md`" in text
        assert "`.tracker/archive/<YYYY-MM-DD>-<slug>.md`" in text
        retro = _section(project, "Running a retro")
        assert "from `.tracker/active/` to `.tracker/archive/`" in retro
        assert "`chore(retro): …`" in retro
        assert "`command find ~/.claude/projects -maxdepth 2 -name '<session>*.jsonl'`" in retro
        assert "no `<YYYY-MM-DD>-review.md` missed its Automated review debrief" in retro

    def test_the_retro_steps_come_in_the_design_doc_order(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        retro = _section(project, "Running a retro")
        steps = re.findall(r"^- \*\*([A-Za-z]+)\*\*: ", retro, re.MULTILINE)
        assert steps == ["Archive", "Read", "Watch", "Route", "Prune", "Report", "Close"]
        assert not re.search(r"^\d+\. ", retro, re.MULTILINE)

    def test_the_route_step_names_the_content_table_by_a_heading_of_the_file(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        route = _step(project, "Route")
        assert "the Steering map" in route
        assert '"Which home for which content" below' in route
        homes = re.findall(
            r"^- (.+?): (.+)\.$",
            _section(project, "Which home for which content"),
            re.MULTILINE,
        )
        assert ("Why a decision was made", "an ADR in `docs/adr/`") in homes
        assert (
            "A doc for internal contributors, such as how the system works now",
            "`docs/reference/`, or a module's README",
        ) in homes

    def test_the_route_step_checks_for_a_rule_already_written(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        route = _step(project, "Route")
        assert "Never add a second copy of a written rule" in route

    def test_the_prune_step_says_what_to_read_and_which_lines_to_cut(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        prune = _step(project, "Prune")
        assert "`AGENTS.md`" in prune
        assert "every Steering file an approved edit touches" in prune
        assert "the glossary entries and ADRs the spec touched" in prune
        assert "Propose cuts by the Maintenance rules" in prune
        rules = _section(project, "Maintenance rules")
        assert "Cut a line that is stale, said elsewhere" in rules
        assert "move it behind a pointer instead" in rules
        assert "Internal code is never hard to reverse" in rules
        assert "Write no amendment section, no superseded or deprecated status" in rules
        assert "Before deleting an ADR, move any reason only it holds" in rules
        assert "Never reuse an ADR number" in rules
        assert "approves each cut" in prune
        assert "names each cut" in _step(project, "Close")

    def test_the_report_step_lists_sizes_staged_copies_and_detached_files(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        report = _step(project, "Report")
        assert "size in characters" in report
        assert "before and after" in report
        assert "`ManagedFile.from_text`" in report
        assert "`.detach()`" in report

    def test_the_maintenance_rules_order_the_fixes_for_wrong_bake_text(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        rules = _section(project, "Maintenance rules")
        fixes = ["the bakebook class", "in bakelib", "staged copy", "TODO", "Detach only"]
        places = [rules.index(fix) for fix in fixes]
        assert places == sorted(places)

    def test_the_maintenance_rules_limit_hand_edits_to_editable_blocks(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        rules = _section(project, "Maintenance rules")
        assert "edit only the editable blocks by hand" in rules

    def test_a_detached_steering_md_names_no_dead_path(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class DetachedBakebook(MyBakebook):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                return {**files, STEERING: files[STEERING].detach()}

        _bake(project, "mc", "sync")
        capsys.readouterr()

        _lint(project, DetachedBakebook)

        err = strip_ansi(capsys.readouterr().err)
        assert f"{STEERING}: detached" in err
        assert "does not exist" not in err

    def test_the_map_lists_bake_rows_then_the_tracker_rows_then_the_repo_rows(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        assert _map_rows(project) == [
            "`AGENTS.md`",
            "`CODING_STANDARDS.md`",
            "`docs/agents/pstack/comment-sicko.md`",
            "`docs/agents/pstack/unslop.md`",
            "`CONTRIBUTING.md`",
            "`docs/agents/steering.md`",
            "`docs/agents/debrief.md`",
            "`docs/agents/domain.md`",
            "`GLOSSARY-MAP.md` and the glossaries it lists",
            "`docs/adr/`",
            "`bake lint`",
            "`docs/agents/issue-tracker.md`",
            "`docs/agents/triage-labels.md`",
            "`README.md`",
        ]

    def test_every_read_by_cell_names_tasks(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        steering_map = _section(project, "Steering map")
        cells = re.findall(r"^\| `[^|]+\|[^|]+\| ([^|]+?) +\|", steering_map, re.MULTILINE)
        tasks = {"Explore", "Implement", "Automated review", "Retro"}
        assert cells[0] == "Explore, Implement, Automated review, Retro"
        assert all(set(cell.split(", ")) <= tasks for cell in cells), cells

    def test_every_edit_when_cell_names_debrief_labels(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        path = project / STEERING
        _, default = _above_and_repo_rows(path.read_text(encoding="utf-8"))
        row = "| `README.md` | pointed | Explore | Navigation, Repeated work |\n"
        path.write_text(
            path.read_text(encoding="utf-8").replace(default, default + row), encoding="utf-8"
        )

        text = path.read_text(encoding="utf-8")
        labels_text = section((project / DEBRIEF).read_text(encoding="utf-8"), "Labels")
        labels = set(re.findall(r"^- \*\*([^*]+)\*\*: ", labels_text, re.M))
        cells = re.findall(r"^\| `[^|]+\|[^|]+\|[^|]+\| ([^|]+?) +\|", text, re.MULTILINE)
        assert cells[-1] == "Navigation, Repeated work"
        assert all(set(cell.split(", ")) <= labels for cell in cells), cells

    def test_edited_repo_rows_survive_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        path = project / STEERING
        _, default = _above_and_repo_rows(path.read_text(encoding="utf-8"))
        path.write_text(
            path.read_text(encoding="utf-8").replace(default, HAND_ROWS), encoding="utf-8"
        )

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert path.read_text(encoding="utf-8").endswith(HAND_ROWS)
        assert _editable(project, STEERING) == {"repo": HAND_ROWS}
        assert _map_rows(project)[-1] == "`CONTRIBUTING.md`"

    @pytest.mark.parametrize("path", ["AGENTS.md", "docs/agents/domain.md"])
    def test_the_trailing_repo_notes_block_is_gone(self, project: Path, path: str) -> None:
        _bake(project, "mc", "sync")

        assert "this repo's own notes" not in (project / path).read_text(encoding="utf-8")
        assert "repo" not in _editable(project, path)

    def test_domain_md_read_first_is_managed(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        assert "(editable) read first" not in (project / "docs/agents/domain.md").read_text(
            encoding="utf-8"
        )
        assert _editable(project, "docs/agents/domain.md") == {}


def _above_and_repo_rows(steering_text: str) -> tuple[str, str]:
    above, _, repo_rows = steering_text.rpartition("\n\n")
    return above, repo_rows


CODING_STANDARDS = "CODING_STANDARDS.md"
STANDARDS_OPENING = (
    "# CODING_STANDARDS.md\n\n"
    "Mechanical rules live in the automated checks (`bake lint --all-tiers`). "
    "This file holds the judgement calls.\n\n"
)
STANDARDS_STUB = (
    "Write here the judgement calls a review applies: each as the rule, one line of reason, "
    "and a bad and good pair where one helps.\n"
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
HAND_RULES = "## Naming\n\n- Name it `bakebook`.\n"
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


COMMENTS_DOC = "docs/agents/pstack/comment-sicko.md"
PROSE_DOC = "docs/agents/pstack/unslop.md"
COMMENTS_KEEP = "- Legal or license headers.\n"
COMMENTS_SURPRISE = "- Doc comments that define a public API contract.\n"
PROSE_PLAIN = "- 11\\. One name per thing. Repeat it.\n"


class TestCommentsAndProseDocs:
    def test_sync_writes_both_files_with_the_shared_first_line_and_no_editable_block(
        self, project: Path
    ) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        for path, title, *expected in [
            (COMMENTS_DOC, "# Comment Sicko\n", COMMENTS_KEEP, COMMENTS_SURPRISE),
            (PROSE_DOC, "# Unslop\n", PROSE_PLAIN),
        ]:
            text = (project / path).read_text(encoding="utf-8")
            assert text.startswith(HEADER + title), path
            for line in expected:
                assert line in text, path
            assert "(editable)" not in text, path
            assert _editable(project, path) == {}, path

    def test_the_two_files_hold_the_rules_of_their_kind(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        comments = (project / COMMENTS_DOC).read_text(encoding="utf-8")
        prose = (project / PROSE_DOC).read_text(encoding="utf-8")

        assert "When I am not sure a keep clause applies, the comment dies." in comments
        assert "`MUST KILL`" in comments
        assert "`MUST KILL`" not in prose
        assert "- 28\\. One idea per sentence" in prose
        assert "- 13\\. No em dashes" in prose

    @pytest.mark.parametrize(
        ("path", "line"),
        [
            (COMMENTS_DOC, "- Issue or RFC links that explain a constraint code cannot express.\n"),
            (
                PROSE_DOC,
                "- 28\\. One idea per sentence. Split a sentence the reader has to reread.\n",
            ),
        ],
    )
    def test_a_hand_edit_to_a_fixed_line_fails_lint_as_drift(
        self, project: Path, capsys: pytest.CaptureFixture, path: str, line: str
    ) -> None:
        _bake(project, "mc", "sync")
        file = project / path
        file.write_text(
            file.read_text(encoding="utf-8").replace(line, f"{line}A line of mine.\n"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert f"✗ {path}" in err
        assert "content-drift  exit 2" in err


CONTRIBUTING = "CONTRIBUTING.md"
CONTRIBUTING_FIXED = (
    "# Contributing\n\n"
    "## Read first\n\n"
    "- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.\n"
    "- Read `docs/agents/steering.md` before editing a Steering file or reviewing a diff "
    "to one.\n"
    "- Read `docs/agents/pstack/comment-sicko.md` and `docs/agents/pstack/unslop.md` before "
    "reviewing a diff.\n"
    "- Read `GLOSSARY-MAP.md` and the glossaries it lists before naming something new.\n"
    "- Read `docs/adr/` before changing a decision already made.\n\n"
    "## Setup and checks\n\n"
    '- Install the `bake` CLI once, globally: `uv tool install "bakefile[locked]"` '
    "or `mise use -g 'pipx:bakefile[extras=locked]'`.\n"
    "- Set up the repo: `bake setup-dev`.\n"
    "- Quick automated checks (before you commit): `bake lint`.\n"
    "- Automated checks (before you open a pull request): `bake lint --all-tiers`, "
    "then `bake test`.\n"
    "- Update tools and dependencies: `bake update`.\n"
    "- Every other command: `bake --help`.\n\n"
)
CONTRIBUTING_TICKETS = (
    "## Tickets\n\n"
    "Work is tracked as markdown files under `.tracker/`, committed to git. "
    "Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.\n\n"
)
CONTRIBUTING_MORE = "## More to read\n\n"
CONTRIBUTING_STUB = (
    "List here the docs only this repo has: its architecture, how to write tests, and the "
    "maintainer procedures in `docs/reference/`.\n"
)
HAND_WORKFLOW = "## Workflow\n\n- Run `make check` before a commit.\n"
HAND_CONTRIBUTING = f"# Contributing\n\n{HAND_WORKFLOW}"


class SilentTracker(BaseTicketTrackerFactory):
    factory_slot: ClassVar[str] = "ticket tracker"


class SilentTrackerBakebook(SilentTracker, BaseFactory):
    bake_manage_content = True


class LeafChecks(BaseFactory):
    def _get_pre_pr_commands(self) -> dict[str, str]:
        line = "- Checks of every leaf (before you open a pull request): `bake foreach test`."
        return {**super()._get_pre_pr_commands(), "foreach": line}


class PrePrBakebook(LeafChecks, LocalMarkdownTrackerFactory):
    bake_manage_content = True

    def _get_pre_pr_commands(self) -> dict[str, str]:
        return {**super()._get_pre_pr_commands(), "e2e": "- End-to-end tests: `bake e2e`."}


class TestContributing:
    def test_each_class_adds_its_pre_pr_commands_below_the_pre_pr_checks(
        self, project: Path
    ) -> None:
        result = _bake(project, "mc", "sync", bakebook=PrePrBakebook)

        assert result.exit_code == 0, result.output
        assert (
            "`bake lint --all-tiers`, then `bake test`.\n"
            "- Checks of every leaf (before you open a pull request): `bake foreach test`.\n"
            "- End-to-end tests: `bake e2e`.\n"
            "- Update tools and dependencies: `bake update`.\n"
        ) in (project / CONTRIBUTING).read_text(encoding="utf-8")

    def test_sync_writes_the_parts_in_order(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / CONTRIBUTING).read_text(encoding="utf-8") == (
            f"{HEADER}{CONTRIBUTING_FIXED}{CONTRIBUTING_TICKETS}{CONTRIBUTING_MORE}"
            f"{CONTRIBUTING_STUB}"
        )

    def test_an_edited_block_survives_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        path = project / CONTRIBUTING
        edited = "- Architecture: `docs/reference/architecture.md`.\n"
        path.write_text(
            path.read_text(encoding="utf-8").replace(CONTRIBUTING_STUB, edited), encoding="utf-8"
        )

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert path.read_text(encoding="utf-8").endswith(f"{CONTRIBUTING_MORE}{edited}")
        assert _editable(project, CONTRIBUTING) == {"repo": edited}

    def test_a_tracker_variant_that_fills_no_seam_gets_no_tickets_part(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=SilentTrackerBakebook)

        assert result.exit_code == 0, result.output
        text = (project / CONTRIBUTING).read_text(encoding="utf-8")
        assert text == f"{HEADER}{CONTRIBUTING_FIXED}{CONTRIBUTING_MORE}{CONTRIBUTING_STUB}"
        assert "tracker" not in text

    def test_force_keeps_a_hand_contributing_md_in_repo_without_a_second_title(
        self, project: Path
    ) -> None:
        path = project / CONTRIBUTING
        path.write_text(HAND_CONTRIBUTING, encoding="utf-8")

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code != 0
        assert forced.exit_code == 0, forced.output
        assert path.read_text(encoding="utf-8") == (
            f"{HEADER}{CONTRIBUTING_FIXED}{CONTRIBUTING_TICKETS}{CONTRIBUTING_MORE}{HAND_WORKFLOW}"
        )
        assert _editable(project, CONTRIBUTING) == {"repo": HAND_WORKFLOW}

    def test_a_second_sync_after_takeover_changes_nothing(self, project: Path) -> None:
        (project / CONTRIBUTING).write_text(HAND_CONTRIBUTING, encoding="utf-8")
        _bake(project, "mc", "sync", "--force")
        before = (project / CONTRIBUTING).read_bytes()

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / CONTRIBUTING).read_bytes() == before

    def test_the_steering_map_lists_it_as_a_pointed_bake_row(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        bake_rows, _ = _above_and_repo_rows((project / STEERING).read_text(encoding="utf-8"))
        assert re.search(r"^\| `CONTRIBUTING.md` +\| pointed \|", bake_rows, re.MULTILINE)

    def test_lint_passes_with_a_repo_row_for_the_same_file(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _repo_rows(project, CONTRIBUTING)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_lint_reports_a_hand_edit_to_a_fixed_part(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        path = project / CONTRIBUTING
        path.write_text(
            path.read_text(encoding="utf-8").replace("`bake setup-dev`", "`make setup`"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"✗ {CONTRIBUTING}" in strip_ansi(capsys.readouterr().err)


@needs_links
class TestClaudeMdLink:
    def test_sync_links_claude_md_to_agents_md(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        link = project / ".claude" / "CLAUDE.md"
        assert result.exit_code == 0, result.output
        assert ".claude/CLAUDE.md: linked to AGENTS.md" in strip_ansi(result.output)
        assert os.readlink(link) == os.path.join("..", "AGENTS.md")

    def test_dry_run_reports_the_link_and_creates_nothing(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", "--dry-run")

        assert "would link .claude/CLAUDE.md to AGENTS.md" in strip_ansi(result.output)
        assert not (project / ".claude").exists()

    def test_a_bakebook_that_drops_the_link_step_gets_no_link(self, project: Path) -> None:
        class NoLinkBakebook(MyBakebook):
            def _get_managed_sync_steps(self) -> dict[str, ManagedSyncStep]:
                steps = super()._get_managed_sync_steps()
                del steps["claude-md-link"]
                return steps

        result = _bake(project, "mc", "sync", bakebook=NoLinkBakebook)

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").exists()
        assert not (project / ".claude").exists()

    def test_a_hand_claude_md_fails_and_force_replaces_it(self, project: Path) -> None:
        (project / ".claude").mkdir()
        (project / ".claude" / "CLAUDE.md").write_text("# my own\n", encoding="utf-8")

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code == 2
        assert "bake mc sync --force" in strip_ansi(refused.output)
        assert forced.exit_code == 0, forced.output
        assert (project / ".claude" / "CLAUDE.md").is_symlink()

    def test_a_link_the_system_refuses_warns_and_sync_goes_on(self, project: Path) -> None:
        refused = OSError("symbolic link privilege not held")
        with patch.object(Path, "symlink_to", side_effect=refused):
            result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (
            ".claude/CLAUDE.md: could not link it to AGENTS.md: symbolic link privilege not held"
        ) in _plain(result.output)
        assert not (project / ".claude" / "CLAUDE.md").exists()
        assert (project / "AGENTS.md").exists()


class TestLint:
    def test_lint_reports_a_hand_edit_to_a_managed_part(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        agents = project / "AGENTS.md"
        agents.write_text(
            agents.read_text(encoding="utf-8").replace("multi-context.", "single-context."),
            encoding="utf-8",
        )

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "✗ AGENTS.md" in err
        assert "content-drift  exit 2" in err

    def test_lint_reports_a_hand_edit_to_the_shared_glossary(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync", bakebook=WithBakefileTopic)
        shared = project / SHARED
        shared.write_text(
            shared.read_text(encoding="utf-8").replace("A class that holds", "A thing that holds"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project, WithBakefileTopic)

        assert code != 0
        assert f"✗ {SHARED}" in strip_ansi(capsys.readouterr().err)

    def test_factory_lint_steps_are_listed_in_the_spaces_doc_tables(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        capsys.readouterr()
        with context(chdir=project):
            MyBakebook().lint(plan=True)

        rows = plan_rows(capsys.readouterr().out)
        documented = documented_lint_steps()
        for name in ("claude-md-link", "steering", "tracker-layout"):
            phase, tier, _ = rows[name]
            assert documented[name] == (phase, {tier}), name


STEERING_MARKDOWN = [
    (CODING_STANDARDS, "body", "a bad and good pair where one helps.\n", "## Comments"),
    (CONTRIBUTING, "repo", "the maintainer procedures in `docs/reference/`.\n", "## More to read"),
    ("GLOSSARY-MAP.md", "repo", "this repo's own terms\n", "## Contexts"),
    (STEERING, "repo", "| Navigation, Stale steering |\n", "## Steering map"),
]


class TestNoLabelComments:
    def test_synced_steering_markdown_has_no_editable_comment(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        for path, _, _, _ in STEERING_MARKDOWN:
            assert "(editable)" not in (project / path).read_text(encoding="utf-8"), path

    @pytest.mark.parametrize(
        ("path", "block", "last_line"), [case[:3] for case in STEERING_MARKDOWN]
    )
    def test_an_edit_inside_the_block_survives_a_resync(
        self, project: Path, path: str, block: str, last_line: str
    ) -> None:
        _bake(project, "mc", "sync")
        file = project / path
        before, found, after = file.read_text(encoding="utf-8").rpartition(last_line)
        assert found
        edited = f"{before}{last_line}mine\n{after}"
        file.write_text(edited, encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert file.read_text(encoding="utf-8") == edited
        assert _editable(project, path)[block].endswith(f"{last_line}mine\n")

    @pytest.mark.parametrize(("path", "fixed"), [(case[0], case[3]) for case in STEERING_MARKDOWN])
    def test_an_edit_outside_the_block_fails_lint_as_drift(
        self, project: Path, capsys: pytest.CaptureFixture, path: str, fixed: str
    ) -> None:
        _bake(project, "mc", "sync")
        file = project / path
        assert f"{fixed}\n" in file.read_text(encoding="utf-8")
        file.write_text(
            file.read_text(encoding="utf-8").replace(f"{fixed}\n", f"{fixed} of mine\n"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert f"✗ {path}" in err
        assert "content-drift  exit 2" in err


def _lint(project: Path, bakebook: type[BaseFactory] = MyBakebook) -> int:
    ctx = context(chdir=project, dry_run=False)
    with ctx, patch.object(ctx, "run"):
        return exit_code(bakebook().lint)


@needs_links
class TestLintClaudeMdLink:
    def test_a_missing_link_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        (project / ".claude" / "CLAUDE.md").unlink()
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".claude/CLAUDE.md: missing; run `bake mc sync --force`" in err
        assert re.search(r"claude-md-link +exit 2", err)

    def test_a_regular_file_fails(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        link = project / ".claude" / "CLAUDE.md"
        link.unlink()
        link.write_text("# my own\n", encoding="utf-8")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".claude/CLAUDE.md: a regular file, not a link to AGENTS.md" in err
        assert "bake mc sync --force" in err

    def test_a_link_to_another_file_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        link = project / ".claude" / "CLAUDE.md"
        link.unlink()
        link.symlink_to("../README.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".claude/CLAUDE.md: a link to ../README.md, not to AGENTS.md" in err
        assert "bake mc sync --force" in err

    def test_the_link_made_by_sync_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ claude-md-link" in strip_ansi(capsys.readouterr().err)


NOTE = "- **Navigation**: `docs/guide.md` is reached from nowhere.\n"


def _write(project: Path, path: str, text: str = "Status: ready-for-agent\n") -> None:
    file = project / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


class TestLintTracker:
    def test_an_unknown_top_level_entry_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        (project / ".tracker" / "factory").mkdir(parents=True)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ".tracker/factory: not part of the tracker layout; move it into" in err
        assert re.search(r"tracker-layout +exit 2", err)

    def test_a_gitignored_top_level_entry_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        (project / ".git" / "info" / "exclude").write_text(".tracker/tmp/\n", encoding="utf-8")
        (project / ".tracker" / "tmp").mkdir(parents=True)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_ticket_not_named_nn_slug_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/first-ticket.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/active/feat/issues/first-ticket.md: a ticket must be named NN-<slug>.md; "
            "rename it"
        ) in err

    def test_an_archived_ticket_without_a_status_line_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/archive/feat/issues/01-first.md", "# 01: First\n\nDone.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/archive/feat/issues/01-first.md: no `Status:` line; add one below the "
            "title, such as `Status: ready-for-agent`"
        ) in err

    def test_a_bold_status_line_passes(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/01-x.md", "# X\n\n**Status:** ready\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_single_archive_file_not_named_as_notes_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/archive/old-feature.md", "# Old\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/archive/old-feature.md: a single file in .tracker/archive/ must be a "
            "debrief named <YYYY-MM-DD>-<slug>.md; rename it, or move it into a spec folder"
        ) in err

    @pytest.mark.parametrize("name", ["2026-12-08-review-fix.md", "2026-12-08-02-review-fix.md"])
    def test_a_review_fix_debrief_without_a_review_debrief_fails(
        self, project: Path, capsys: pytest.CaptureFixture, name: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", NOTE)
        _write(project, f".tracker/active/feat/debriefs/{name}", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            ".tracker/active/feat/debriefs: a review-fix debrief needs the Automated review "
            "debrief it fixes; add <YYYY-MM-DD>-review.md to this folder"
        ) in err

    @pytest.mark.parametrize("review", ["2026-12-07-review.md", "2026-12-07-review-02.md"])
    def test_a_review_fix_debrief_beside_a_review_debrief_passes(
        self, project: Path, capsys: pytest.CaptureFixture, review: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, f".tracker/active/feat/debriefs/{review}", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-08-review-fix.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-08-02-review-fix.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_numbered_review_fix_needs_the_review_of_its_round(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review-fix-02.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert (
            ".tracker/active/feat/debriefs: a review-fix debrief needs the Automated review "
            "debrief it fixes; add <YYYY-MM-DD>-review-02.md to this folder"
        ) in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize("name", ["2026-12-07-review-01.md", "2026-12-07-review-fix-01.md"])
    def test_a_round_numbered_below_02_fails(
        self, project: Path, capsys: pytest.CaptureFixture, name: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, f".tracker/active/feat/debriefs/{name}", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"debriefs/{name}: a debrief must be named" in strip_ansi(capsys.readouterr().err)

    def test_every_problem_is_reported(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/stray.md")
        _write(project, ".tracker/active/feat/issues/1-x.md")
        capsys.readouterr()

        _lint(project)

        err = strip_ansi(capsys.readouterr().err)
        assert ".tracker/stray.md:" in err
        assert ".tracker/active/feat/issues/1-x.md:" in err

    def test_a_problem_prints_under_its_step_row(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/01-x.md", "# X\n\nState: ready\n")
        capsys.readouterr()

        _lint(project)

        err = strip_ansi(capsys.readouterr().err)
        assert re.search(
            r"● tracker-layout\n✗ \.tracker/active/feat/issues/01-x\.md: no `Status:` line.*\n"
            r"✗ tracker-layout +exit 2",
            err,
        ), err

    @pytest.mark.parametrize("folder", [".tracker", ".tracker/active"])
    def test_a_missing_folder_passes_the_layout_check(
        self, project: Path, capsys: pytest.CaptureFixture, folder: str
    ) -> None:
        _bake(project, "mc", "sync")
        shutil.rmtree(project / folder)
        capsys.readouterr()

        _lint(project)

        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)

    def test_hidden_files_and_folders_in_issues_are_not_tickets(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/issues/.draft.md", "# Draft\n")
        _write(project, ".tracker/active/feat/issues/assets/diagram.md", "# Diagram\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_the_managed_layout_passes(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/backlog/idea.md", "# Idea\n")
        _write(project, ".tracker/backlog/big/notes.md", "# Big\n")
        _write(project, ".tracker/.scratch/research/x.md", "# x\n")
        _write(project, ".tracker/active/feat/spec.md", "# Feat\n")
        _write(project, ".tracker/active/feat/issues/01-first.md", "# 01\n\nStatus: resolved\n")
        _write(project, ".tracker/active/feat/research/notes.md", "# r\n")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", NOTE)
        _write(project, ".tracker/archive/old/issues/12-done-thing.md", "Status: resolved\n")
        _write(project, ".tracker/archive/2026-12-07-small-fix.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)

    def test_a_tracker_holding_only_the_gitkeep_files_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        tracker = sorted(
            p.relative_to(project).as_posix() for p in (project / ".tracker").rglob("*")
        )
        assert [p for p in tracker if not p.endswith(".gitkeep")] == [
            ".tracker/active",
            ".tracker/archive",
            ".tracker/backlog",
            ".tracker/state",
            ".tracker/state/retro",
        ]
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)


def _agents_pointers(project: Path, pointers: str) -> None:
    agents = project / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace(POINTERS_STUB, pointers), encoding="utf-8"
    )


def _agents_rules(project: Path, rules: str) -> None:
    agents = project / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace(RULES_STUB, rules), encoding="utf-8"
    )


def _standards_body(project: Path, body: str) -> None:
    standards = project / CODING_STANDARDS
    standards.write_text(
        standards.read_text(encoding="utf-8").replace(STANDARDS_STUB, body), encoding="utf-8"
    )


def _repo_rows(project: Path, *files: str, load: str = "pointed") -> None:
    steering = project / "docs" / "agents" / "steering.md"
    head, _ = _above_and_repo_rows(steering.read_text(encoding="utf-8"))
    rows = "".join(f"| `{file}` | {load} | Explore | Navigation |\n" for file in files)
    steering.write_text(
        f"{head}\n\n| File | Load | Read by | Edit when |\n| - | - | - | - |\n{rows}",
        encoding="utf-8",
    )


class TestLintSteering:
    def test_a_dead_repo_path_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "- When something fails: `docs/troubleshooting/`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ("AGENTS.md: `docs/troubleshooting/` does not exist; fix the path or drop it") in err
        assert re.search(r"steering +exit 2", err)

    def test_a_dead_path_in_a_seam_line_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class DeadSeam(MyBakebook):
            def _get_agents_pointers(self) -> dict[str, str]:
                return {
                    **super()._get_agents_pointers(),
                    "troubleshooting": "- When something fails: `docs/troubleshooting/`.\n",
                }

        _bake(project, "mc", "sync", bakebook=DeadSeam)
        capsys.readouterr()

        code = _lint(project, DeadSeam)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "AGENTS.md: `docs/troubleshooting/` does not exist; fix the path or drop it" in err

    def test_a_seam_line_counts_toward_the_pushed_char_limit(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class BigSeam(MyBakebook):
            def _get_agents_rules(self) -> dict[str, str]:
                return {**super()._get_agents_rules(), "big": "x" * 6000 + "\n"}

        _bake(project, "mc", "sync", bakebook=BigSeam)
        size = len((project / "AGENTS.md").read_text(encoding="utf-8"))
        capsys.readouterr()

        code = _lint(project, BigSeam)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            f"AGENTS.md: {size:,} characters, over the limit of 6,000; cut text or move it to a "
            "pointed doc, or raise pushed_char_limit in bakefile.py"
        ) in err

    def test_a_section_heading_in_pointers_fails_naming_the_file_and_line(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "## Layout\n\n- Tickets: `.tracker/`.\n")
        line = (project / "AGENTS.md").read_text(encoding="utf-8").splitlines().index(
            "## Layout"
        ) + 1
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            f"AGENTS.md:{line}: a `##` heading in block 'pointers'; a section of its own goes "
            "in a pointed doc, with one line here"
        ) in err

    def test_a_section_heading_in_rules_fails_naming_the_file_and_line(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_rules(project, "## Grouping\n\n- Be kind.\n")
        line = (project / "AGENTS.md").read_text(encoding="utf-8").splitlines().index(
            "## Grouping"
        ) + 1
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            f"AGENTS.md:{line}: a `##` heading in block 'rules'; group rules with `###`, or move "
            "the section to a pointed doc"
        ) in err

    def test_a_section_heading_in_a_detached_agents_md_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class DetachedAgents(MyBakebook):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                return {**files, "AGENTS.md": files["AGENTS.md"].detach()}

        _bake(project, "mc", "sync")
        _write(project, ".scratch/2026-12-09-note.md", "facts\n")
        _agents_pointers(project, "## Layout\n\n- Tickets: `.tracker/`.\n")
        capsys.readouterr()

        code = _lint(project, DetachedAgents)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_sub_heading_grouping_rules_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_rules(project, "### Kindness\n\n- Be kind.\n")
        capsys.readouterr()

        assert _lint(project) == 0, strip_ansi(capsys.readouterr().err)

    def test_placeholders_commands_and_gitignored_paths_pass_in_agents_md(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        (project / ".git" / "info" / "exclude").write_text(
            "docs/tmp/\nnotes.txt\nscratch/\n", encoding="utf-8"
        )
        _agents_pointers(
            project,
            "- Tickets: `docs/<slug>/NN-<slug>.md`, `docs/*/retro/`, `docs/agents/…`.\n"
            "- Commands and code: `bake lint`, `ENV__BAKE_NAME`, `typer.Exit`, `v1.2`.\n"
            "- Scratch work: `docs/tmp/`, `notes.txt`, `scratch/today.md` (gitignored).\n",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_dead_root_file_named_bare_in_agents_md_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "- Releasing: `RELEASING.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "AGENTS.md: `RELEASING.md` does not exist; fix the path or drop it" in err

    def test_a_path_under_a_missing_top_folder_in_agents_md_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "- Architecture: `reference/architecture.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "AGENTS.md: `reference/architecture.md` does not exist; fix the path or drop it"
        ) in err

    def test_code_and_repo_names_without_a_known_extension_pass_in_agents_md(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(
            project,
            "- Upstream: `owner/repo`, `astral-sh/uv`. Code: `os.path`, `self.ctx.run`, "
            "`bake.ui.console`.\n",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_bare_names_and_names_under_another_root_pass_outside_agents_md(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(
            project,
            "docs/guide.md",
            "Bare names and other roots: `cli.py`, `bake/ui/look.py`, `owner/repo`, `os.path`.\n",
        )
        _repo_rows(project, "docs/guide.md")
        _agents_pointers(project, "- Before working: `docs/guide.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_bake_written_text_is_not_checked(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        capsys.readouterr()

        code = _lint(project)

        err = strip_ansi(capsys.readouterr().err)
        assert not (project / ".tracker" / ".scratch").exists()
        assert code == 0, err
        assert "✓ steering" in err

    def test_a_detached_managed_file_is_checked_whole(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class DetachedBakebook(MyBakebook):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                return {**files, "AGENTS.md": files["AGENTS.md"].detach()}

        _bake(project, "mc", "sync")
        _agents_pointers(project, "- When something fails: `docs/troubleshooting/`.\n")
        capsys.readouterr()

        code = _lint(project, DetachedBakebook)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "AGENTS.md: `docs/troubleshooting/` does not exist; fix the path or drop it" in err

    def test_agents_md_over_6000_characters_fails_naming_the_file_size_and_limit(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "x" * 6000 + "\n")
        size = len((project / "AGENTS.md").read_text(encoding="utf-8"))
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            f"AGENTS.md: {size:,} characters, over the limit of 6,000; cut text or move it to a "
            "pointed doc, or raise pushed_char_limit in bakefile.py"
        ) in err

    def test_coding_standards_md_over_12000_characters_fails_naming_the_file_size_and_limit(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _standards_body(project, "x" * 12000 + "\n")
        size = len((project / "CODING_STANDARDS.md").read_text(encoding="utf-8"))
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            f"CODING_STANDARDS.md: {size:,} characters, over the limit of 12,000; cut text or "
            "move it to a pointed doc, or raise standards_char_limit in bakefile.py"
        ) in err

    def test_the_character_limits_honour_the_bakefile_values(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class RoomyBakebook(MyBakebook):
            pushed_char_limit = 8000
            standards_char_limit = 14000

        _bake(project, "mc", "sync", bakebook=RoomyBakebook)
        _agents_pointers(project, "x" * 6000 + "\n")
        _standards_body(project, "x" * 12000 + "\n")
        capsys.readouterr()

        assert _lint(project, RoomyBakebook) == 0, strip_ansi(capsys.readouterr().err)
        assert _lint(project) != 0

    def test_more_than_80_short_lines_under_the_character_limit_pass(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "- A line.\n" * 200)
        capsys.readouterr()

        assert _lint(project) == 0, strip_ansi(capsys.readouterr().err)

    def test_a_dead_path_in_a_file_on_the_steering_map_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "See `docs/gone.md`.\n")
        _repo_rows(project, "docs/guide.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "docs/guide.md: `docs/gone.md` does not exist; fix the path or drop it" in err

    def test_a_dead_row_on_the_steering_map_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _repo_rows(project, "docs/gone.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "docs/agents/steering.md: `docs/gone.md` does not exist; fix the path or drop it"
        ) in err

    def test_a_file_agents_md_points_to_without_a_map_row_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "# Guide\n")
        _agents_pointers(project, "- Before working: `docs/guide.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "AGENTS.md: points to `docs/guide.md`, which has no row in the Steering map; add one "
            "to this repo's own rows in docs/agents/steering.md"
        ) in err

    def test_pointers_covered_by_the_map_pass(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "# Guide\n")
        _write(project, "docs/adr/0001-first.md", "# ADR\n")
        _write(project, "docs/reference/GLOSSARY.md", "# Glossary\n")
        glossary_map = project / "GLOSSARY-MAP.md"
        glossary_map.write_text(
            glossary_map.read_text(encoding="utf-8")
            + "- [own](./docs/reference/GLOSSARY.md): own terms\n",
            encoding="utf-8",
        )
        _repo_rows(project, "docs/guide.md")
        _agents_pointers(
            project,
            "- Read `docs/guide.md`, `docs/adr/0001-first.md`, `docs/reference/GLOSSARY.md`.\n",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_pointed_row_agents_md_does_not_reach_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "# Guide\n")
        _repo_rows(project, "docs/guide.md")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "docs/agents/steering.md: `docs/guide.md` is not reachable from AGENTS.md; add a "
            "pointer in AGENTS.md or in a file it points to, or drop the row if nothing needs "
            "the file"
        ) in err

    def test_a_third_hop_is_not_reachable(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "See `docs/deep.md`.\n")
        _write(project, "docs/deep.md", "See `docs/deeper.md`.\n")
        _write(project, "docs/deeper.md", "# Deeper\n")
        _repo_rows(project, "docs/guide.md", "docs/deep.md", "docs/deeper.md")
        _agents_pointers(project, "- Before working: `docs/guide.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "`docs/deeper.md` is not reachable from AGENTS.md" in err
        assert "`docs/guide.md` is not reachable" not in err
        assert "`docs/deep.md` is not reachable" not in err

    def test_rows_reached_in_one_or_two_hops_pass(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "See `docs/deep.md`.\n")
        _write(project, "docs/deep.md", "# Deep\n")
        _repo_rows(project, "docs/guide.md", "docs/deep.md")
        _agents_pointers(project, "- Before working: `docs/guide.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize("load", ["pushed", "skill", "check"])
    def test_unreached_rows_that_are_not_pointed_pass(
        self, project: Path, capsys: pytest.CaptureFixture, load: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, "docs/guide.md", "# Guide\n")
        _repo_rows(project, "docs/guide.md", load=load)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_gitignored_pushed_row_with_no_file_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        (project / ".git" / "info" / "exclude").write_text("docs/local.md\n", encoding="utf-8")
        _repo_rows(project, "docs/local.md", load="pushed")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_relative_paths_in_agents_md_are_not_checked(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_pointers(project, "- Upstream docs: `../sibling/README.md`, `./notes/`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_tracker_variant_with_no_debriefs_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync", bakebook=SilentTrackerBakebook)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", "Prose.\n")
        capsys.readouterr()

        code = _lint(project, SilentTrackerBakebook)

        err = strip_ansi(capsys.readouterr().err)
        assert code == 0, err
        assert "✓ steering" in err

    def test_valid_debriefs_pass(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", NOTE * 10)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review-02.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-review-fix-02.md", NOTE)
        _write(project, ".tracker/archive/old/debriefs/2026-12-06-review.md", NOTE)
        _write(project, ".tracker/archive/old/debriefs/2026-12-06-03-review-fix.md", NOTE)
        _write(project, ".tracker/archive/2026-12-07-small-fix.md", f"{NOTE}\n{NOTE}")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_long_debrief_passes(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        long_note = f"- **No-ops**: {'x' * 300}\n"
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-implement.md", long_note * 20)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_a_debrief_with_a_read_line_and_repeated_work_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        files = ", ".join(f"`docs/reference/page-{n:02}.md`" for n in range(10))
        _write(
            project,
            ".tracker/active/feat/debriefs/2026-12-07-01-implement.md",
            f"{NOTE * 9}- **Repeated work**: ran `uv lock` then `bake mc sync` by hand.\n"
            f"- **Read**: {files}\n",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(
        ("path", "text", "problem"),
        [
            (
                ".tracker/active/feat/debriefs/notes.md",
                NOTE,
                ".tracker/active/feat/debriefs/notes.md: a debrief must be named "
                "<YYYY-MM-DD>-<NN>-<task>.md, <YYYY-MM-DD>-<task>.md, or "
                "<YYYY-MM-DD>-review-<NN>.md or <YYYY-MM-DD>-review-fix-<NN>.md with <NN> "
                "from 02, <task> one of "
                "implement, review, review-fix, follow-up; rename it",
            ),
            (
                ".tracker/archive/old/debriefs/2026-12-07-01-implement.md",
                "- **Gotcha**: a fact.\n",
                ".tracker/archive/old/debriefs/2026-12-07-01-implement.md:1: unknown label "
                "`Gotcha`; use a label from the Labels list in docs/agents/debrief.md",
            ),
            (
                ".tracker/archive/2026-12-07-small-fix.md",
                "Some prose.\n",
                ".tracker/archive/2026-12-07-small-fix.md:1: not a `- **<Label>**: <fact>` "
                "line; rewrite it as one",
            ),
            (
                ".tracker/active/feat/debriefs/2026-12-07-01-implement.md",
                "- **Read**: `CODING_STANDARDS.md`\n- **Read**: `docs/agents/steering.md`\n",
                ".tracker/active/feat/debriefs/2026-12-07-01-implement.md:2: a second `Read` "
                "line; list every file on one",
            ),
        ],
    )
    def test_bad_debriefs_fail_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture, path: str, text: str, problem: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, path, text)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert problem in strip_ansi(capsys.readouterr().err)
