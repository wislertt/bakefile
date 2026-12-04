from typing import Any, ClassVar

from ._git_hooks import _GitHooksSpace, check_git_hooks_have_a_hook_tool, check_one_hook_tool

FILES_ONLY = "files_only"


class BaseSpace(_GitHooksSpace):
    # a Space whose only job is writing managed files; listing one with the switch off fails at load
    files_only: ClassVar[bool] = False

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        _check_files_only(cls)
        check_one_hook_tool(cls)
        check_git_hooks_have_a_hook_tool(cls)


def _check_files_only(cls: type[BaseSpace]) -> None:
    # a class that sets the marker itself declares a files-only Space rather than listing one
    if cls._manages_content() or cls.__dict__.get(FILES_ONLY) is True:
        return
    marked = [base for base in cls.__mro__[1:] if base.__dict__.get(FILES_ONLY) is True]
    if not marked:
        return
    raise TypeError(
        f"{cls.__qualname__}: " + "; ".join(_files_only_error(space) for space in marked)
    )


def _files_only_error(space: type) -> str:
    name = space.__name__
    error = (
        f"`{name}` only writes managed files, so it does nothing while managed content is off: "
        f"set `bake_manage_content = True` on your bakebook class in bakefile.py, "
        f"or remove `{name}`"
    )
    if (kept := _nearest_space_with_own_steps(space)) is not None:
        error += f" (list `{kept.__name__}` instead to keep its lint and update steps)"
    return error


def _nearest_space_with_own_steps(space: type) -> type | None:
    spaces = [base for base in space.__mro__[1:] if issubclass(base, BaseSpace)]
    return next(
        (
            base
            for base in spaces[: spaces.index(BaseSpace)]
            if not base.__name__.startswith("_") and base.__dict__.get(FILES_ONLY) is not True
        ),
        None,
    )
