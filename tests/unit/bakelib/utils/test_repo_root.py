from pathlib import Path

import pytest

from bakelib.utils.repo_root import folder_in_repo


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    return tmp_path / "repo"


def test_a_folder_below_the_git_root_is_its_path_from_the_root(repo: Path) -> None:
    (repo / "services" / "api").mkdir(parents=True)

    assert folder_in_repo(repo / "services" / "api") == "services/api"


def test_a_folder_named_through_dot_dot_is_read_resolved(repo: Path) -> None:
    (repo / "services" / "api").mkdir(parents=True)

    assert folder_in_repo(repo / "services" / "web" / ".." / "api") == "services/api"


@pytest.mark.parametrize("where", ["root", "no-repo"])
def test_the_git_root_and_a_folder_in_no_repo_have_no_folder(
    repo: Path, tmp_path: Path, where: str
) -> None:
    assert folder_in_repo(repo if where == "root" else tmp_path) == ""
