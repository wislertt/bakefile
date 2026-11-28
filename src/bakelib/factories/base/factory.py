from typing import Any, ClassVar

from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.utils import Fetch

from .glossary import (
    FACTORY_TOPIC,
    GlossaryContext,
    GlossaryTopic,
    render_intro,
    render_map_contexts,
    render_shared,
)

# each required slot with the variant bakelib ships for it, named when the slot is empty
REQUIRED_SLOTS: dict[str, str] = {"tracker": "LocalMarkdownTrackerFactory"}
ROOT_CONTEXT = "root"
GLOSSARY_MAP = "GLOSSARY-MAP.md"


class BaseFactory(BaseSpace):
    # a slot variant sets this to the slot it fills; BaseFactory itself fills none
    factory_slot: ClassVar[str] = ""

    # not model_post_init: pydantic wraps it per class, so a variant listed first would skip this
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        cls = type(self)
        for slot, example in REQUIRED_SLOTS.items():
            variants = _slot_variants(cls, slot)
            if not variants:
                raise ValueError(
                    f"{cls.__name__}: the {slot} factory slot is empty; add one {slot} variant "
                    f"to its bases, such as {example}"
                )
            if len(variants) > 1:
                names = " and ".join(variant.__name__ for variant in variants)
                raise ValueError(
                    f"{cls.__name__}: the {slot} factory slot is filled more than once, "
                    f"by {names}; keep exactly one of them in its bases"
                )
        _check_context_paths(cls.__name__, self._get_glossary_contexts())

    def _get_glossary_topics(self) -> dict[str, GlossaryTopic]:
        return {FACTORY_TOPIC.name: FACTORY_TOPIC}

    def _get_glossary_contexts(self) -> dict[str, GlossaryContext]:
        topics = tuple(self._get_glossary_topics().values())
        return {ROOT_CONTEXT: GlossaryContext("Glossary", "GLOSSARY.md", topics=topics)}

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        managed_files = super()._get_managed_files()
        contexts = self._get_glossary_contexts()
        for index, context in enumerate(contexts.values()):
            # one template for every context, so each gets its own bakefile value names
            managed_files[context.path] = (
                ManagedFile(__package__, "glossary.md")
                .insert("intro", f"{{{{ bakefile.glossary_{index}_intro }}}}\n")
                .insert("shared", f"{{{{ bakefile.glossary_{index}_shared }}}}\n")
            )
        if len(contexts) > 1:
            managed_files[GLOSSARY_MAP] = ManagedFile(__package__, "glossary-map.md")
        return managed_files

    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        values = super()._get_managed_values(fetch)
        contexts = self._get_glossary_contexts()
        for index, context in enumerate(contexts.values()):
            values[f"glossary_{index}_intro"] = render_intro(context)
            values[f"glossary_{index}_shared"] = render_shared(context)
        values["glossary_map_contexts"] = render_map_contexts(contexts.values())
        return values


def _slot_variants(cls: type, slot: str) -> list[type]:
    # a subclass of a variant inherits its slot, so only the class declaring it counts
    return [base for base in cls.__mro__ if base.__dict__.get("factory_slot") == slot]


def _check_context_paths(bakebook: str, contexts: dict[str, GlossaryContext]) -> None:
    owners: dict[str, str] = {}
    for name, context in contexts.items():
        if context.path in owners:
            raise ValueError(
                f"{bakebook}: glossary contexts {owners[context.path]!r} and {name!r} both "
                f"write {context.path}; give each context its own path"
            )
        owners[context.path] = name
