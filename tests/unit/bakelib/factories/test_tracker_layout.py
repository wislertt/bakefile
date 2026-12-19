from pathlib import Path

import pytest

from bakelib import (
    BaseFactory,
)
from tests.unit.bakelib.factories.utils import (
    MyBakebook,
    _bake,
    _editable,
)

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
