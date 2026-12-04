import pytest

from bakelib import BaseSpace, GitHook, PreCommitSpace
from bakelib.spaces.dvc import DvcSpace, MediaDvcSpace


class OtherHookTool(BaseSpace):
    hook_tool = "other"


def test_a_bare_base_space_loads_without_a_hook_tool() -> None:
    class Bakebook(BaseSpace): ...

    assert Bakebook.hook_tool is None


def test_pre_commit_space_alone_loads_with_managed_content_off() -> None:
    class Bakebook(PreCommitSpace): ...

    assert Bakebook.hook_tool == "pre-commit"


def test_two_hook_tools_fail_at_load_naming_both() -> None:
    with pytest.raises(
        TypeError,
        match=r"more than one hook tool: PreCommitSpace \(pre-commit\), OtherHookTool \(other\)",
    ):

        class Bakebook(PreCommitSpace, OtherHookTool): ...


def test_a_subclass_of_pre_commit_space_counts_as_one_hook_tool() -> None:
    class CustomPreCommit(PreCommitSpace):
        hook_tool = "pre-commit"

    class Bakebook(CustomPreCommit, PreCommitSpace): ...

    assert Bakebook.hook_tool == "pre-commit"


def test_dvc_with_pre_commit_space_and_managed_content_on_loads() -> None:
    class Bakebook(DvcSpace, PreCommitSpace):
        bake_manage_content = True
        dvc_remote_name = "origin"
        dvc_remote_url = "s3://test-bucket/path"

    assert Bakebook()._get_git_hooks()["dvc-push"] == GitHook("bake dvc push", ("pre-push",))


def test_a_declared_git_hook_without_a_hook_tool_fails_at_load() -> None:
    with pytest.raises(TypeError) as raised:

        class Bakebook(DvcSpace):
            bake_manage_content = True

    message = str(raised.value)
    assert "`dvc-push`" in message
    assert "list `PreCommitSpace`" in message


def test_a_hook_tool_with_managed_content_off_and_a_declared_git_hook_fails_at_load() -> None:
    with pytest.raises(TypeError) as raised:

        class Bakebook(DvcSpace, PreCommitSpace): ...

    message = str(raised.value)
    assert "`dvc-push`" in message
    assert "set `bake_manage_content = True`" in message


def test_media_dvc_space_is_a_space_not_a_bakebook() -> None:
    class Bakebook(MediaDvcSpace, PreCommitSpace):
        bake_manage_content = True
        dvc_remote_name = "origin"
        dvc_remote_url = "s3://test-bucket/path"

    assert "dvc-push" in Bakebook()._get_git_hooks()
