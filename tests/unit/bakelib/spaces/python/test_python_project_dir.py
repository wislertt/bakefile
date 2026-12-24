import sys
from dataclasses import replace
from pathlib import Path

import pytest

from bake import Context, context
from bake.manage.tool_pins import TOOL_PINS
from bakelib.spaces.python import PythonSpace
from tests.utils.misc import write_pyproject
from tests.utils.runs import Run

_PYPROJECT = """\
[project]
name = "member"
version = "1.2.3"
requires-python = ">=3.11"
"""

_PYTHON_LINT_STEPS = ["toml-sort-pyproject", "ruff-format", "ruff-check", "ty", "deptry"]


class SubfolderSpace(PythonSpace):
    python_project_dir = "python"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "pyproject.toml").write_text(_PYPROJECT)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def dry(project: Path) -> Context:
    return context(chdir=project, dry_run=True)


def _pytest_runs(runs: list[Run]) -> list[Run]:
    # off CI the command runs under nice, which has its own test
    return [
        replace(run, cmd=run.cmd.removeprefix("nice -n 19 "))
        for run in runs
        if "uv run pytest" in run.cmd
    ]


class TestSubfolderProject:
    def test_lint_runs_the_python_tools_in_the_project_folder(
        self, dry: Context, runs: list[Run]
    ) -> None:
        with dry:
            SubfolderSpace().lint(no_tiers=True, include=_PYTHON_LINT_STEPS)

        assert len(runs) == len(_PYTHON_LINT_STEPS)
        assert {run.cwd for run in runs} == {"python"}

    @pytest.mark.parametrize(
        ("locks", "checked"),
        [
            ([], []),
            (["python"], ["python"]),
            ([".", "python"], [None, "python"]),
        ],
    )
    def test_lint_checks_each_uv_lock_a_step_can_rewrite(
        self,
        project: Path,
        dry: Context,
        runs: list[Run],
        locks: list[str],
        checked: list[str | None],
    ) -> None:
        for folder in locks:
            (project / folder / "uv.lock").touch()

        with dry:
            SubfolderSpace().lint(no_tiers=True, include=["uv-lock"])

        assert runs == [Run("uv lock --check", cwd) for cwd in checked]

    def test_ty_under_uv_tool_run_points_at_the_project_venv(
        self, dry: Context, runs: list[Run]
    ) -> None:
        with dry:
            SubfolderSpace().lint(no_tiers=True, include=["ty"])

        ty = f"uv tool run ty@{TOOL_PINS['ty']}"
        assert runs == [
            Run(f"{ty} check --python .venv --error-on-warning --no-progress .", "python")
        ]

    def test_test_runs_the_project_unit_tests_in_the_project_folder(
        self, project: Path, dry: Context, runs: list[Run]
    ) -> None:
        (project / "python" / "tests" / "unit").mkdir(parents=True)
        (project / "tests").mkdir()

        with dry:
            SubfolderSpace().test()

        [pytest_run] = _pytest_runs(runs)
        assert pytest_run.cmd.startswith("uv run pytest tests/unit/ --cov=src ")
        assert pytest_run.cwd == "python"

    def test_test_all_and_integration_find_the_project_tests(
        self, project: Path, dry: Context, runs: list[Run]
    ) -> None:
        (project / "python" / "tests" / "unit").mkdir(parents=True)
        (project / "python" / "tests" / "integration").mkdir()

        with dry:
            space = SubfolderSpace()
            space.test_all()
            space.test_integration()

        assert [(run.cmd.split()[3], run.cwd) for run in _pytest_runs(runs)] == [
            ("tests/unit/", "python"),
            ("tests/integration/", "python"),
            ("tests/integration/", "python"),
        ]

    def test_test_all_ignores_unit_tests_at_the_bakebook_root(
        self, project: Path, dry: Context, runs: list[Run]
    ) -> None:
        (project / "tests" / "unit").mkdir(parents=True)

        with dry:
            SubfolderSpace().test_all()

        assert _pytest_runs(runs) == []

    def test_reads_the_project_version_and_name(self, project: Path) -> None:
        with context(chdir=project):
            space = SubfolderSpace()

            assert (space._version, space._package_name) == ("1.2.3", "member")

    def test_sets_the_version_in_the_project_folder(self, dry: Context, runs: list[Run]) -> None:
        with dry:
            SubfolderSpace().version("9.9.9")

        assert runs == [Run("uv version 9.9.9", "python")]

    def test_requires_python_from_the_project_venv(self, project: Path) -> None:
        with context(chdir=project):
            python_paths = SubfolderSpace()._get_required_cli_tools()["python"] or set()

        bin_name = "Scripts" if sys.platform == "win32" else "bin"
        assert python_paths == {project / "python" / ".venv" / bin_name}

    def test_ci_caches_the_project_venv_and_hashes_its_lockfile(self, project: Path) -> None:
        # a uv.lock above a project outside any uv workspace belongs to another project
        (project / "uv.lock").write_text("")

        with context(chdir=project):
            space = SubfolderSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert "${{ github.workspace }}/python/.venv" in paths
        assert "${{ github.workspace }}/.venv" not in paths
        assert "python/uv.lock" in key_files
        assert "uv.lock" not in key_files

    def test_install_and_update_sync_the_project_folder(
        self, project: Path, runs: list[Run]
    ) -> None:
        with context(chdir=project, dry_run=True):
            space = SubfolderSpace()
            install = space._get_install_commands()
            space.update(no_tiers=True, include=["uv-upgrade"])

        assert "uv sync --all-extras --all-groups --frozen --directory python" in install
        assert runs == [
            Run("uv lock --upgrade", "python"),
            Run("uv sync --all-extras --all-groups --directory python"),
        ]

    def test_setup_dev_installs_the_python_the_project_folder_pins(
        self, project: Path, runs: list[Run]
    ) -> None:
        with context(chdir=project, dry_run=True):
            SubfolderSpace().setup_dev(no_tiers=True, include=["uv-python-install"])

        assert runs == [Run("uv python install", "python")]


class TestDefaultProjectFolder:
    def test_runs_everything_at_the_bakebook_root(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runs: list[Run]
    ) -> None:
        (tmp_path / "tests" / "unit").mkdir(parents=True)
        monkeypatch.chdir(tmp_path)
        write_pyproject(tmp_path)

        with context(chdir=tmp_path, dry_run=True):
            space = PythonSpace()
            space.lint(no_tiers=True, include=_PYTHON_LINT_STEPS)
            space.test()
            space.version("9.9.9")

        assert {run.cwd for run in runs} == {None}
        assert _pytest_runs(runs)[0].cmd.startswith("uv run pytest tests/unit/ --cov=src ")
        assert Run("uv version 9.9.9") in runs
