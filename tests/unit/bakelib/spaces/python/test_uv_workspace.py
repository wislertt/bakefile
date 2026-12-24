import sys
from pathlib import Path

import pytest

from bake import context
from bake.manage.tool_pins import TOOL_PINS
from bake.utils.exceptions import BakebookError
from bakelib.spaces.python import PythonSpace
from tests.utils.runs import Run

_WORKSPACE_PYPROJECT = """\
[project]
name = "root"
version = "0.0.0"
requires-python = ">=3.11"

[tool.uv]
package = false

[tool.uv.workspace]
members = ["python", "other"]
"""

_MEMBER_PYPROJECT = """\
[project]
name = "{name}"
version = "1.2.3"
requires-python = ">=3.11"
"""


def _refuse_process(*args: object, **kwargs: object) -> None:
    raise AssertionError(f"started a process: {args} {kwargs}")


class MemberSpace(PythonSpace):
    python_project_dir = "python"


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "pyproject.toml").write_text(_WORKSPACE_PYPROJECT)
    for name in ("python", "other"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "pyproject.toml").write_text(_MEMBER_PYPROJECT.format(name=name))
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def member(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(workspace / "python")
    return workspace / "python"


class TestWorkspaceMember:
    def test_install_syncs_every_member_from_the_workspace_root(self, workspace: Path) -> None:
        with context(chdir=workspace):
            commands = MemberSpace()._get_install_commands()

        assert "uv sync --all-extras --all-groups --frozen --all-packages" in commands

    def test_update_locks_and_syncs_the_workspace(self, workspace: Path, runs: list[Run]) -> None:
        with context(chdir=workspace, dry_run=True):
            MemberSpace().update(no_tiers=True, include=["uv-upgrade"])

        assert runs == [
            Run("uv lock --upgrade"),
            Run("uv sync --all-extras --all-groups --all-packages"),
        ]

    def test_set_version_keeps_the_shared_venv(self, workspace: Path, runs: list[Run]) -> None:
        with context(chdir=workspace, dry_run=True):
            MemberSpace().version("9.9.9")

        assert runs == [Run("uv version 9.9.9 --no-sync", "python")]

    def test_reads_and_sets_the_member_version(self, workspace: Path) -> None:
        with context(chdir=workspace):
            space = MemberSpace()
            assert (space._version, space._package_name) == ("1.2.3", "python")
            space.version("9.9.9")

        assert 'version = "9.9.9"' in (workspace / "python" / "pyproject.toml").read_text()
        assert (workspace / "pyproject.toml").read_text() == _WORKSPACE_PYPROJECT
        assert 'version = "1.2.3"' in (workspace / "other" / "pyproject.toml").read_text()

    def test_ci_caches_the_root_venv_and_hashes_the_root_lockfile(self, workspace: Path) -> None:
        with context(chdir=workspace):
            space = MemberSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert "${{ github.workspace }}/.venv" in paths
        assert "${{ github.workspace }}/python/.venv" not in paths
        assert "uv.lock" in key_files
        assert "python/uv.lock" not in key_files

    def test_requires_python_from_the_workspace_venv(self, workspace: Path) -> None:
        with context(chdir=workspace):
            python_paths = MemberSpace()._get_required_cli_tools()["python"] or set()

        bin_name = "Scripts" if sys.platform == "win32" else "bin"
        assert python_paths == {workspace / ".venv" / bin_name}

    def test_ty_under_uv_tool_run_points_at_the_workspace_venv(
        self, workspace: Path, runs: list[Run]
    ) -> None:
        with context(chdir=workspace, dry_run=True):
            MemberSpace().lint(no_tiers=True, include=["ty"])

        ty = f"uv tool run ty@{TOOL_PINS['ty']}"
        assert runs == [
            Run(f"{ty} check --python ../.venv --error-on-warning --no-progress .", "python")
        ]


class TestBakebookInAWorkspaceMember:
    def test_install_syncs_every_member_from_the_workspace_root(self, member: Path) -> None:
        with context(chdir=member):
            commands = PythonSpace()._get_install_commands()

        assert (
            "uv sync --all-extras --all-groups --frozen --directory .. --all-packages" in commands
        )

    def test_update_locks_and_syncs_the_workspace(self, member: Path, runs: list[Run]) -> None:
        with context(chdir=member, dry_run=True):
            PythonSpace().update(no_tiers=True, include=["uv-upgrade"])

        assert runs == [
            Run("uv lock --upgrade", ".."),
            Run("uv sync --all-extras --all-groups --directory .. --all-packages"),
        ]

    def test_set_version_keeps_the_shared_venv(self, member: Path, runs: list[Run]) -> None:
        with context(chdir=member, dry_run=True):
            PythonSpace().version("9.9.9")

        assert runs == [Run("uv version 9.9.9 --no-sync")]

    def test_requires_python_from_the_workspace_venv(self, member: Path) -> None:
        with context(chdir=member):
            python_paths = PythonSpace()._get_required_cli_tools()["python"] or set()

        bin_name = "Scripts" if sys.platform == "win32" else "bin"
        assert python_paths == {member.parent / ".venv" / bin_name}

    def test_ci_cache_names_the_root_venv_and_lockfile_relative_to_the_bakebook(
        self, member: Path
    ) -> None:
        with context(chdir=member):
            space = PythonSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert "${{ github.workspace }}/../.venv" in paths
        assert "../uv.lock" in key_files

    def test_the_release_age_delay_stays_in_the_bakebook_folder(self, member: Path) -> None:
        with context(chdir=member):
            files = PythonSpace()._get_release_age_files(7)

        paths = [file.path for file in files]
        assert Path("pyproject.toml") in paths
        assert not [path for path in paths if ".." in path.parts]


class TestProjectOutsideTheWorkspace:
    @pytest.fixture
    def excluded(self, workspace: Path) -> Path:
        pyproject = workspace / "pyproject.toml"
        pyproject.write_text(pyproject.read_text() + 'exclude = ["excluded"]\n')
        (workspace / "excluded").mkdir()
        (workspace / "excluded" / "pyproject.toml").write_text(
            _MEMBER_PYPROJECT.format(name="excluded")
        )
        return workspace / "excluded"

    def test_an_excluded_project_syncs_itself(
        self, excluded: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(excluded)

        with context(chdir=excluded):
            commands = PythonSpace()._get_install_commands()

        assert "uv sync --all-extras --all-groups --frozen" in commands

    def test_an_excluded_project_folder_syncs_itself(self, excluded: Path) -> None:
        class ExcludedSpace(PythonSpace):
            python_project_dir = "excluded"

        with context(chdir=excluded.parent):
            space = ExcludedSpace()
            commands, key_files = space._get_install_commands(), space._get_ci_cache_key_files()

        assert "uv sync --all-extras --all-groups --frozen --directory excluded" in commands
        assert "excluded/uv.lock" in key_files

    def test_a_failed_uv_lookup_stops_with_uv_s_reason(self, member: Path) -> None:
        pyproject = member.parent / "pyproject.toml"
        pyproject.write_text(pyproject.read_text().replace('"other"', '"["'))

        with (
            context(chdir=member),
            pytest.raises(BakebookError, match=r"uv workspace dir[\s\S]*invalid range pattern"),
        ):
            PythonSpace()._get_install_commands()

    def test_a_single_project_never_asks_uv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "pyproject.toml").write_text(_MEMBER_PYPROJECT.format(name="solo"))
        monkeypatch.setattr("subprocess.Popen", _refuse_process)
        monkeypatch.setattr("subprocess.run", _refuse_process)

        monkeypatch.chdir(tmp_path)

        with context(chdir=tmp_path):
            commands = PythonSpace()._get_install_commands()

        assert "uv sync --all-extras --all-groups --frozen" in commands


class TestWorkspaceRoot:
    def test_the_root_syncs_every_member(self, workspace: Path, runs: list[Run]) -> None:
        with context(chdir=workspace, dry_run=True):
            space = PythonSpace()
            install = space._get_install_commands()
            space.update(no_tiers=True, include=["uv-upgrade"])
            space.version("9.9.9")

        assert "uv sync --all-extras --all-groups --frozen --all-packages" in install
        assert runs == [
            Run("uv lock --upgrade"),
            Run("uv sync --all-extras --all-groups --all-packages"),
            Run("uv version 9.9.9"),
        ]
