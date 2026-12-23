from collections.abc import Mapping
from dataclasses import astuple, dataclass
from enum import StrEnum

AGENTS_MD = "AGENTS.md"
AGENTS_INTRO = "intro"
AGENTS_POINTERS = "pointers"
AGENTS_RULES = "rules"
CODING_STANDARDS_MD = "CODING_STANDARDS.md"
CONTRIBUTING_MD = "CONTRIBUTING.md"
GLOSSARY_MAP = "GLOSSARY-MAP.md"
STEERING_MD = "docs/agents/steering.md"
DEBRIEF_MD = "docs/agents/debrief.md"
PSTACK_DIR = "docs/agents/pstack"
COMMENTS_MD = f"{PSTACK_DIR}/comment-sicko.md"
PROSE_MD = f"{PSTACK_DIR}/unslop.md"
PSTACK_LICENSE_MD = f"{PSTACK_DIR}/LICENSE.md"
# a heading that opens a section of the repo's own, not a line under bake's
SECTION_HEADING = "## "
HEADINGS = ("File", "Load", "Read by", "Edit when")
_STALE_STEERING = "Stale steering"
_IMPLEMENT_AND_REVIEW_TASKS = "Implement, Automated review"
_CODING_STANDARDS_FINDINGS = f"Coding standards, {_STALE_STEERING}"
_NAVIGATION_FINDINGS = f"Navigation, {_STALE_STEERING}"
DEBRIEF_LABELS = {
    "Navigation": "an `AGENTS.md` pointer or a doc",
    "Automated checks": "the lint command, a hook or CI",
    "Coding standards": "`CODING_STANDARDS.md`",
    "Global AGENTS.md": "move a line out of `AGENTS.md`",
    "Tool economy": "a quieter command, or an oversized doc behind a pointer",
    "No-ops": "delete the line",
    "Information access": "access to logs or a service",
    _STALE_STEERING: "fix the wrong or outdated line",
    "Human correction": (
        "the label it reveals, from a maintainer's review comment or correction in chat. "
        "A reviewer agent's finding takes the label of its fix instead"
    ),
    "Repeated work": (
        "a bake command, else a skill, else a doc behind a pointer. Report the steps the run "
        "did by hand; the retro spots the repeats across debriefs"
    ),
}


class Load(StrEnum):
    PUSHED = "pushed"
    POINTED = "pointed"
    SKILL = "skill"
    CHECK = "check"


def holds_section_heading(text: str) -> bool:
    return any(line.startswith(SECTION_HEADING) for line in text.splitlines())


@dataclass(frozen=True)
class SteeringRow:
    file: str
    load: Load
    read_by: str
    edit_when: str


def render_rows(rows: list[SteeringRow]) -> str:
    return render_table(HEADINGS, [astuple(row) for row in rows])


def render_debrief_labels(labels: Mapping[str, str] = DEBRIEF_LABELS) -> str:
    return "".join(f"- **{label}**: {routes}.\n" for label, routes in labels.items())


def render_table(headings: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    cells = [headings, *rows]
    widths = [max(len(line[i]) for line in cells) for i in range(len(headings))]
    lines = [_line(line, widths) for line in cells]
    lines.insert(1, _line(tuple("-" * width for width in widths), widths))
    return "".join(f"{line}\n" for line in lines) + "\n"


def _line(cells: tuple[str, ...], widths: list[int]) -> str:
    return (
        "| "
        + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True))
        + " |"
    )


BAKE_ROWS = [
    SteeringRow(
        "`AGENTS.md`",
        Load.PUSHED,
        "Explore, Implement, Automated review, Retro",
        "Navigation, Global AGENTS.md, Tool economy, No-ops, Stale steering",
    ),
    SteeringRow(
        "`CODING_STANDARDS.md`",
        Load.POINTED,
        _IMPLEMENT_AND_REVIEW_TASKS,
        _CODING_STANDARDS_FINDINGS,
    ),
    SteeringRow(
        f"`{COMMENTS_MD}`",
        Load.POINTED,
        "Automated review",
        _CODING_STANDARDS_FINDINGS,
    ),
    SteeringRow(
        f"`{PROSE_MD}`",
        Load.POINTED,
        "Automated review",
        _CODING_STANDARDS_FINDINGS,
    ),
    SteeringRow(
        f"`{CONTRIBUTING_MD}`",
        Load.POINTED,
        "Explore, Implement",
        _NAVIGATION_FINDINGS,
    ),
    SteeringRow(f"`{STEERING_MD}`", Load.POINTED, "Retro", _STALE_STEERING),
    SteeringRow(
        f"`{DEBRIEF_MD}`",
        Load.POINTED,
        "Implement, Automated review, Retro",
        _STALE_STEERING,
    ),
    SteeringRow("`docs/agents/domain.md`", Load.POINTED, "Explore", _NAVIGATION_FINDINGS),
    SteeringRow(
        "`GLOSSARY-MAP.md` and the glossaries it lists",
        Load.POINTED,
        "Explore, Implement",
        _NAVIGATION_FINDINGS,
    ),
    SteeringRow("`docs/adr/`", Load.POINTED, "Explore, Retro", "Human correction, Stale steering"),
    SteeringRow("`bake lint`", Load.CHECK, _IMPLEMENT_AND_REVIEW_TASKS, "Automated checks"),
]
