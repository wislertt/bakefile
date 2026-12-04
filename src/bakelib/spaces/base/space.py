from typing import Any

from ._tools import _ToolsSpace

REMOVED_FLAG = "bake_manage_content"


class BaseSpace(_ToolsSpace):
    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        # for this release only: a leftover flag would otherwise be silently ignored
        if REMOVED_FLAG in cls.model_fields or hasattr(cls, REMOVED_FLAG):
            raise TypeError(
                f"{cls.__qualname__}: `{REMOVED_FLAG}` is removed; to manage content, "
                f"list `ManagedContentSpace` in its bases (from bakelib import ManagedContentSpace)"
            )
