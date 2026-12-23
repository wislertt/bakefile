from pathlib import Path

import pytest

from bakelib import BaseFactory, DesignPrinciplesFactory, LocalMarkdownTrackerFactory
from tests.unit.bakelib.factories.utils import (
    HEADER,
    STEERING,
    _bake,
    _editable,
    _write,
)

DOC = "docs/reference/design-principles.md"
POINTER = (
    f"- Read `{DOC}` before grilling, writing a spec, or choosing an approach for a feature "
    "or bug fix.\n"
)
HOME = (
    f"- A design rule that holds in two or more areas: `{DOC}`. "
    "A rule for one area: the Principles section of its README.\n"
)
RETRO_STEP = f"- **Prune the design principles**: read the whole `{DOC}`"
RULES_STUB = (
    "Write each rule under a `###` heading: the rule, one line of reason, "
    "and the areas it holds in.\n"
)
OWN_RULE = "### Ports first\n\nName the port. It keeps swaps cheap. Areas: api, jobs.\n"
AREA_README = "src/jobs/README.md"
AREA_PRINCIPLES = "# Jobs\n\n## Principles\n\n- One queue per job.\n"
UNREACHED = (
    f"{AREA_README}: has a `## Principles` section and no pointer in AGENTS.md; add a line "
    f'such as "Read `{AREA_README}` before <case>" there'
)


class First(DesignPrinciplesFactory, LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class Between(LocalMarkdownTrackerFactory, DesignPrinciplesFactory, BaseFactory):
    bake_manage_content = True


class Last(LocalMarkdownTrackerFactory, BaseFactory, DesignPrinciplesFactory):
    bake_manage_content = True


def _read(project: Path, path: str) -> str:
    return (project / path).read_text(encoding="utf-8")


def _map_rows(steering: str) -> dict[str, list[str]]:
    rows = [line for line in steering.splitlines() if line.startswith("| `")]
    cells = [[cell.strip() for cell in row.strip("|").split("|")] for row in rows]
    return {file: rest for file, *rest in cells}


class TestSync:
    @pytest.mark.parametrize("bakebook", [First, Between, Last])
    def test_writes_the_doc_and_what_leads_to_it_in_any_base_order(
        self, project: Path, bakebook: type[BaseFactory]
    ) -> None:
        result = _bake(project, "mc", "sync", bakebook=bakebook)

        assert result.exit_code == 0, result.output
        doc = _read(project, DOC)
        assert doc.startswith(f"{HEADER}# Design principles\n")
        assert doc.endswith(f"\n## Rules\n\n{RULES_STUB}")
        assert POINTER in _read(project, "AGENTS.md")
        steering = _read(project, STEERING)
        rows = _map_rows(steering)
        assert rows[f"`{DOC}`"] == ["pointed", "Explore", "Human correction, Stale steering"]
        assert "`docs/agents/issue-tracker.md`" in rows
        assert f"{HOME}\n## Steering map\n" in steering
        prune, step, report = (
            steering.index(text) for text in ("- **Prune**", RETRO_STEP, "- **Report**")
        )
        assert prune < step < report

    def test_without_the_class_nothing_names_the_doc(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=First)
        with_class = _read(project, STEERING)
        _bake(project, "mc", "sync")

        assert not (project / DOC).exists()
        assert DOC not in _read(project, "AGENTS.md")
        steering = _read(project, STEERING)
        assert DOC not in steering
        assert "\n\n\n" not in steering
        added = set(with_class.splitlines()) - set(steering.splitlines())
        assert all(DOC in line for line in added if not line.startswith("|"))

    def test_a_second_sync_keeps_the_repo_rules(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=First)
        edited = _read(project, DOC).replace(RULES_STUB, OWN_RULE)
        (project / DOC).write_text(edited, encoding="utf-8")

        result = _bake(project, "mc", "sync", bakebook=First)

        assert result.exit_code == 0, result.output
        assert _read(project, DOC) == edited
        assert _editable(project, DOC) == {"rules": OWN_RULE}

    def test_a_forced_takeover_keeps_a_hand_written_doc_in_the_rules(self, project: Path) -> None:
        _write(project, DOC, OWN_RULE)

        result = _bake(project, "mc", "sync", "--force", bakebook=First)

        assert result.exit_code == 0, result.output
        assert _read(project, DOC).endswith(f"\n## Rules\n\n{OWN_RULE}")
        assert _editable(project, DOC) == {"rules": OWN_RULE}
