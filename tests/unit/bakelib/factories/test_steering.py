import re
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from tests.unit.bakelib.factories.utils import (
    HEADER,
    STEERING,
    MyBakebook,
    _above_and_repo_rows,
    _bake,
    _editable,
    _lint,
)
from tests.utils.markdown import section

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
        close = _step(project, "Close")
        assert "every debrief that landed since the retro first listed them" in close
        assert "`Declined: <YYYY-MM-DD>, <reason>`" in close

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
