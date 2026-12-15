from pathlib import Path
from typing import Any, ClassVar

from bake.utils.exceptions import BakebookError

from ._git_hooks import _GitHooksSpace, check_one_hook_tool
from ._github_settings import _GitHubSettingsSpace
from ._managed_content import TURN_ON_MANAGED_CONTENT
from ._repo_root import find_git_root, is_non_root_bakebook_dir

FILES_ONLY = "files_only"
REPO_ROOT_ONLY = "repo_root_only"
HOOK_TOOL = "hook_tool"


class BaseSpace(_GitHooksSpace, _GitHubSettingsSpace):
    # a Space whose only job is writing managed files; listing one with the switch off fails at load
    files_only: ClassVar[bool] = False
    # a Space made only for the repo root; a non-root bakebook listing one fails at load
    repo_root_only: ClassVar[bool] = False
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
        _check_repo_root_only(type(self))
        _check_files_only(type(self))
        self._check_git_hooks_have_a_hook_tool()


def _check_repo_root_only(cls: type[BaseSpace]) -> None:
    # a hook tool writes .git/hooks, so it counts even without the marker
    marked = [
        base
        for base in cls.__mro__
        if vars(base).get(REPO_ROOT_ONLY) is True or vars(base).get(HOOK_TOOL) is not None
    ]
    if not marked:
        return
    # bake runs from the bakefile.py directory
    directory = Path.cwd()
    if not is_non_root_bakebook_dir(directory):
        return
    names = ", ".join(f"`{space.__name__}`" for space in marked)
    work, they, belong, them = (
        ("works", "it", "belongs", "it") if len(marked) == 1 else ("work", "they", "belong", "them")
    )
    raise BakebookError(
        f"{cls.__qualname__}: {names} only {work} at the repo root, so {they} {belong} in the "
        f"root bakebook at {find_git_root(directory)}, "
        f"not in this non-root bakebook at {directory}: "
        f"list {them} in the bakefile.py at the git root and remove {them} here"
    )


def _check_files_only(cls: type[BaseSpace]) -> None:
    if cls.bake_manage_content:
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
