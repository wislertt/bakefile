from pathlib import Path
from typing import ClassVar

from bakelib.factories.core import TICKET_TRACKER_SLOT, BaseTicketTrackerFactory, kept_folders
from bakelib.factories.steering import Load, SteeringRow
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import LintStep, LintSteps

from .layout import KEPT_FOLDERS, TRACKER, check_tracker_layout, debrief_files

ISSUE_TRACKER_MD = "docs/agents/issue-tracker.md"
TRIAGE_LABELS_MD = "docs/agents/triage-labels.md"
STEERING_ROWS = [
    SteeringRow(
        f"`{ISSUE_TRACKER_MD}`",
        Load.POINTED,
        "Explore, Implement, Retro",
        "Navigation, Stale steering",
    ),
    SteeringRow(f"`{TRIAGE_LABELS_MD}`", Load.POINTED, "Explore", "Stale steering"),
]
DEBRIEF_LOCATION = Path(__file__).parent / "debrief-location.md"
RETRO_READ_STEPS = Path(__file__).parent / "retro-read-steps.md"
LOCAL_INTRO = """\
# Issue tracker: local markdown in `.tracker/`

Specs and tickets live as markdown files in `.tracker/`, committed to git.
"""
ISSUE_TRACKER_SKILL = (
    "- **Issue tracker**: markdown files in `.tracker/` (committed), not `.scratch/`. "
    f"Read `{ISSUE_TRACKER_MD}` before reading or writing a spec or ticket."
)
TRIAGE_LABELS_SKILL = (
    f"- **Triage labels**: canonical names, unchanged. Read `{TRIAGE_LABELS_MD}` "
    "before labelling a ticket."
)


class LocalMarkdownTrackerFactory(BaseTicketTrackerFactory):
    factory_slot: ClassVar[str] = TICKET_TRACKER_SLOT

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ISSUE_TRACKER_MD: ManagedFile(__package__, "local-markdown-issue-tracker.md")
            .insert("intro", self._get_issue_tracker_intro())
            .take_over_hand_file(),
            TRIAGE_LABELS_MD: ManagedFile(
                __package__, "local-markdown-triage-labels.md"
            ).take_over_hand_file(),
            **kept_folders(*(f"{TRACKER}/{folder}" for folder in KEPT_FOLDERS)),
        }

    def _get_issue_tracker_intro(self) -> str:
        return LOCAL_INTRO

    def _get_lint_steps(self, **options: object) -> LintSteps:
        layout = LintStep(
            check_tracker_layout,
            tier="fast",
            at="pre-format",
            parallel=True,
            help="Check the folders and files in .tracker/",
        )
        return super()._get_lint_steps(**options).add(self._if_managed({"tracker-layout": layout}))

    def _get_agents_skills(self) -> dict[str, str]:
        return {
            **super()._get_agents_skills(),
            "issue-tracker": ISSUE_TRACKER_SKILL,
            "triage-labels": TRIAGE_LABELS_SKILL,
        }

    def _get_contributing_tickets(self) -> str | None:
        return (
            "Work is tracked as markdown files under `.tracker/`, committed to git. "
            f"Read `{ISSUE_TRACKER_MD}` before reading or writing a spec or ticket."
        )

    def _get_tracker_steering_rows(self) -> list[SteeringRow]:
        return [*super()._get_tracker_steering_rows(), *STEERING_ROWS]

    def _get_debrief_location(self) -> str | None:
        return DEBRIEF_LOCATION.read_text(encoding="utf-8")

    def _get_retro_read_steps(self) -> str | None:
        return RETRO_READ_STEPS.read_text(encoding="utf-8")

    def _get_debrief_files(self) -> list[Path]:
        return debrief_files(Path.cwd())
