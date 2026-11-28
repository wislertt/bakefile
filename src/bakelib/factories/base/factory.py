from typing import Any

from bakelib.spaces.base import BaseSpace

# each required slot with the variant bakelib ships for it, named when the slot is empty
REQUIRED_SLOTS: dict[str, str] = {"tracker": "LocalMarkdownTrackerFactory"}


class BaseFactory(BaseSpace):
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


def _slot_variants(cls: type, slot: str) -> list[type]:
    # a subclass of a variant inherits its slot, so only the class declaring it counts
    return [base for base in cls.__mro__ if base.__dict__.get("factory_slot") == slot]
