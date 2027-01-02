from pathlib import Path

import pytest

from bake.utils.exceptions import BakebookError
from bakelib import BaseSpace, PreCommitSpace
from bakelib.spaces.dvc import DvcSpace
from bakelib.spaces.github_actions import (
    GitHubActionsSpace,
    SecurityGitHubActionsSpace,
    ZervFlowGitHubActionsSpace,
)
from bakelib.spaces.github_settings import GitHubSettingsSpace
from bakelib.spaces.misc import CodecovSpace, RenovateSpace, SonarQubeSpace, SubmodulesSpace

REPO_ROOT_ONLY_SPACES = [
    PreCommitSpace,
    ZervFlowGitHubActionsSpace,
    SecurityGitHubActionsSpace,
    RenovateSpace,
    DvcSpace,
    GitHubSettingsSpace,
    CodecovSpace,
    SonarQubeSpace,
]
REMOTE = {"dvc_remote_name": "origin", "dvc_remote_url": "s3://test-bucket/path"}


def make_bakebook(*spaces: type[BaseSpace], **attrs: object) -> BaseSpace:
    remote = REMOTE if any(issubclass(space, DvcSpace) for space in spaces) else {}
    flow = {"_writes_ci_tests": lambda _self: True}
    return type("MyBakebook", tuple(dict.fromkeys(spaces)), {**remote, **flow, **attrs})()


@pytest.fixture
def in_repo_root(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(repo)
    return repo


@pytest.mark.usefixtures("sub")
class TestNonRootBakebook:
    @pytest.mark.parametrize("space", REPO_ROOT_ONLY_SPACES)
    @pytest.mark.parametrize("switch", [False, True])
    def test_listing_a_repo_root_only_space_fails_at_load(
        self, space: type[BaseSpace], switch: bool, repo: Path
    ) -> None:
        with pytest.raises(BakebookError) as raised:
            make_bakebook(space, bake_manage_content=switch)

        message = str(raised.value)
        assert f"`{space.__name__}`" in message
        assert f"root bakebook at {repo}" in message

    def test_the_error_names_every_repo_root_only_space(self) -> None:
        with pytest.raises(BakebookError) as raised:
            make_bakebook(DvcSpace, PreCommitSpace, RenovateSpace, bake_manage_content=True)

        message = str(raised.value)
        for space in (DvcSpace, PreCommitSpace, RenovateSpace):
            assert f"`{space.__name__}`" in message

    def test_a_subclass_of_a_repo_root_only_space_fails_too(self) -> None:
        class CompanyPreCommit(PreCommitSpace): ...

        with pytest.raises(BakebookError, match="`PreCommitSpace`"):
            make_bakebook(CompanyPreCommit)

    def test_a_new_space_needs_only_the_marker(self) -> None:
        class CompanyReleaseSpace(BaseSpace):
            repo_root_only = True

        with pytest.raises(BakebookError, match="`CompanyReleaseSpace`"):
            make_bakebook(CompanyReleaseSpace)

    def test_a_hook_tool_space_without_the_marker_fails_too(self) -> None:
        class LefthookSpace(BaseSpace):
            hook_tool = "lefthook"

        with pytest.raises(BakebookError, match="`LefthookSpace`"):
            make_bakebook(LefthookSpace)

    def test_the_error_for_one_space_reads_in_the_singular(self) -> None:
        with pytest.raises(BakebookError) as raised:
            make_bakebook(RenovateSpace)

        message = str(raised.value)
        assert "`RenovateSpace` only works at the repo root, so it belongs" in message
        assert "list it in the bakefile.py at the git root and remove it here" in message

    def test_the_error_for_several_spaces_reads_in_the_plural(self) -> None:
        with pytest.raises(BakebookError) as raised:
            make_bakebook(DvcSpace, RenovateSpace)

        message = str(raised.value)
        assert "only work at the repo root, so they belong" in message
        assert "list them in the bakefile.py at the git root and remove them here" in message

    @pytest.mark.parametrize("space", [BaseSpace, SubmodulesSpace, GitHubActionsSpace])
    @pytest.mark.parametrize("switch", [False, True])
    def test_spaces_not_made_only_for_the_repo_root_load(
        self, space: type[BaseSpace], switch: bool
    ) -> None:
        bakebook = make_bakebook(space, bake_manage_content=switch)

        assert bakebook.bake_manage_content is switch


class TestRootBakebook:
    @pytest.mark.usefixtures("in_repo_root")
    @pytest.mark.parametrize("space", REPO_ROOT_ONLY_SPACES)
    def test_loads_next_to_a_git_directory(self, space: type[BaseSpace]) -> None:
        assert make_bakebook(space, PreCommitSpace, bake_manage_content=True)

    @pytest.mark.parametrize("space", REPO_ROOT_ONLY_SPACES)
    def test_loads_next_to_a_git_file_in_a_worktree_or_submodule(
        self, space: type[BaseSpace], repo: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        submodule = repo / "vendor" / "lib"
        submodule.mkdir(parents=True)
        (submodule / ".git").write_text("gitdir: ../../.git/modules/lib\n")
        monkeypatch.chdir(submodule)

        assert make_bakebook(space, PreCommitSpace, bake_manage_content=True)

    @pytest.mark.parametrize("space", REPO_ROOT_ONLY_SPACES)
    def test_loads_outside_any_git_repo(
        self, space: type[BaseSpace], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        assert make_bakebook(space, PreCommitSpace, bake_manage_content=True)
