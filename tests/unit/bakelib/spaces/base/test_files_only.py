import pytest

from bake.utils.exceptions import BakebookError
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.github_actions import (
    GitHubActionsSpace,
    SecurityGitHubActionsSpace,
    ZervFlowGitHubActionsSpace,
)
from bakelib.spaces.github_settings import GitHubSettingsSpace
from bakelib.spaces.misc import CodecovSpace, RenovateSpace, SonarQubeSpace
from bakelib.spaces.python.space import PythonSpace

FILES_ONLY_SPACES = [
    ZervFlowGitHubActionsSpace,
    SecurityGitHubActionsSpace,
    RenovateSpace,
    GitHubSettingsSpace,
    CodecovSpace,
    SonarQubeSpace,
]


class TestSwitchOff:
    @pytest.mark.parametrize("space", FILES_ONLY_SPACES)
    def test_a_bakebook_listing_a_files_only_space_fails_at_load(
        self, space: type[BaseSpace]
    ) -> None:
        with pytest.raises(BakebookError) as raised:
            type("MyBakebook", (space,), {})()

        message = str(raised.value)
        assert f"`{space.__name__}`" in message
        assert "set `bake_manage_content = True`" in message
        assert f"remove `{space.__name__}`" in message

    def test_zerv_flow_error_says_github_actions_space_keeps_its_steps(self) -> None:
        class MyBakebook(ZervFlowGitHubActionsSpace, PythonSpace): ...

        with pytest.raises(BakebookError) as raised:
            MyBakebook()

        assert "`GitHubActionsSpace` keeps arbitre and pin bumps" in str(raised.value)

    def test_renovate_error_names_no_space_to_keep(self) -> None:
        class MyBakebook(RenovateSpace): ...

        with pytest.raises(BakebookError) as raised:
            MyBakebook()

        assert "keeps" not in str(raised.value)

    @pytest.mark.parametrize("space", [BaseSpace, GitHubActionsSpace])
    def test_spaces_that_do_more_than_write_files_load(self, space: type[BaseSpace]) -> None:
        bakebook = type("MyBakebook", (space,), {})()

        assert bakebook.bake_manage_content is False

    def test_a_new_space_needs_only_the_marker(self) -> None:
        class CompanyFilesSpace(BaseSpace):
            files_only = True

        class MyBakebook(CompanyFilesSpace): ...

        with pytest.raises(BakebookError, match="remove `CompanyFilesSpace`"):
            MyBakebook()

    def test_a_space_built_on_a_files_only_space_carrying_the_marker_is_covered_too(self) -> None:
        class CompanyFlowSpace(ZervFlowGitHubActionsSpace):
            files_only = True

        class MyBakebook(CompanyFlowSpace): ...

        with pytest.raises(BakebookError, match="remove `CompanyFlowSpace`"):
            MyBakebook()

    def test_a_bakebook_setting_the_marker_itself_still_fails(self) -> None:
        class MyBakebook(ZervFlowGitHubActionsSpace):
            files_only = True

        with pytest.raises(BakebookError, match="remove `ZervFlowGitHubActionsSpace`"):
            MyBakebook()


class TestSwitchOn:
    @pytest.mark.parametrize("space", FILES_ONLY_SPACES)
    def test_a_bakebook_listing_a_files_only_space_loads(self, space: type[BaseSpace]) -> None:
        attrs = {"bake_manage_content": True, "_writes_ci_tests": lambda _self: True}
        bakebook = type("MyBakebook", (space,), attrs)()

        assert bakebook.bake_manage_content is True

    @pytest.mark.filterwarnings("ignore:Field name .bake_manage_content.")
    def test_the_v0_0_94_annotated_switch_also_loads(self) -> None:
        class MyBakebook(ZervFlowGitHubActionsSpace):
            bake_manage_content: bool = True  # ty: ignore[incompatible-attribute-override]

        assert MyBakebook().bake_manage_content is True

    def test_a_space_set_on_by_a_shared_base_keeps_loading_in_subclasses(self) -> None:
        class CompanySpace(ZervFlowGitHubActionsSpace):
            bake_manage_content = True

        class MyBakebook(CompanySpace, PythonSpace): ...

        assert MyBakebook().bake_manage_content is True
