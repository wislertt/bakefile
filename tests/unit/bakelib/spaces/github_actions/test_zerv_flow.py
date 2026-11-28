import tomllib
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.github_actions import ZervFlowGitHubActionsSpace
from bakelib.spaces.python.lib import PythonLibSpace
from bakelib.spaces.python.space import PythonSpace
from bakelib.spaces.rust.space import RustSpace
from tests.utils.cli import exit_code

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
REUSABLE = {
    ".github/workflows/test.yml",
    ".github/workflows/pre-commit.yml",
    ".github/workflows/publish.yml",
}


class LibFlowFirst(ZervFlowGitHubActionsSpace, PythonLibSpace):
    bake_manage_content: bool = True


class LibFlowLast(PythonLibSpace, ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True


class AppFlow(ZervFlowGitHubActionsSpace, PythonSpace):
    bake_manage_content: bool = True


class LibDropsTest(ZervFlowGitHubActionsSpace, PythonLibSpace):
    bake_manage_content: bool = True

    def _get_github_actions_jobs(self) -> set[str]:
        return super()._get_github_actions_jobs() - {"python-test"}


class FlowOnly(ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True


class RustFlow(ZervFlowGitHubActionsSpace, RustSpace):
    bake_manage_content: bool = True


class PythonNoFlow(PythonLibSpace):
    bake_manage_content: bool = True


class UnknownJob(ZervFlowGitHubActionsSpace, PythonSpace):
    bake_manage_content: bool = True

    def _get_github_actions_jobs(self) -> set[str]:
        return super()._get_github_actions_jobs() | {"node-test"}


def _sync(space_cls: type[BaseSpace], project: Path) -> dict[str, str]:
    project.mkdir(parents=True, exist_ok=True)
    with context(chdir=project, dry_run=False), pytest.MonkeyPatch.context() as mp:
        mp.chdir(project)
        space_cls().managed_content_sync()
    return {
        p.relative_to(project).as_posix(): p.read_text() for p in project.rglob("*") if p.is_file()
    }


def _workflows(files: dict[str, str]) -> set[str]:
    return {path for path in files if path.startswith(".github/workflows/")}


def _lock(project: Path, path: str) -> dict:
    return tomllib.loads((project / "bake.lock").read_text())["managed-content"][path]


class TestJobNames:
    def test_base_space_asks_for_no_flow_job(self) -> None:
        assert BaseSpace()._get_github_actions_jobs() == set()

    def test_python_space_asks_for_test_and_pre_commit(self) -> None:
        assert PythonSpace()._get_github_actions_jobs() == {"python-test", "python-pre-commit"}

    def test_python_lib_space_adds_pypi_publish(self) -> None:
        assert PythonLibSpace()._get_github_actions_jobs() == {
            "python-test",
            "python-pre-commit",
            "pypi-publish",
        }


class TestZervFlowJobs:
    def test_both_base_orders_render_identical_files(self, tmp_path: Path) -> None:
        assert _sync(LibFlowFirst, tmp_path / "first") == _sync(LibFlowLast, tmp_path / "last")

    def test_lib_gets_every_reusable_workflow(self, tmp_path: Path) -> None:
        files = _sync(LibFlowFirst, tmp_path)

        assert _workflows(files) >= REUSABLE

    @pytest.mark.parametrize("path", [CI, CD])
    def test_jobs_are_inserted_in_catalog_order(self, tmp_path: Path, path: str) -> None:
        text = _sync(LibFlowLast, tmp_path)[path]

        test = text.index("uses: $/.github/workflows/test.yml")
        pre_commit = text.index("uses: $/.github/workflows/pre-commit.yml")
        publish = text.index("uses: $/.github/workflows/publish.yml")
        assert test < pre_commit < publish < text.index("# (editable) more jobs below")

    def test_ci_publishes_to_test_pypi_on_the_pre_release_label(self, tmp_path: Path) -> None:
        text = _sync(LibFlowFirst, tmp_path)[CI]

        assert "    publish-test-pypi:\n" in text
        assert "needs.check-pre-release.outputs.has_label == 'true'" in text

    def test_cd_publishes_to_pypi(self, tmp_path: Path) -> None:
        text = _sync(LibFlowFirst, tmp_path)[CD]

        assert "    publish-pypi:\n" in text
        assert "registry: pypi\n" in text

    def test_app_gets_no_publish_workflow(self, tmp_path: Path) -> None:
        files = _sync(AppFlow, tmp_path)

        assert _workflows(files) & REUSABLE == REUSABLE - {".github/workflows/publish.yml"}
        assert "publish" not in files[CI]
        assert "publish" not in files[CD]

    def test_a_repo_drops_a_job_by_subtracting_its_name(self, tmp_path: Path) -> None:
        files = _sync(LibDropsTest, tmp_path)

        assert ".github/workflows/test.yml" not in files
        assert "test.yml" not in files[CI]
        assert "uses: $/.github/workflows/pre-commit.yml" in files[CI]

    def test_rust_only_space_gets_no_flow_job(self, tmp_path: Path) -> None:
        files = _sync(RustFlow, tmp_path)
        flow_only = _sync(FlowOnly, tmp_path / "flow")

        assert not _workflows(files) & REUSABLE
        assert files[CI] == flow_only[CI]
        assert files[CD] == flow_only[CD]

    def test_without_the_flow_names_do_nothing(self, tmp_path: Path) -> None:
        files = _sync(PythonNoFlow, tmp_path)

        assert not _workflows(files)

    def test_unknown_name_fails_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.chdir(tmp_path)
        with context(chdir=tmp_path, dry_run=False):
            code = exit_code(UnknownJob().managed_content_sync)

        assert code == 2
        assert "node-test" in strip_ansi(capsys.readouterr().err)
        assert list(tmp_path.iterdir()) == []


class TestFlowJobIsEditable:
    @pytest.mark.parametrize("path", [CI, CD])
    def test_edit_inside_an_inserted_job_is_kept(self, tmp_path: Path, path: str) -> None:
        workflow = tmp_path / path
        _sync(LibFlowFirst, tmp_path)
        edited = workflow.read_text().replace(
            "uses: $/.github/workflows/pre-commit.yml\n",
            "uses: $/.github/workflows/pre-commit.yml\n        with:\n            fast: true\n",
        )
        workflow.write_text(edited)
        _sync(LibFlowFirst, tmp_path)

        assert workflow.read_text() == edited
        assert set(_lock(tmp_path, path)["editable"]) == {"job_python_pre_commit"}
