from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Self


@dataclass(frozen=True)
class GlossaryTerm:
    name: str
    definition: str
    avoid: str = ""


@dataclass(frozen=True)
class GlossaryTopic:
    name: str
    terms: tuple[GlossaryTerm, ...] = ()

    def with_term(self, term: GlossaryTerm) -> Self:
        if any(t.name == term.name for t in self.terms):
            return replace(
                self, terms=tuple(term if t.name == term.name else t for t in self.terms)
            )
        return replace(self, terms=(*self.terms, term))

    def without_term(self, name: str) -> Self:
        if not any(t.name == name for t in self.terms):
            raise KeyError(f"glossary topic {self.name!r} has no term {name!r}")
        return replace(self, terms=tuple(t for t in self.terms if t.name != name))


@dataclass(frozen=True)
class GlossaryContext:
    name: str
    path: str
    description: str = ""
    topics: tuple[GlossaryTopic, ...] = ()


FACTORY_TOPIC = GlossaryTopic(
    "Factory",
    (
        GlossaryTerm(
            "Factory",
            "The automated pipeline that turns **Tickets** into merged pull requests through "
            "agent runs with no human driving, built from swappable parts such as the ticket "
            "tracker, git host, runner and orchestrator.",
            "software factory (in names), agent pipeline",
        ),
        GlossaryTerm(
            "Spec",
            "The agreed description of one feature (problem, solution, user stories and "
            "decisions) that its implementation **Tickets** are cut from.",
            "PRD, design doc, plan",
        ),
        GlossaryTerm(
            "Ticket",
            "One piece of work in the tracker, with a status and the **Tickets** that block it: "
            "an implementation ticket cut from a **Spec**, or a **Decision ticket**.",
            "task, story, card; issue, except for a GitHub issue that holds one",
        ),
        GlossaryTerm(
            "Map",
            "The parent of a planning effort: its destination, the decisions so far, the fog "
            "still ahead and its **Decision tickets**.",
            "plan, roadmap",
        ),
        GlossaryTerm(
            "Decision ticket",
            "A **Ticket** on a **Map** that records one decision when resolved, as opposed to "
            "an implementation **Ticket** cut from a **Spec**.",
            "sub-ticket, sub-issue",
        ),
        GlossaryTerm(
            "Frontier",
            "The open **Tickets** that no open **Ticket** blocks and no one has claimed, so "
            "they can be worked next.",
            "backlog, queue",
        ),
    ),
)

NO_SHARED_TERMS = "_No shared terms are placed in this glossary._"


def render_intro(context: GlossaryContext) -> str:
    if not context.description:
        return f"# {context.name}\n"
    return f"# {context.name}\n\n{context.description.strip()}\n"


def render_shared(context: GlossaryContext) -> str:
    if not context.topics:
        return NO_SHARED_TERMS + "\n"
    return "\n".join(_render_topic(topic) for topic in context.topics)


def _render_topic(topic: GlossaryTopic) -> str:
    return f"### {topic.name}\n\n" + "\n".join(_render_term(term) for term in topic.terms)


def _render_term(term: GlossaryTerm) -> str:
    avoid = f"_Avoid_: {term.avoid}\n" if term.avoid else ""
    return f"**{term.name}**:\n{term.definition.strip()}\n{avoid}"


def render_map_contexts(contexts: Iterable[GlossaryContext]) -> str:
    lines = []
    for context in contexts:
        description = f": {context.description.strip()}" if context.description else ""
        lines.append(f"- [{context.name}](./{context.path}){description}\n")
    return "".join(lines)
