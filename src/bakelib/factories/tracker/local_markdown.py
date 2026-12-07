from pathlib import Path
from typing import ClassVar

from bake.utils.exceptions import BakebookError
from bakelib.factories.core import TICKET_TRACKER, BaseTicketTrackerFactory
from bakelib.factories.steering import Load, SteeringRow
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import LintStep, LintSteps
from bakelib.utils import Fetch

from .layout import check_tracker_layout, retro_notes_files

ISSUE_TRACKER_MD = "docs/agents/issue-tracker.md"
LOCAL_TRACKER = "Local markdown under `.tracker/` (committed), never `.scratch/`"
SEE_ISSUE_TRACKER_MD = f"See `{ISSUE_TRACKER_MD}`."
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
RETRO_NOTES_LOCATION = Path(__file__).parent / "retro-notes-location.md"
RETRO_READ_STEPS = Path(__file__).parent / "retro-read-steps.md"
GITHUB_ISSUES = Path(__file__).parent / "github-issues.md"
LOCAL_INTRO = """\
# Issue tracker: local markdown in `.tracker/`

Specs and tickets live as markdown files in `.tracker/`, committed to git.
"""
GITHUB_INTRO = """\
# Issue tracker: local markdown in `.tracker/`, GitHub on request

Specs and tickets live as markdown files in `.tracker/`, committed to git. Use GitHub Issues on \
`{{ bakefile.github_issues_repo }}` only when the user explicitly asks for a GitHub issue.
"""


class LocalMarkdownTrackerFactory(BaseTicketTrackerFactory):
    factory_slot: ClassVar[str] = TICKET_TRACKER

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ISSUE_TRACKER_MD: ManagedFile(__package__, "local-markdown-issue-tracker.md")
            .insert("intro", self._get_issue_tracker_intro())
            .take_over_hand_file(),
            "docs/agents/triage-labels.md": ManagedFile(
                __package__, "local-markdown-triage-labels.md"
            ).take_over_hand_file(),
        }

    def _get_issue_tracker_intro(self) -> str:
        return LOCAL_INTRO

    def _get_lint_steps(self) -> LintSteps:
        layout = LintStep(check_tracker_layout, tier="fast", at="pre-format", parallel=True)
        return super()._get_lint_steps().add(self._if_managed({"tracker-layout": layout}))

    def _get_issue_tracker_skill(self) -> str | None:
        return f"{LOCAL_TRACKER}. {SEE_ISSUE_TRACKER_MD}"

    def _get_triage_labels_skill(self) -> str | None:
        return (
            "Default vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, "
            "`ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`."
        )

    def _get_tracker_steering_rows(self) -> list[SteeringRow]:
        return [*super()._get_tracker_steering_rows(), *STEERING_ROWS]

    def _get_retro_notes_location(self) -> str | None:
        return RETRO_NOTES_LOCATION.read_text(encoding="utf-8")

    def _get_retro_read_steps(self) -> str | None:
        return RETRO_READ_STEPS.read_text(encoding="utf-8")

    def _get_retro_notes_files(self) -> list[Path]:
        return retro_notes_files(Path.cwd())


# Unfinished: frozen until the grilling in .tracker/backlog/github-tracker-steering.md.
class LocalMarkdownWithGitHubTrackerFactory(LocalMarkdownTrackerFactory):
    github_issues_repo: ClassVar[str | None] = None
    prs_as_requests: ClassVar[bool] = False

    def _check_bakebook(self) -> None:
        super()._check_bakebook()
        if not self.github_issues_repo:
            raise BakebookError(
                f"{type(self).__qualname__}: set github_issues_repo to the repo GitHub issues "
                "go to, such as 'owner/repo'"
            )

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        github = f"\n{GITHUB_ISSUES.read_text(encoding='utf-8').rstrip()}\n"
        issue_tracker = files[ISSUE_TRACKER_MD].insert("other_trackers", github)
        return {**files, ISSUE_TRACKER_MD: issue_tracker}

    def _get_issue_tracker_intro(self) -> str:
        return GITHUB_INTRO

    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        return {
            **super()._get_managed_values(fetch),
            "github_issues_repo": self.github_issues_repo or "",
            "prs_as_requests": "yes" if self.prs_as_requests else "no",
        }

    def _get_issue_tracker_skill(self) -> str | None:
        return (
            f"{LOCAL_TRACKER}; GitHub Issues on `{{{{ bakefile.github_issues_repo }}}}` only "
            f"when I ask for it. {SEE_ISSUE_TRACKER_MD}"
        )
