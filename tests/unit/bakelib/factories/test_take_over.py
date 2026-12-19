from pathlib import Path

from tests.unit.bakelib.factories.utils import (
    HAND_AGENTS,
    HAND_INTRO,
    HAND_POINTERS,
    HEADER,
    POINTERS_TITLE_NOTE,
    RULES_NOTE,
    _agents_md,
    _bake,
    _editable,
    _plain,
)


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
