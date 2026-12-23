from pathlib import Path
from typing import ClassVar

from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import LintStep, LintSteps

from .core import REFERENCE_FOLDER, FactoryPart
from .steering import Load, SteeringRow
from .steering_check import CharLimit, check_design_principles

DESIGN_PRINCIPLES_MD = f"{REFERENCE_FOLDER}/design-principles.md"
RULES_BLOCK = "rules"
POINTER = (
    f"- Read `{DESIGN_PRINCIPLES_MD}` before grilling, writing a spec, or choosing an approach "
    "for a feature or bug fix."
)
STEERING_ROW = SteeringRow(
    f"`{DESIGN_PRINCIPLES_MD}`", Load.POINTED, "Explore", "Human correction, Stale steering"
)
CONTENT_HOME = (
    f"- A design rule that holds in two or more areas: `{DESIGN_PRINCIPLES_MD}`. "
    "A rule for one area: the Principles section of its README."
)
RETRO_PRUNE_STEP = (
    f"- **Prune the design principles**: read the whole `{DESIGN_PRINCIPLES_MD}` in every retro. "
    "Propose cutting a rule that is stale, that a lint step or test now enforces, or that "
    "`CODING_STANDARDS.md` or an ADR already says. Propose moving a rule back to its area's "
    "README when only one area still uses it, and an area rule in when a second area needs it. "
    "The maintainer approves each edit. This doc has a size budget too, so the Report step also "
    "gives its size in characters before and after the edits."
)


class DesignPrinciplesFactory(FactoryPart):
    principles_char_limit: ClassVar[int] = 6000

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            DESIGN_PRINCIPLES_MD: ManagedFile(
                __package__, "design-principles.md"
            ).take_over_hand_file(into=RULES_BLOCK),
        }

    def _get_agents_pointers(self) -> dict[str, str]:
        return {**super()._get_agents_pointers(), "design-principles": POINTER}

    def _get_steering_rows(self) -> list[SteeringRow]:
        return [*super()._get_steering_rows(), STEERING_ROW]

    def _get_content_homes(self) -> dict[str, str]:
        return {**super()._get_content_homes(), "design-principles": CONTENT_HOME}

    def _get_retro_prune_steps(self) -> dict[str, str]:
        return {**super()._get_retro_prune_steps(), "design-principles": RETRO_PRUNE_STEP}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        check = LintStep(
            self._check_design_principles,
            tier="fast",
            at="pre-format",
            parallel=True,
            help="Check the design principles' budget and the pointers to each area's",
        )
        return (
            super()._get_lint_steps(**options).add(self._if_managed({"design-principles": check}))
        )

    def _check_design_principles(self) -> None:
        limit = CharLimit("principles_char_limit", self.principles_char_limit)
        check_design_principles(Path.cwd(), DESIGN_PRINCIPLES_MD, limit)
