from pathlib import Path

import pytest

from bakelib.utils.project_dir import find_up, folder_and_parents, in_project_dir, project_cwd


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "rust").mkdir()
    (tmp_path / "Cargo.lock").write_text("")
    (tmp_path / ".venv").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


class TestInProjectDir:
    @pytest.mark.parametrize("project_dir", [".", ""])
    def test_root_project_keeps_bare_name(self, project_dir: str) -> None:
        assert in_project_dir(project_dir, "Cargo.toml") == "Cargo.toml"

    def test_subfolder_prefixes_its_folder(self) -> None:
        assert in_project_dir("rust", "Cargo.toml") == "rust/Cargo.toml"


class TestProjectCwd:
    @pytest.mark.parametrize("project_dir", [".", ""])
    def test_root_project_has_no_cwd(self, project_dir: str) -> None:
        assert project_cwd(project_dir) is None

    def test_subfolder_is_the_cwd(self) -> None:
        assert project_cwd("nodejs/app") == "nodejs/app"


def test_folder_and_parents_ends_at_the_bakebook() -> None:
    assert folder_and_parents("a/b") == [Path("a/b"), Path("a"), Path(".")]


class TestFindUp:
    @pytest.mark.parametrize("name", ["Cargo.lock", ".venv"])
    def test_walks_up_to_the_workspace_root(self, workspace: Path, name: str) -> None:
        _ = workspace
        assert find_up("rust", name) == name

    def test_prefers_the_project_folder_own_file(self, workspace: Path) -> None:
        (workspace / "rust" / "Cargo.lock").write_text("")

        assert find_up("rust", "Cargo.lock") == "rust/Cargo.lock"

    def test_falls_back_to_the_project_folder_when_missing(self, workspace: Path) -> None:
        _ = workspace
        assert find_up("rust", "uv.lock") == "rust/uv.lock"
