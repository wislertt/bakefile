from typing import Any, ClassVar

from bake.utils.exceptions import BakebookError

from ._git_hooks import _GitHooksSpace, check_git_hooks_have_a_hook_tool, check_one_hook_tool
from ._managed_content import TURN_ON_MANAGED_CONTENT

FILES_ONLY = "files_only"


class BaseSpace(_GitHooksSpace):
    # a Space whose only job is writing managed files; listing one with the switch off fails at load
    files_only: ClassVar[bool] = False
    # what a files-only Space built on this one keeps when this one is listed in its place
    _kept_steps: ClassVar[str] = "its lint and update steps"

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        check_one_hook_tool(cls)

    def __init__(self, **kwargs: Any) -> None:
        # not model_post_init: pydantic gives SecretUtils one that never calls super()
        super().__init__(**kwargs)
        self._check_bakebook()

    def _check_bakebook(self) -> None:
        # here, not at class definition: only the instance in bakefile.py is known to be a bakebook
        _check_files_only(type(self))
        check_git_hooks_have_a_hook_tool(self)


def _check_files_only(cls: type[BaseSpace]) -> None:
    if cls._manages_content():
        return
    marked = [base for base in cls.__mro__ if base.__dict__.get(FILES_ONLY) is True]
    if not marked:
        return
    raise BakebookError(
        f"{cls.__qualname__}: " + "; ".join(_files_only_error(space) for space in marked)
    )


def _files_only_error(space: type) -> str:
    name = space.__name__
    error = (
        f"`{name}` only writes managed files, so it does nothing while managed content is off: "
        f"{TURN_ON_MANAGED_CONTENT}, or remove `{name}`"
    )
    if (kept := _nearest_space_with_own_steps(space)) is not None:
        error += f" (`{kept.__name__}` keeps {kept._kept_steps}: list it instead)"
    return error


def _nearest_space_with_own_steps(space: type) -> type[BaseSpace] | None:
    spaces = [base for base in space.__mro__[1:] if issubclass(base, BaseSpace)]
    return next(
        (
            base
            for base in spaces[: spaces.index(BaseSpace)]
            if not base.__name__.startswith("_") and base.__dict__.get(FILES_ONLY) is not True
        ),
        None,
    )
