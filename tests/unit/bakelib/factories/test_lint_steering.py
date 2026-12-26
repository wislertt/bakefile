import re
import subprocess
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from tests.unit.bakelib.factories.utils import (
    NOTE,
    POINTERS_STUB,
    RULES_STUB,
    MyBakebook,
    SilentTrackerBakebook,
    _bake,
    _lint,
    _repo_rows,
    _standards_body,
    _write,
)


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
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-follow-up-02.md", NOTE)
        _write(project, ".tracker/active/feat/debriefs/2026-12-07-01-follow-up-02.md", NOTE)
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

    def test_a_debrief_with_a_read_line_and_a_set_line_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        files = ", ".join(f"`docs/reference/page-{n:02}.md`" for n in range(10))
        _write(
            project,
            ".tracker/active/feat/debriefs/2026-12-07-01-implement.md",
            f"{NOTE * 9}- **Slow**: ran `uv lock` then `bake mc sync` by hand.\n"
            "- **Set**: 3 tasks, 4 workers, 1 restarted, 2 review rounds at most on one task\n"
            f"- **Read**: {files}\n",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(
        "label", ["Global AGENTS.md", "Tool economy", "No-ops", "Repeated work"]
    )
    def test_a_debrief_with_a_retired_label_passes(
        self, project: Path, capsys: pytest.CaptureFixture, label: str
    ) -> None:
        _bake(project, "mc", "sync")
        _write(project, ".tracker/archive/2026-12-07-small-fix.md", f"- **{label}**: a fact.\n")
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
                "<YYYY-MM-DD>-<NN>-<task>.md, <YYYY-MM-DD>-<task>.md, or, for a later round the "
                "same day, <YYYY-MM-DD>-review-<NN>.md, <YYYY-MM-DD>-review-fix-<NN>.md or "
                "<YYYY-MM-DD>-[<NN>-]follow-up-<NN>.md with the last <NN> from 02, <task> one of "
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
            (
                ".tracker/archive/2026-12-07-small-fix.md",
                "- **Set**: 1 tasks\n- **Set**: 2 tasks\n",
                ".tracker/archive/2026-12-07-small-fix.md:2: a second `Set` line; keep one",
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
