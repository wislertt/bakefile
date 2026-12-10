from dataclasses import dataclass, replace
from typing import Self


@dataclass(frozen=True)
class GlossaryTerm:
    name: str
    definition: str
    avoid: str | None = None


@dataclass(frozen=True)
class GlossaryTopic:
    name: str
    terms: tuple[GlossaryTerm, ...] = ()
    intro: str | None = None

    def with_terms(self, *terms: GlossaryTerm) -> Self:
        result = list(self.terms)
        for term in terms:
            index = next((i for i, t in enumerate(result) if t.name == term.name), None)
            if index is None:
                result.append(term)
            else:
                result[index] = term
        return replace(self, terms=tuple(result))

    def without_terms(self, *names: str) -> Self:
        known = {t.name for t in self.terms}
        missing = [name for name in names if name not in known]
        if missing:
            raise ValueError(f"glossary topic {self.name!r} has no term {missing[0]!r}")
        return replace(self, terms=tuple(t for t in self.terms if t.name not in names))


def render_topic(topic: GlossaryTopic) -> str:
    parts = [f"## {topic.name}", *([topic.intro] if topic.intro else [])]
    parts += [_render_term(term) for term in topic.terms]
    return "\n" + "\n\n".join(parts) + "\n"


def _render_term(term: GlossaryTerm) -> str:
    avoid = f"\n_Avoid_: {term.avoid}" if term.avoid else ""
    return f"**{term.name}**:\n{term.definition}{avoid}"


BAKEBOOK = GlossaryTerm(
    "Bakebook",
    "A class that holds commands and variables, so tasks can be composed, inherited and "
    "reused. A `bakefile.py` exposes one.",
    avoid="recipe, task class, bake book",
)
SPACE = GlossaryTerm(
    "Space",
    "A reusable Bakebook for one concern or project type, such as a Python library or "
    "the Factory, which a repo's Bakebook builds on to get its commands and files.",
    avoid="recipe, template, plugin",
)
MANAGED_FILE = GlossaryTerm(
    "Managed file",
    "A file bake writes from a template, the same in every repo that uses it; the repo edits "
    "only its editable blocks, and bake reverts any other edit.",
    avoid="generated file, template file",
)
EDITABLE_BLOCK = GlossaryTerm(
    "Editable block",
    "A marked part of a managed file whose content the repo owns, kept across template upgrades.",
    avoid="hole, editable (as a noun), region",
)
MANAGED_BLOCK = GlossaryTerm(
    "Managed block",
    "A part of a managed file that bake writes, from the template's own text or "
    "through a template hook; bake reverts a hand edit to it.",
)
FACTORY = GlossaryTerm(
    "Factory",
    "The automated pipeline that turns tickets into merged pull requests through agent "
    "runs with no human driving, built from swappable parts such as the ticket tracker, "
    "git host, runner and orchestrator.",
    avoid="software factory (in names), agent pipeline, orchestrator (one part of a factory)",
)
FACTORY_SLOT = GlossaryTerm(
    "Factory slot",
    "One swappable part of a Factory, filled by a variant listed in the bakebook's "
    "bases. bakelib has one, the ticket tracker, which takes exactly one variant.",
    avoid="plugin, adapter, component, provider, service",
)
TICKET_TRACKER = GlossaryTerm(
    "Ticket tracker",
    "Where tickets live, and the factory's human interface: humans schedule work by filing "
    "tickets and talk to agents in their comments.",
)
STEERING_FILE = GlossaryTerm(
    "Steering file",
    "A file that directs an agent's work in a repo, loaded into every context or reached "
    "through a pointer.",
    avoid="context file, instructions file",
)
STEERING_MAP = GlossaryTerm(
    "Steering map",
    "The table listing each Steering file, when it loads, which task reads it, and which "
    "findings mean editing it.",
)
DEBRIEF = GlossaryTerm(
    "Debrief",
    "Facts a run records for a later retro, committed with its work.",
    avoid="retro notes, session log, learnings",
)

FACTORY_TERMS = (FACTORY, TICKET_TRACKER, STEERING_FILE, STEERING_MAP, DEBRIEF)

BAKEFILE_TOPIC = GlossaryTopic(
    "Bakefile",
    intro=(
        "The words for this repo's `bakefile.py` and the files bake manages. The rest of "
        "bakefile's vocabulary is on its docs site, https://bakefile.wisl.dev."
    ),
    terms=(BAKEBOOK, SPACE, MANAGED_FILE, EDITABLE_BLOCK, MANAGED_BLOCK),
)
