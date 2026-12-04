import inspect
from dataclasses import dataclass
from typing import ClassVar, Literal

from ._managed_content import _ManagedContentSpace

GitStage = Literal[
    "pre-commit",
    "pre-merge-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-checkout",
    "post-commit",
    "post-merge",
    "post-rewrite",
    "pre-push",
    "pre-rebase",
]
LINT_GIT_HOOK = "lint"


@dataclass(frozen=True)
class GitHook:
    command: str
    stages: tuple[GitStage, ...]

    def __post_init__(self) -> None:
        if not self.stages:
            raise ValueError(f"git hook {self.command!r}: give it at least one git stage")


class _GitHooksSpace(_ManagedContentSpace):
    hook_tool: ClassVar[str | None] = None

    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {LINT_GIT_HOOK: GitHook("bake lint", stages=("pre-commit",))}

    def _get_hook_tool_ci_command(self) -> str | None:
        return None


def check_one_hook_tool(cls: type[_GitHooksSpace]) -> None:
    setters = [
        base
        for base in cls.__mro__
        if issubclass(base, _GitHooksSpace) and vars(base).get("hook_tool") is not None
    ]
    # a subclass that sets it again is the same tool
    tools = [
        tool
        for tool in setters
        if not any(other is not tool and issubclass(tool, other) for other in setters)
    ]
    if len(tools) > 1:
        named = ", ".join(f"{tool.__name__} ({tool.hook_tool})" for tool in tools)
        raise TypeError(
            f"{cls.__qualname__}: more than one hook tool: {named}; they would overwrite "
            "each other's hook scripts, so list only one"
        )


def check_git_hooks_have_a_hook_tool(cls: type[_GitHooksSpace]) -> None:
    # a class that declares git hooks itself, or cannot be instantiated, is a Space, not a bakebook
    if "_get_git_hooks" in vars(cls) or inspect.isabstract(cls):
        return
    hooks = [hook_id for hook_id in cls.__new__(cls)._get_git_hooks() if hook_id != LINT_GIT_HOOK]
    if not hooks:
        return
    named = ", ".join(f"`{hook_id}`" for hook_id in sorted(hooks))
    if cls.hook_tool is None:
        fix = "list `PreCommitSpace` in your bakebook"
        if not cls._manages_content():
            fix += " and set `bake_manage_content = True` on it"
        raise TypeError(f"{cls.__qualname__}: no hook tool installs the git hooks {named}: {fix}")
    if not cls._manages_content():
        raise TypeError(
            f"{cls.__qualname__}: hook tool {cls.hook_tool} cannot write the git hooks {named} "
            "into its config while managed content is off: set `bake_manage_content = True` "
            "on your bakebook class in bakefile.py, or remove the Space that declares them"
        )
