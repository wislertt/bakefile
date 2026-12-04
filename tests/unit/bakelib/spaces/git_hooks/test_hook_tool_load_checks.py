import pytest

from bakelib import BaseSpace, PreCommitSpace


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
