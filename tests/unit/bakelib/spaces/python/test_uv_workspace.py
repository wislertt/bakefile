import sys
from pathlib import Path

import pytest

from bake import context
from bake.manage.tool_pins import TOOL_PINS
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


class TestWorkspaceRoot:
    def test_the_root_package_syncs_as_today(self, workspace: Path, runs: list[Run]) -> None:
        with context(chdir=workspace, dry_run=True):
            space = PythonSpace()
            install = space._get_install_commands()
            space.update(no_tiers=True, include=["uv-upgrade"])
            space.version("9.9.9")

        assert "uv sync --all-extras --all-groups --frozen" in install
        assert runs == [
            Run("uv lock --upgrade"),
            Run("uv sync --all-extras --all-groups"),
            Run("uv version 9.9.9"),
        ]
