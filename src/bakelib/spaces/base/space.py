from typing import Any

from ._git_hooks import _GitHooksSpace, check_one_hook_tool


class BaseSpace(_GitHooksSpace):
    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        check_one_hook_tool(cls)
