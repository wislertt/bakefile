import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseFactory,
    LocalMarkdownTrackerFactory,
    LocalMarkdownWithGitHubTrackerFactory,
)
from bakelib.factories import GlossaryTerm, GlossaryTopic
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import ManagedSyncStep
from tests.utils.cli import exit_code
from tests.utils.stepped import documented_lint_steps, plan_rows

HEADER = '<!-- managed by bakefile; edit only the parts marked "editable" -->\n\n'
SKILLS = (
    "## Agent skills\n\n### Issue tracker\n\n"
    "Local markdown under `.tracker/` (committed), never `.scratch/`. "
    "See `docs/agents/issue-tracker.md`.\n\n"
    "### Triage labels\n\n"
    "Default vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, "
    "`wontfix`). See `docs/agents/triage-labels.md`.\n\n"
    "### Domain docs\n\n"
    "Multi-context: `GLOSSARY-MAP.md` lists this repo's own glossaries and the Shared glossary, "
    "which bake manages; add new terms to this repo's own glossary. "
    "See `docs/agents/domain.md`.\n\n"
    "### Steering files\n\n"
    "Read `CODING_STANDARDS.md` before writing code or reviewing a diff. "
    'For a retro (`/retro` or any retrospective), follow "Running a retro" in '
    "`docs/agents/steering.md` instead of a skill's default of reviewing the current session. "
    "After an Implement, Automated review or review-fix run, write Retro notes as "
    "`docs/agents/steering.md` says before you open a PR or resolve a ticket. "
    "Read that file too before editing a Steering file.\n"
)
BODY_MARKER = '<!-- (editable) this repo\'s own instructions, down to "Agent skills" -->\n\n'
HAND_BODY = "# AGENTS.md\n\nMy repo does things.\n\n## Working rules\n\n- Be kind.\n"
needs_links = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows makes links only in developer mode"
)


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class GitHubBakebook(BaseFactory, LocalMarkdownWithGitHubTrackerFactory):
    bake_manage_content = True
    github_issues_repo = "acme/widgets"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _bake(project: Path, *args: str, bakebook: type[BaseFactory] = MyBakebook) -> Result:
    obj = context(chdir=project).obj
    return CliRunner().invoke(bakebook()._app, list(args), obj=obj)


def _editable(project: Path, path: str) -> dict[str, str]:
    lock = tomllib.loads((project / "bake.lock").read_text())["managed-content"]
    return lock[path].get("editable", {})


