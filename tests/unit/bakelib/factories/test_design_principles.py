import subprocess
from pathlib import Path
from typing import ClassVar

import pytest

from bake.ui.logger import strip_ansi
from bakelib import BaseFactory, DesignPrinciplesFactory, LocalMarkdownTrackerFactory
from tests.unit.bakelib.factories.utils import (
    HEADER,
    STEERING,
    MyBakebook,
    _bake,
    _editable,
    _lint,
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
        assert f"{HOME}\n## Docs beside the code\n" in steering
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


def _git(project: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)


@pytest.fixture
def synced(project: Path, capsys: pytest.CaptureFixture) -> Path:
    _bake(project, "mc", "sync", bakebook=First)
    _git(project, "init", "-q")
    capsys.readouterr()
    return project


def _lint_error(
    project: Path, capsys: pytest.CaptureFixture, bakebook: type[BaseFactory] = First
) -> str:
    code = _lint(project, bakebook)
    err = strip_ansi(capsys.readouterr().err)
    assert (code != 0) == ("exit 2" in err), err
    return err if code else ""


class TestLint:
    def test_a_tracked_readme_with_principles_and_no_pointer_fails(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, AREA_README, AREA_PRINCIPLES)
        _git(synced, "add", AREA_README)

        err = _lint_error(synced, capsys)

        assert UNREACHED in " ".join(err.split())
        assert "design-principles" in err

    def test_a_readme_agents_md_points_to_passes(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, AREA_README, AREA_PRINCIPLES)
        _git(synced, "add", AREA_README)
        agents = synced / "AGENTS.md"
        agents.write_text(
            agents.read_text(encoding="utf-8").replace(
                POINTER, f"{POINTER}- Read `{AREA_README}` before changing a job.\n"
            ),
            encoding="utf-8",
        )

        assert UNREACHED not in " ".join(_lint_error(synced, capsys).split())

    @pytest.mark.parametrize(
        "text", ["# Jobs\n\n```markdown\n## Principles\n```\n", "# Jobs\n\n### Principles\n"]
    )
    def test_a_readme_without_the_heading_passes(
        self, synced: Path, capsys: pytest.CaptureFixture, text: str
    ) -> None:
        _write(synced, AREA_README, text)
        _git(synced, "add", AREA_README)

        assert _lint_error(synced, capsys) == ""

    def test_an_untracked_readme_passes(self, synced: Path, capsys: pytest.CaptureFixture) -> None:
        _write(synced, AREA_README, AREA_PRINCIPLES)

        assert _lint_error(synced, capsys) == ""

    def test_a_tracked_readme_deleted_from_disk_passes(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, AREA_README, AREA_PRINCIPLES)
        _git(synced, "add", AREA_README)
        (synced / AREA_README).unlink()

        assert _lint_error(synced, capsys) == ""

    def test_a_folder_with_no_git_repo_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync", bakebook=First)
        _write(project, AREA_README, AREA_PRINCIPLES)
        capsys.readouterr()

        assert _lint_error(project, capsys) == ""

    def test_without_the_class_no_readme_is_checked(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _git(project, "init", "-q")
        _write(project, AREA_README, AREA_PRINCIPLES)
        _git(project, "add", AREA_README)
        capsys.readouterr()

        assert _lint_error(project, capsys, MyBakebook) == ""

    def test_a_doc_over_the_budget_fails_until_the_setting_is_raised(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class Raised(First):
            principles_char_limit: ClassVar[int] = 7000

        doc = synced / DOC
        text = doc.read_text(encoding="utf-8").replace(RULES_STUB, "")
        doc.write_text(text + "x" * (6000 - len(text)) + "\n", encoding="utf-8")

        err = " ".join(_lint_error(synced, capsys).split())
        assert (
            f"{DOC}: 6,001 characters, over the limit of 6,000; cut text or move it to a pointed "
            "doc, or raise principles_char_limit in bakefile.py"
        ) in err
        assert _lint_error(synced, capsys, Raised) == ""
