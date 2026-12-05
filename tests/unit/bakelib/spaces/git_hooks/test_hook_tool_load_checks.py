import pytest

from bake.utils.exceptions import BakebookError
from bakelib import BaseSpace, GitHook, PreCommitSpace
from bakelib.spaces.dvc import DvcSpace, MediaDvcSpace

REMOTE = {"dvc_remote_name": "origin", "dvc_remote_url": "s3://test-bucket/path"}


class OtherHookTool(BaseSpace):
    hook_tool = "other"


class TypecheckSpace(BaseSpace):
    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {**super()._get_git_hooks(), "typecheck": GitHook("bake typecheck", ("pre-commit",))}


def test_a_bare_base_space_loads_without_a_hook_tool() -> None:
    class Bakebook(BaseSpace): ...

    assert Bakebook().hook_tool is None


def test_pre_commit_space_alone_loads_with_managed_content_off() -> None:
    class Bakebook(PreCommitSpace): ...

    assert Bakebook().hook_tool == "pre-commit"


def test_two_hook_tools_fail_at_class_definition_naming_both() -> None:
    with pytest.raises(
        BakebookError,
        match=r"more than one hook tool: PreCommitSpace \(pre-commit\), OtherHookTool \(other\)",
    ):

        class Bakebook(PreCommitSpace, OtherHookTool): ...


def test_a_subclass_of_pre_commit_space_counts_as_one_hook_tool() -> None:
    class CustomPreCommit(PreCommitSpace):
        hook_tool = "pre-commit"

    class Bakebook(CustomPreCommit, PreCommitSpace): ...

    assert Bakebook().hook_tool == "pre-commit"


def test_dvc_with_pre_commit_space_and_managed_content_on_loads() -> None:
    bakebook = type("Bakebook", (DvcSpace, PreCommitSpace), {"bake_manage_content": True, **REMOTE})

    assert bakebook()._get_git_hooks()["dvc-push"] == GitHook("bake dvc push", ("pre-push",))


def test_media_dvc_space_with_pre_commit_space_loads() -> None:
    bakebook = type(
        "Bakebook", (MediaDvcSpace, PreCommitSpace), {"bake_manage_content": True, **REMOTE}
    )

    assert "dvc-push" in bakebook()._get_git_hooks()


def test_a_space_declaring_a_git_hook_can_be_defined_without_a_hook_tool() -> None:
    class CompanySpace(TypecheckSpace): ...

    assert issubclass(CompanySpace, BaseSpace)


def test_a_declared_git_hook_without_a_hook_tool_fails_at_instantiation() -> None:
    bakebook = type("Bakebook", (DvcSpace,), {"bake_manage_content": True, **REMOTE})

    with pytest.raises(BakebookError) as raised:
        bakebook()

    message = str(raised.value)
    assert "`dvc-push`" in message
    assert "list `PreCommitSpace`" in message


def test_a_bakebook_overriding_the_declared_git_hooks_is_still_checked() -> None:
    class Bakebook(DvcSpace):
        bake_manage_content = True
        dvc_remote_name = "origin"
        dvc_remote_url = "s3://test-bucket/path"

        def _get_git_hooks(self) -> dict[str, GitHook]:
            return super()._get_git_hooks()

    with pytest.raises(BakebookError, match="`dvc-push`"):
        Bakebook()


def test_a_bakebook_adding_its_own_git_hook_without_a_hook_tool_fails() -> None:
    class Bakebook(BaseSpace):
        def _get_git_hooks(self) -> dict[str, GitHook]:
            return {
                **super()._get_git_hooks(),
                "typecheck": GitHook("bake typecheck", ("pre-commit",)),
            }

    with pytest.raises(BakebookError, match="no hook tool installs the git hooks `typecheck`"):
        Bakebook()


def test_a_hook_tool_with_managed_content_off_and_a_declared_git_hook_fails() -> None:
    bakebook = type("Bakebook", (DvcSpace, PreCommitSpace), dict(REMOTE))

    with pytest.raises(BakebookError) as raised:
        bakebook()

    message = str(raised.value)
    assert "`dvc-push`" in message
    assert "set `bake_manage_content = True`" in message


def test_pre_commit_space_and_a_bakebook_own_git_hook_with_managed_content_off_fails() -> None:
    class Bakebook(PreCommitSpace):
        def _get_git_hooks(self) -> dict[str, GitHook]:
            return {
                **super()._get_git_hooks(),
                "typecheck": GitHook("bake typecheck", ("pre-commit",)),
            }

    with pytest.raises(BakebookError, match="cannot write the git hooks `typecheck`"):
        Bakebook()