class TestSync:
    def test_writes_agents_md_with_a_stub_body_and_the_agent_skills_section(
        self, project: Path
    ) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text() == (
            f"{HEADER}{BODY_MARKER}# AGENTS.md\n\n"
            "Say what this repo is, what to read before working, and how to work in it.\n\n"
            f"{SKILLS}"
        )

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

        text = (project / path).read_text()
        assert text.startswith(HEADER + title)
        assert expected in text

    def test_github_issues_are_not_mentioned_by_the_local_markdown_variant(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        for path in ["AGENTS.md", "docs/agents/issue-tracker.md"]:
            assert "GitHub" not in (project / path).read_text(), path

    def test_a_second_sync_changes_nothing(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert "CLAUDE.md" not in strip_ansi(result.output)
        assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before

    def test_edited_body_survives_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        agents = project / "AGENTS.md"
        agents.write_text(agents.read_text().replace("Say what this repo is", "We bake"))

        _bake(project, "mc", "sync")

        assert "We bake, what to read" in agents.read_text()
        assert _editable(project, "AGENTS.md")["body"].startswith("# AGENTS.md\n\nWe bake")


class TestTakeOver:
    def test_force_keeps_a_hand_agents_md_in_body(self, project: Path) -> None:
        (project / "AGENTS.md").write_text(f"{HAND_BODY}\n## Agent skills\n\nMy own skills.\n")

        result = _bake(project, "mc", "sync", "--force")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text() == f"{HEADER}{BODY_MARKER}{HAND_BODY}\n{SKILLS}"
        assert _editable(project, "AGENTS.md") == {"body": HAND_BODY}

    def test_force_keeps_a_hand_agents_md_put_where_bake_wrote_one(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        (project / "AGENTS.md").write_text(HAND_BODY)

        result = _bake(project, "mc", "sync", "--force")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text() == f"{HEADER}{BODY_MARKER}{HAND_BODY}\n{SKILLS}"

    def test_a_hand_agents_md_matching_the_template_is_taken_over_without_force(
        self, project: Path
    ) -> None:
        (project / "AGENTS.md").write_text(f"{HAND_BODY}\n{SKILLS}")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "AGENTS.md").read_text() == f"{HEADER}{BODY_MARKER}{HAND_BODY}\n{SKILLS}"

    def test_hand_docs_agents_files_gain_only_the_header(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        written = {
            path: (project / path).read_text()
            for path in ["docs/agents/issue-tracker.md", "docs/agents/triage-labels.md"]
        }
        (project / "bake.lock").unlink()
        for path, text in written.items():
            (project / path).write_text(text.removeprefix(HEADER))

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        for path, text in written.items():
            assert (project / path).read_text() == text, path


class TestGitHubOnRequest:
    def test_agents_md_names_the_configured_repo_once(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=GitHubBakebook)

        assert result.exit_code == 0, result.output
        agents = (project / "AGENTS.md").read_text()
        assert (
            "### Issue tracker\n\nLocal markdown under `.tracker/` (committed), never `.scratch/`; "
            "GitHub Issues on `acme/widgets` only when I ask for it. "
            "See `docs/agents/issue-tracker.md`.\n\n### Triage labels\n"
        ) in agents
        assert agents.count("### Issue tracker") == 1

    def test_issue_tracker_md_carries_the_gh_commands_for_the_configured_repo(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync", bakebook=GitHubBakebook)

        text = (project / "docs/agents/issue-tracker.md").read_text()
        assert text.startswith(
            f"{HEADER}# Issue tracker: local markdown in `.tracker/`, GitHub on request\n"
        )
        assert "Use GitHub Issues on `acme/widgets` only when the user explicitly asks" in text
        assert "and confirm it is `acme/widgets`." in text
        assert "- **Create an issue**: `gh issue create" in text
        assert "- `.tracker/backlog/<slug>.md`:" in text

    def test_a_hand_issue_tracker_md_gains_only_the_header(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=GitHubBakebook)
        path = project / "docs/agents/issue-tracker.md"
        written = path.read_text()
        (project / "bake.lock").unlink()
        path.write_text(written.removeprefix(HEADER))

        result = _bake(project, "mc", "sync", bakebook=GitHubBakebook)

        assert result.exit_code == 0, result.output
        assert path.read_text() == written

    def test_triage_labels_md_is_the_local_one(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=GitHubBakebook)
        github = (project / "docs/agents/triage-labels.md").read_text()
        (project / "docs/agents/triage-labels.md").unlink()

        _bake(project, "mc", "sync", "--force")

        assert (project / "docs/agents/triage-labels.md").read_text() == github


ISSUE_TRACKER = "docs/agents/issue-tracker.md"
TRIAGE_LABELS = "docs/agents/triage-labels.md"


class GitHubRequestsBakebook(GitHubBakebook):
    prs_as_requests = True


class TestTrackerLayout:
    @pytest.mark.parametrize("bakebook", [MyBakebook, GitHubBakebook])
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
            "a retro moves every completed spec from `active/` to `archive/`",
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

        assert expected in (project / ISSUE_TRACKER).read_text()

    @pytest.mark.parametrize("bakebook", [MyBakebook, GitHubBakebook])
    @pytest.mark.parametrize(
        "gone",
        ["delete `.tracker/<feature-slug>/`", "until a spec takes it", "(editable)"],
    )
    def test_the_old_rules_and_editable_blocks_are_gone(
        self, project: Path, bakebook: type[BaseFactory], gone: str
    ) -> None:
        _bake(project, "mc", "sync", bakebook=bakebook)

        for path in [ISSUE_TRACKER, TRIAGE_LABELS]:
            assert gone not in (project / path).read_text(), path
            assert _editable(project, path) == {}, path

    def test_triage_labels_md_ends_with_the_status_note(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        text = (project / TRIAGE_LABELS).read_text()
        assert text.endswith("these are `Status:` values; `resolved` is the terminal state.\n")

    @pytest.mark.parametrize(
        ("bakebook", "value"), [(GitHubBakebook, "no"), (GitHubRequestsBakebook, "yes")]
    )
    def test_prs_as_requests_renders_the_bakefile_value(
        self, project: Path, bakebook: type[BaseFactory], value: str
    ) -> None:
        result = _bake(project, "mc", "sync", bakebook=bakebook)

        assert result.exit_code == 0, result.output
        assert f"**PRs as a request surface: {value}.**" in (project / ISSUE_TRACKER).read_text()

    @pytest.mark.parametrize("bakebook", [GitHubBakebook, GitHubRequestsBakebook])
    def test_a_second_github_sync_changes_nothing(
        self, project: Path, bakebook: type[BaseFactory]
    ) -> None:
        _bake(project, "mc", "sync", bakebook=bakebook)
        before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}

        result = _bake(project, "mc", "sync", bakebook=bakebook)

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before


SHARED = "docs/reference/SHARED-GLOSSARY.md"


def _topics(project: Path) -> list[str]:
    return re.findall(r"^## (.+)$", (project / SHARED).read_text(), re.MULTILINE)


def _terms(project: Path, topic: str) -> list[str]:
    text = (project / SHARED).read_text()
    section = text.split(f"\n## {topic}\n", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\*\*(.+)\*\*:$", section, re.MULTILINE)


class TestSharedGlossary:
    def test_writes_the_default_topics_with_their_terms(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        text = (project / SHARED).read_text()
        assert text.startswith(f"{HEADER}# Shared glossary\n")
        assert "Add new terms to this repo's own glossary" in text
        assert _topics(project) == ["Bakefile", "Factory"]
        assert _terms(project, "Bakefile") == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
        ]
        assert _terms(project, "Factory") == [
            "Factory",
            "Factory slot",
            "Ticket tracker",
            "Steering file",
            "Steering map",
            "Retro notes",
        ]
        assert "https://bakefile.wisl.dev" in text.split("\n## Bakefile\n", 1)[1]

    def test_with_term_replaces_a_term_of_the_same_name_in_place(self, project: Path) -> None:
        sharper = GlossaryTerm("Space", "A Space, as this repo says it.", avoid="mixin")

        class Sharper(MyBakebook):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                return [t.with_term(sharper) for t in super()._get_glossary_topics()[:1]]

        _bake(project, "mc", "sync", bakebook=Sharper)

        assert _terms(project, "Bakefile") == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
        ]
        assert "**Space**:\nA Space, as this repo says it.\n_Avoid_: mixin\n\n**Managed" in (
            (project / SHARED).read_text()
        )

    def test_with_term_appends_a_new_term_and_without_term_removes_one(self, project: Path) -> None:
        class Adjusted(MyBakebook):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                bakefile, factory = super()._get_glossary_topics()
                return [
                    bakefile.without_term("Space"),
                    factory.with_term(GlossaryTerm("Factory task", "One kind of agent run.")),
                ]

        _bake(project, "mc", "sync", bakebook=Adjusted)

        assert _terms(project, "Bakefile") == ["Bakebook", "Managed file", "Editable block"]
        assert _terms(project, "Factory") == [
            "Factory",
            "Factory slot",
            "Ticket tracker",
            "Steering file",
            "Steering map",
            "Retro notes",
            "Factory task",
        ]
        assert (
            (project / SHARED).read_text().endswith("**Factory task**:\nOne kind of agent run.\n")
        )

    def test_without_term_of_a_missing_term_fails(self) -> None:
        topic = GlossaryTopic("Mine", terms=(GlossaryTerm("Widget", "A thing."),))

        with pytest.raises(ValueError, match="glossary topic 'Mine' has no term 'Gadget'"):
            topic.without_term("Gadget")

    def test_a_child_factory_adds_a_topic_through_super(self, project: Path) -> None:
        class ChildFactory(MyBakebook):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                mine = GlossaryTopic(
                    "Billing",
                    intro="Words for money.",
                    terms=(GlossaryTerm("Invoice", "A request for payment.", avoid="bill"),),
                )
                return [*super()._get_glossary_topics(), mine]

        _bake(project, "mc", "sync", bakebook=ChildFactory)

        assert _topics(project) == ["Bakefile", "Factory", "Billing"]
        assert (
            (project / SHARED)
            .read_text()
            .endswith(
                "## Billing\n\nWords for money.\n\n**Invoice**:\nA request for payment.\n"
                "_Avoid_: bill\n"
            )
        )

    def test_an_override_without_super_drops_a_topic(self, project: Path) -> None:
        class NoBakefileTopic(MyBakebook):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                return [t for t in super()._get_glossary_topics() if t.name != "Bakefile"]

        _bake(project, "mc", "sync", bakebook=NoBakefileTopic)

        assert _topics(project) == ["Factory"]


MAP_HEAD = (
    "# Glossary Map\n\n## Contexts\n\n"
    "- [Shared glossary](./docs/reference/SHARED-GLOSSARY.md): the terms every repo built with "
    "the bakefile Factory shares, managed by bake; add new terms to one of this repo's own "
    "glossaries below, never to it\n\n"
    "<!-- (editable) this repo's own glossaries -->\n\n"
)
HAND_MAP_ENTRIES = (
    "- `<vault>/repos/a/GLOSSARY.md`: the a repo\n- `<vault>/repos/b/GLOSSARY.md`: the b repo\n"
)


class TestGlossaryMap:
    def test_lists_the_shared_glossary_then_the_root_glossary(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "GLOSSARY-MAP.md").read_text() == (
            f"{HEADER}{MAP_HEAD}- [GLOSSARY.md](./GLOSSARY.md): this repo's own terms\n"
        )

    def test_never_writes_the_repo_glossary(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        assert not (project / "GLOSSARY.md").exists()

    def test_edited_entries_survive_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        (project / "GLOSSARY-MAP.md").write_text(f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}")

        _bake(project, "mc", "sync")

        assert (project / "GLOSSARY-MAP.md").read_text() == f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}"
        assert _editable(project, "GLOSSARY-MAP.md") == {"repo": HAND_MAP_ENTRIES}

    def test_force_keeps_the_entries_of_an_existing_map(self, project: Path) -> None:
        hand = f"# Glossary Map\n\n## Contexts\n\n{HAND_MAP_ENTRIES}"
        (project / "GLOSSARY-MAP.md").write_text(hand)

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code == 2
        assert forced.exit_code == 0, forced.output
        assert (project / "GLOSSARY-MAP.md").read_text() == f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}"


STEERING = "docs/agents/steering.md"
STEERING_HEADING = "| File | Load | Read by | Edit when |"
HAND_ROWS = (
    "| File              | Load    | Read by   | Edit when  |\n"
    "| ----------------- | ------- | --------- | ---------- |\n"
    "| `CONTRIBUTING.md` | pointed | Implement | Navigation |\n"
)


def _map_rows(project: Path) -> list[str]:
    text = (project / STEERING).read_text().split("\n## Steering map\n", 1)[1]
    return re.findall(r"^\| (`[^`]+`[^|]*?) +\|", text, re.MULTILINE)


class TestSteering:
    def test_sync_writes_steering_md_with_its_sections_in_order(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        text = (project / STEERING).read_text()
        assert text.startswith(f"{HEADER}# Steering files\n")
        headings = re.findall(r"^## (.+)$", text, re.MULTILINE)
        assert headings == ["Maintenance rules", "Retro notes", "Running a retro", "Steering map"]
        assert "`writing-for-agents`" in text.split("\n## Retro notes\n", 1)[0]

    def test_retro_notes_list_every_label(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        section = (project / STEERING).read_text().split("\n## Retro notes\n", 1)[1]
        labels = re.findall(r"^\| ([A-Z][A-Za-z. -]+?) +\|", section.split("\n## ")[0], re.M)
        assert labels == [
            "Label",
            "Navigation",
            "Automated checks",
            "Coding standards",
            "Global AGENTS.md",
            "Tool economy",
            "No-ops",
            "Information access",
            "Stale steering",
            "Human correction",
        ]

    def test_the_local_markdown_variant_says_where_notes_go_and_how_retro_archives(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        text = (project / STEERING).read_text()
        assert "`.tracker/active/<slug>/retro/<YYYY-MM-DD>-<NN>-<task>.md`" in text
        assert "`.tracker/archive/<YYYY-MM-DD>-<slug>.md`" in text
        retro = text.split("\n## Running a retro\n", 1)[1].split("\n## ")[0]
        assert "from `.tracker/active/` to `.tracker/archive/`" in retro
        assert "`chore(retro): …`" in retro
        assert "no `<YYYY-MM-DD>-review.md` missed its Automated review notes" in retro

    def test_the_map_lists_bake_rows_then_the_tracker_rows_then_the_repo_rows(
        self, project: Path
    ) -> None:
        _bake(project, "mc", "sync")

        assert _map_rows(project) == [
            "`AGENTS.md`",
            "`CODING_STANDARDS.md`",
            "`docs/agents/steering.md`",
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

        text = (project / STEERING).read_text().split("\n## Steering map\n", 1)[1]
        cells = re.findall(r"^\| `[^|]+\|[^|]+\| ([^|]+?) +\|", text, re.MULTILINE)
        tasks = {"Explore", "Implement", "Automated review", "Retro"}
        assert cells[0] == "Explore, Implement, Automated review, Retro"
        assert all(set(cell.split(", ")) <= tasks for cell in cells), cells

    def test_the_github_variant_has_the_same_tracker_rows(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=GitHubBakebook)

        rows = _map_rows(project)
        assert rows[-3:] == [
            "`docs/agents/issue-tracker.md`",
            "`docs/agents/triage-labels.md`",
            "`README.md`",
        ]

    def test_edited_repo_rows_survive_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        path = project / STEERING
        default = _editable_default_rows(path.read_text())
        path.write_text(path.read_text().replace(default, HAND_ROWS))

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert path.read_text().endswith(HAND_ROWS)
        assert _editable(project, STEERING) == {"repo": HAND_ROWS}
        assert _map_rows(project)[-1] == "`CONTRIBUTING.md`"

    def test_agents_md_points_to_steering_md(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        agents = (project / "AGENTS.md").read_text()
        steering = agents.split("\n### Steering files\n\n", 1)[1]
        assert (
            'For a retro (`/retro` or any retrospective), follow "Running a retro" in '
            "`docs/agents/steering.md` instead of a skill's default of reviewing the current "
            "session."
        ) in steering
        assert "Read that file too before editing a Steering file." in steering
        assert "write Retro notes as `docs/agents/steering.md` says" in steering
        assert "before you open a PR or resolve a ticket" in steering

    def test_agents_md_points_to_coding_standards_md(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        agents = (project / "AGENTS.md").read_text()
        steering = agents.split("\n### Steering files\n\n", 1)[1]
        assert "Read `CODING_STANDARDS.md` before writing code or reviewing a diff." in steering

    @pytest.mark.parametrize("path", ["AGENTS.md", "docs/agents/domain.md"])
    def test_the_trailing_repo_notes_block_is_gone(self, project: Path, path: str) -> None:
        _bake(project, "mc", "sync")

        assert "this repo's own notes" not in (project / path).read_text()
        assert "repo" not in _editable(project, path)

    def test_domain_md_read_first_is_managed(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        assert "(editable) read first" not in (project / "docs/agents/domain.md").read_text()
        assert _editable(project, "docs/agents/domain.md") == {}

    def test_the_shared_glossary_has_the_steering_terms(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        assert _terms(project, "Factory")[-3:] == ["Steering file", "Steering map", "Retro notes"]


def _editable_default_rows(text: str) -> str:
    return text.split("<!-- (editable) this repo's own rows -->\n\n", 1)[1]


CODING_STANDARDS = "CODING_STANDARDS.md"
STANDARDS_MARKER = '<!-- (editable) this repo\'s own standards, down to "Steering files" -->\n\n'
STANDARDS_STEERING = (
    "## Steering files\n\n"
    "A diff that changes a Steering file is reviewed against `docs/agents/steering.md`.\n"
)
HAND_STANDARDS = "# CODING_STANDARDS.md\n\n## Naming\n\n- Name it `bakebook`.\n"


class TestCodingStandards:
    def test_sync_writes_a_stub_body_and_the_steering_files_section(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / CODING_STANDARDS).read_text() == (
            f"{HEADER}{STANDARDS_MARKER}# CODING_STANDARDS.md\n\n"
            "Write here the judgement calls review applies; mechanical rules belong in "
            "the lint command.\n\n"
            f"{STANDARDS_STEERING}"
        )

    def test_force_keeps_a_hand_coding_standards_md_in_body(self, project: Path) -> None:
        path = project / CODING_STANDARDS
        path.write_text(HAND_STANDARDS)

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code != 0
        assert forced.exit_code == 0, forced.output
        assert path.read_text() == (
            f"{HEADER}{STANDARDS_MARKER}{HAND_STANDARDS}\n{STANDARDS_STEERING}"
        )
        assert _editable(project, CODING_STANDARDS) == {"body": HAND_STANDARDS}

    def test_a_second_sync_after_takeover_changes_nothing(self, project: Path) -> None:
        (project / CODING_STANDARDS).write_text(HAND_STANDARDS)
        _bake(project, "mc", "sync", "--force")
        before = (project / CODING_STANDARDS).read_bytes()

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / CODING_STANDARDS).read_bytes() == before

    def test_lint_reports_a_hand_edit_to_the_steering_files_section(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        path = project / CODING_STANDARDS
        path.write_text(path.read_text().replace("is reviewed against", "may skip"))
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"✗ {CODING_STANDARDS}" in strip_ansi(capsys.readouterr().err)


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
        (project / ".claude" / "CLAUDE.md").write_text("# my own\n")

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code == 2
        assert "bake mc sync --force" in strip_ansi(refused.output)
        assert forced.exit_code == 0, forced.output
        assert (project / ".claude" / "CLAUDE.md").is_symlink()


class TestLint:
    def test_lint_reports_a_hand_edit_to_a_managed_part(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        agents = project / "AGENTS.md"
        agents.write_text(agents.read_text().replace("Multi-context:", "Single-context:"))

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "✗ AGENTS.md" in err
        assert "content-drift  exit 2" in err

    def test_lint_reports_a_hand_edit_to_the_shared_glossary(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        shared = project / SHARED
        shared.write_text(shared.read_text().replace("A class that holds", "A thing that holds"))
        capsys.readouterr()

        code = _lint(project)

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
            checkpoint, tier, _ = rows[name]
            assert documented[name] == (checkpoint, {tier}), name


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
        link.write_text("# my own\n")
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
    file.write_text(text)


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
        (project / ".git" / "info" / "exclude").write_text(".tracker/tmp/\n")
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
            ".tracker/archive/old-feature.md: a single file in .tracker/archive/ must be Retro "
            "notes named <YYYY-MM-DD>-<slug>.md; rename it, or move it into a spec folder"
        ) in err

    def test_every_problem_is_reported(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/stray.md")
        _write(project, ".tracker/active/feat/issues/1-x.md")
        capsys.readouterr()

        _lint(project)

        err = strip_ansi(capsys.readouterr().err)
        assert ".tracker/stray.md:" in err
        assert ".tracker/active/feat/issues/1-x.md:" in err

    def test_the_managed_layout_passes(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/backlog/idea.md", "# Idea\n")
        _write(project, ".tracker/backlog/big/notes.md", "# Big\n")
        _write(project, ".tracker/.scratch/research/x.md", "# x\n")
        _write(project, ".tracker/active/feat/spec.md", "# Feat\n")
        _write(project, ".tracker/active/feat/issues/01-first.md", "# 01\n\nStatus: resolved\n")
        _write(project, ".tracker/active/feat/research/notes.md", "# r\n")
        _write(project, ".tracker/active/feat/retro/2026-12-07-01-implement.md", NOTE)
        _write(project, ".tracker/archive/old/issues/12-done-thing.md", "Status: resolved\n")
        _write(project, ".tracker/archive/2026-12-07-small-fix.md", NOTE)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)

    def test_a_repo_with_no_tracker_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0
        assert "✓ tracker-layout" in strip_ansi(capsys.readouterr().err)


AGENTS_STUB = "Say what this repo is, what to read before working, and how to work in it.\n"


def _agents_body(project: Path, body: str) -> None:
    agents = project / "AGENTS.md"
    agents.write_text(agents.read_text().replace(AGENTS_STUB, body))


def _repo_rows(project: Path, *files: str, load: str = "pointed") -> None:
    steering = project / "docs" / "agents" / "steering.md"
    marker = "<!-- (editable) this repo's own rows -->\n\n"
    head, _, _ = steering.read_text().partition(marker)
    rows = "".join(f"| `{file}` | {load} | Explore | Navigation |\n" for file in files)
    steering.write_text(
        f"{head}{marker}| File | Load | Read by | Edit when |\n| - | - | - | - |\n{rows}"
    )


class TestLintSteering:
    def test_a_dead_repo_path_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_body(project, "- When something fails: `docs/troubleshooting/`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert ("AGENTS.md: `docs/troubleshooting/` does not exist; fix the path or drop it") in err
        assert re.search(r"steering +exit 2", err)

    def test_placeholders_commands_and_gitignored_paths_pass_in_agents_md(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        (project / ".git" / "info" / "exclude").write_text("docs/tmp/\nnotes.txt\nscratch/\n")
        _agents_body(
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
        _agents_body(project, "- GitHub Actions caching: `CONTRIBUTING.md`.\n")
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "AGENTS.md: `CONTRIBUTING.md` does not exist; fix the path or drop it" in err

    def test_a_path_under_a_missing_top_folder_in_agents_md_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_body(project, "- Architecture: `reference/architecture.md`.\n")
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
        _agents_body(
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
        _agents_body(project, "- Before working: `docs/guide.md`.\n")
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
        assert not (project / "docs" / "adr").exists()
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
        _agents_body(project, "- When something fails: `docs/troubleshooting/`.\n")
        capsys.readouterr()

        code = _lint(project, DetachedBakebook)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "AGENTS.md: `docs/troubleshooting/` does not exist; fix the path or drop it" in err

    def test_agents_md_over_80_lines_fails_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _agents_body(project, "- A line.\n" * 80)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert re.search(
            r"AGENTS\.md: \d+ lines, over the 80-line limit for a pushed Steering file; move "
            r"detail into a pointed doc, or raise pushed_line_limit in bakefile\.py",
            err,
        )

    def test_the_line_limit_honours_the_bakefile_value(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class RoomyBakebook(MyBakebook):
            pushed_line_limit = 200

        _bake(project, "mc", "sync", bakebook=RoomyBakebook)
        _agents_body(project, "- A line.\n" * 80)
        capsys.readouterr()

        assert _lint(project, RoomyBakebook) == 0, strip_ansi(capsys.readouterr().err)
        assert _lint(project) != 0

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
        _agents_body(project, "- Before working: `docs/guide.md`.\n")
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
            glossary_map.read_text() + "- [own](./docs/reference/GLOSSARY.md): own terms\n"
        )
        _repo_rows(project, "docs/guide.md")
        _agents_body(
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
        _agents_body(project, "- Before working: `docs/guide.md`.\n")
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
        _agents_body(project, "- Before working: `docs/guide.md`.\n")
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

    def test_valid_retro_notes_pass(self, project: Path, capsys: pytest.CaptureFixture) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/active/feat/retro/2026-12-07-01-implement.md", NOTE * 10)
        _write(project, ".tracker/active/feat/retro/2026-12-07-review.md", NOTE)
        _write(project, ".tracker/archive/old/retro/2026-12-06-03-review-fix.md", NOTE)
        _write(project, ".tracker/archive/2026-12-07-small-fix.md", f"{NOTE}\n{NOTE}")
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(
        ("path", "text", "problem"),
        [
            (
                ".tracker/active/feat/retro/notes.md",
                NOTE,
                ".tracker/active/feat/retro/notes.md: Retro notes must be named "
                "<YYYY-MM-DD>-<NN>-<task>.md or <YYYY-MM-DD>-<task>.md, <task> one of "
                "implement, review, review-fix; rename it",
            ),
            (
                ".tracker/archive/old/retro/2026-12-07-01-implement.md",
                "- **Gotcha**: a fact.\n",
                ".tracker/archive/old/retro/2026-12-07-01-implement.md:1: unknown label "
                "`Gotcha`; use a label from the Retro notes table in docs/agents/steering.md",
            ),
            (
                ".tracker/archive/2026-12-07-small-fix.md",
                "Some prose.\n",
                ".tracker/archive/2026-12-07-small-fix.md:1: not a `- **<Label>**: <fact>` "
                "line; rewrite it as one",
            ),
            (
                ".tracker/active/feat/retro/2026-12-07-01-implement.md",
                NOTE * 11,
                ".tracker/active/feat/retro/2026-12-07-01-implement.md: 11 lines, over the "
                "limit of 10; keep the facts that matter most",
            ),
            (
                ".tracker/active/feat/retro/2026-12-07-01-implement.md",
                f"- **No-ops**: {'x' * 190}\n",
                ".tracker/active/feat/retro/2026-12-07-01-implement.md:1: 204 characters, over "
                "the limit of 200; shorten it",
            ),
        ],
    )
    def test_bad_retro_notes_fail_naming_the_fix(
        self, project: Path, capsys: pytest.CaptureFixture, path: str, text: str, problem: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, path, text)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert problem in strip_ansi(capsys.readouterr().err)
