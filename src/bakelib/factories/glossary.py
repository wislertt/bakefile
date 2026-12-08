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

    def with_term(self, term: GlossaryTerm) -> Self:
        if any(t.name == term.name for t in self.terms):
            terms = tuple(term if t.name == term.name else t for t in self.terms)
        else:
            terms = (*self.terms, term)
        return replace(self, terms=terms)

    def without_term(self, name: str) -> Self:
        if all(t.name != name for t in self.terms):
            raise ValueError(f"glossary topic {self.name!r} has no term {name!r}")
        return replace(self, terms=tuple(t for t in self.terms if t.name != name))


def render_topic(topic: GlossaryTopic) -> str:
    parts = [f"## {topic.name}", *([topic.intro] if topic.intro else [])]
    parts += [_render_term(term) for term in topic.terms]
    return "\n" + "\n\n".join(parts) + "\n"


def _render_term(term: GlossaryTerm) -> str:
    avoid = f"\n_Avoid_: {term.avoid}" if term.avoid else ""
    return f"**{term.name}**:\n{term.definition}{avoid}"


BAKEFILE_TOPIC = GlossaryTopic(
    "Bakefile",
    intro=(
        "The words for this repo's `bakefile.py` and the files bake manages. The rest of "
        "bakefile's vocabulary is on its docs site, https://bakefile.wisl.dev."
    ),
    terms=(
        GlossaryTerm(
            "Bakebook",
            "A class that holds commands and variables, so tasks can be composed, inherited and "
            "reused. A `bakefile.py` exposes one.",
            avoid="recipe, task class, bake book",
        ),
        GlossaryTerm(
            "Space",
            "A reusable Bakebook for one concern or project type, such as a Python library or "
            "the Factory, which a repo's Bakebook builds on to get its commands and files.",
            avoid="recipe, template, plugin",
        ),
        GlossaryTerm(
            "Managed file",
            "A file a Space writes from its template, the same in every repo that uses the "
            "Space; the repo edits only its editable blocks, and bake reverts any other edit.",
            avoid="generated file, template file",
        ),
        GlossaryTerm(
            "Editable block",
            "A marked part of a managed file whose content the repo owns, kept across "
            "template upgrades.",
            avoid="hole, editable (as a noun), region",
        ),
        GlossaryTerm(
            "Managed block",
            "A part of a managed file that bake writes, from the template's own text or "
            "through a template hook; bake reverts a hand edit to it.",
        ),
    ),
)

FACTORY_TOPIC = GlossaryTopic(
    "Factory",
    terms=(
        GlossaryTerm(
            "Factory",
            "The automated pipeline that turns tickets into merged pull requests through agent "
            "runs with no human driving, built from swappable parts such as the ticket tracker, "
            "git host, runner and orchestrator. Setting one up in a project starts with the "
            "files that tell agents how the project works.",
            avoid="software factory (in names), agent pipeline, orchestrator (one part of a "
            "factory)",
        ),
        GlossaryTerm(
            "Factory slot",
            "One swappable part of a Factory, filled by a variant listed in the bakebook's "
            "bases. bakelib has one, the ticket tracker, which takes exactly one variant.",
            avoid="plugin, adapter, component, provider, service",
        ),
        GlossaryTerm(
            "Ticket tracker",
            "The Factory slot where tickets live, and the factory's human interface: humans "
            "schedule work by filing tickets and talk to agents in their comments.",
            avoid="issue tracker",
        ),
        GlossaryTerm(
            "Steering file",
            "A file that directs an agent's work in a repo, loaded into every context or reached "
            "through a pointer.",
            avoid="context file, instructions file",
        ),
        GlossaryTerm(
            "Steering map",
            "The table listing each Steering file, when it loads, which task reads it, and which "
            "findings mean editing it.",
        ),
        GlossaryTerm(
            "Retro notes",
            "Facts a run records for a later retro, committed with its work.",
            avoid="session log, retro comment",
        ),
    ),
)
