from pathlib import Path
from typing import ClassVar

import pytest
import yaml

from bake.utils.exceptions import BakebookError
from bakelib.managed_content import ManagedContent, ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.github_actions import (
    ZERV_FLOW,
    ZERV_FLOW_BASE,
    ZervFlowGitHubActionsSpace,
    ZervFlowJobs,
)
from bakelib.spaces.misc import CodecovSpace
from bakelib.spaces.node import BunSpace
from bakelib.spaces.python import PythonSpace
from tests.utils.sync import files_of, in_project, sync_error

CODECOV_YML = ".codecov.yml"
TEST_WORKFLOW = ".github/workflows/test.yml"
LEG_WORKFLOW = ".github/workflows/test-leg.yml"


class PythonFlow(ZervFlowGitHubActionsSpace, PythonSpace):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW


class CoveredPython(CodecovSpace, PythonFlow): ...


class CoveredPythonAfterTheFlow(PythonFlow, CodecovSpace): ...


class CoveredBun(CodecovSpace, ZervFlowGitHubActionsSpace, BunSpace):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW


class CoveredBunWithFiles(CoveredBun):
    def _get_ci_report_files(self) -> set[str]:
        return {"coverage/lcov.info"}


def _sync(space: type[BaseSpace], project: Path) -> dict[str, str]:
    with in_project(project):
        space().managed_content_sync()
    return files_of(project)


def _wanted_uploads(files: dict[str, str]) -> int:
    return yaml.safe_load(files[CODECOV_YML])["codecov"]["notify"]["after_n_builds"]


class TestListingTheSpace:
    def test_a_python_flow_alone_uploads_nothing(self, tmp_path: Path) -> None:
        files = _sync(PythonFlow, tmp_path)

        assert not {CODECOV_YML, LEG_WORKFLOW} & files.keys()
        assert "upload_coverage" not in files[TEST_WORKFLOW]
        assert "id-token" not in files[TEST_WORKFLOW]

    @pytest.mark.parametrize("space", [CoveredPython, CoveredPythonAfterTheFlow])
    def test_it_adds_the_upload_its_input_and_the_config_in_either_base_order(
        self, tmp_path: Path, space: type[BaseSpace]
    ) -> None:
        files = _sync(space, tmp_path)

        assert "- name: upload-coverage-reports-to-codecov\n" in files[LEG_WORKFLOW]
        assert "id-token: write # upload coverage to Codecov by OIDC\n" in files[LEG_WORKFLOW]
        assert "sonarqube-scan" not in files[LEG_WORKFLOW]
        assert "            upload_coverage:\n" in files[TEST_WORKFLOW]
        assert _wanted_uploads(files) == 2 * 5

    def test_another_stack_uploads_the_files_it_names(self, tmp_path: Path) -> None:
        files = _sync(CoveredBunWithFiles, tmp_path)

        assert "coverage/lcov.info\n" in files[LEG_WORKFLOW]
        assert _wanted_uploads(files) == 2

    def test_with_no_coverage_file_sync_fails_naming_the_hook(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(CoveredBun, tmp_path, capsys)

        assert "CodecovSpace: no Space names a coverage file" in err
        assert "`_get_ci_report_files()`" in err


class TestNoGeneratedTestWorkflow:
    @pytest.mark.parametrize(
        "flow",
        [
            ZERV_FLOW_BASE,
            ZervFlowJobs(workflows={TEST_WORKFLOW: ManagedFile.from_text("name: mine\n")}),
        ],
        ids=["none", "replaced"],
    )
    def test_in_a_flow_without_one_it_fails_at_load(self, flow: ZervFlowJobs) -> None:
        class MyBakebook(CoveredPython):
            zerv_flow = flow

        with pytest.raises(
            BakebookError, match=r"`CodecovSpace` adds its step to the test workflow"
        ):
            MyBakebook()

    def test_with_no_flow_it_fails_at_load(self) -> None:
        class MyBakebook(CodecovSpace, PythonSpace):
            bake_manage_content = True

        with pytest.raises(BakebookError, match=r"remove `CodecovSpace`"):
            MyBakebook()


class OtherFlow(BaseSpace):
    bake_manage_content = True
    uploads: ClassVar[int] = 7

    def _writes_ci_tests(self) -> bool:
        return True

    def _get_ci_report_files(self) -> set[str]:
        return {"coverage.xml"}

    def _get_ci_uploads_waited(self, content: ManagedContent) -> int | None:  # noqa: ARG002
        return self.uploads


class FlowWithNoCount(CodecovSpace):
    bake_manage_content = True

    def _writes_ci_tests(self) -> bool:
        return True

    def _get_ci_report_files(self) -> set[str]:
        return {"coverage.xml"}


class OtherFlowFirst(OtherFlow, CodecovSpace): ...


class OtherFlowLast(CodecovSpace, OtherFlow): ...


@pytest.mark.parametrize("space", [OtherFlowFirst, OtherFlowLast])
def test_the_count_comes_from_the_hook_of_any_flow(tmp_path: Path, space: type[BaseSpace]) -> None:
    assert _wanted_uploads(_sync(space, tmp_path)) == 7


def test_a_flow_that_gives_no_count_fails_naming_both_ways_out(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    err = sync_error(FlowWithNoCount, tmp_path, capsys)

    assert "return it from `_get_ci_uploads_waited()`" in err
    assert "`.detach()` on the entry '.codecov.yml'" in err


OWN_COVERAGE = (
    "coverage:\n    status:\n        patch:\n            default:\n                target: 100%\n"
)
OS_AXIS = "os: [ubuntu-26.04, windows-2025, macos-26]"
VERSIONS = "${{ fromJson(inputs.python_versions) }}"


TWO_AXES = {"python-version": VERSIONS, "extra": "[all, none, some]"}


class PythonWithMatrix(CoveredPython):
    matrix: ClassVar[dict[str, str]] = {}

    def _get_ci_test_matrix(self) -> dict[str, str]:
        return self.matrix


class DetachesFiles(CoveredPython):
    detached: ClassVar[tuple[str, ...]] = ()

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        return files | {path: files[path].detach() for path in self.detached}


class DetachesTest(DetachesFiles):
    detached = (TEST_WORKFLOW,)


class DetachesCodecov(DetachesFiles):
    detached = (CODECOV_YML,)


class DetachesBoth(DetachesFiles):
    detached = (TEST_WORKFLOW, CODECOV_YML)


class CodecovOwner(BaseSpace):
    bake_manage_content = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        own = ManagedFile.from_text("comment: false\n")
        return {**super()._get_managed_files(), CODECOV_YML: own}


class WorkflowOwner(BaseSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        own = ManagedFile.from_text("name: mine\n")
        return {**super()._get_managed_files(), TEST_WORKFLOW: own}


class OwnedTestFirst(WorkflowOwner, PythonFlow, CodecovSpace): ...


class FlowBeforeCodecovOwner(CoveredPython, CodecovOwner): ...


class CodecovOwnerBeforeFlow(CodecovOwner, PythonWithMatrix):
    # a matrix bake cannot count, which the owner's file does not ask for
    matrix: ClassVar[dict[str, str]] = {
        "python-version": VERSIONS,
        "include": "[{os: ubuntu-26.04-arm}]",
    }


class TestCodecovFile:
    def test_codecov_waits_for_the_linux_and_windows_runs(self, tmp_path: Path) -> None:
        assert _wanted_uploads(_sync(CoveredPython, tmp_path)) == 2 * 5

    @pytest.mark.parametrize(
        ("systems", "waited"),
        [
            ("ubuntu-26.04", 5),
            ("ubuntu-26.04, ubuntu-26.04-arm, macos-26", 10),
            ("macos-26", 5),
            ("ubuntu-26.04, macOS-26, [self-hosted, macOS]", 5),
        ],
        ids=["linux", "two-linux", "macos-alone", "macos-as-github-labels-it"],
    )
    def test_the_count_follows_the_systems_the_repo_writes_in_the_block(
        self, tmp_path: Path, systems: str, waited: int
    ) -> None:
        text = _sync(CoveredPython, tmp_path)[TEST_WORKFLOW]
        assert OS_AXIS in text
        (tmp_path / TEST_WORKFLOW).write_text(text.replace(OS_AXIS, f"os: [{systems}]"))

        files = _sync(CoveredPython, tmp_path)

        assert _wanted_uploads(files) == waited
        assert f"os: [{systems}]" in files[TEST_WORKFLOW]

    def test_the_count_multiplies_every_axis(self, tmp_path: Path) -> None:
        space_cls = type("TwoAxes", (PythonWithMatrix,), {"matrix": TWO_AXES})

        assert _wanted_uploads(_sync(space_cls, tmp_path)) == 2 * 5 * 3

    @pytest.mark.parametrize(
        ("matrix", "message"),
        [
            (
                {"python-version": VERSIONS, "include": "[{os: ubuntu-26.04-arm}]"},
                "as 'include' in the matrix",
            ),
            (
                {"python-version": VERSIONS, "exclude": "[{os: windows-2025}]"},
                "as 'exclude' in the matrix",
            ),
            ({"python-version": "${{ fromJson(vars.VERSIONS) }}"}, "as 'python-version' in the"),
            ({"python-version": "${{ fromJson(inputs.unknown) }}"}, "as 'python-version' in the"),
        ],
        ids=["include", "exclude", "other-expression", "unknown-input"],
    )
    def test_a_matrix_bake_cannot_count_fails_naming_the_way_out(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        matrix: dict[str, str],
        message: str,
    ) -> None:
        space_cls = type("OddMatrix", (PythonWithMatrix,), {"matrix": matrix})

        err = sync_error(space_cls, tmp_path, capsys)

        assert f"cannot count the coverage uploads, {message}" in err
        assert "return your own count from `_get_ci_uploads_waited()`" in err

    @pytest.mark.parametrize(
        "config",
        [
            "codecov.yml",
            "codecov.yaml",
            ".codecov.yaml",
            ".github/codecov.yml",
            ".github/.codecov.yml",
            ".github/codecov.yaml",
            ".github/.codecov.yaml",
            "dev/codecov.yml",
            "dev/.codecov.yml",
            "dev/codecov.yaml",
            "dev/.codecov.yaml",
        ],
    )
    def test_a_hand_written_config_stops_sync_wherever_codecov_looks(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, config: str
    ) -> None:
        other = tmp_path / config
        other.parent.mkdir(exist_ok=True)
        other.write_text(OWN_COVERAGE)

        err = sync_error(CoveredPython, tmp_path, capsys)

        assert f"the repo has its own Codecov config {config}" in err
        assert "editable block 'repo' of .codecov.yml" in err

        other.unlink()
        text = _sync(CoveredPython, tmp_path)[CODECOV_YML]
        (tmp_path / CODECOV_YML).write_text(text + OWN_COVERAGE)
        assert _sync(CoveredPython, tmp_path)[CODECOV_YML] == text + OWN_COVERAGE

    def test_a_hand_written_file_at_the_managed_path_gets_the_steps_that_keep_its_settings(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / CODECOV_YML).write_text(OWN_COVERAGE)
        err = sync_error(CoveredPython, tmp_path, capsys)
        assert "exists without the managed header; copy its settings, delete it and sync" in err
        assert "editable block 'repo' of .codecov.yml" in err
        assert "--force" not in err

        with in_project(tmp_path):
            CoveredPython().managed_content_sync(force=True)

        written = _sync(CoveredPython, tmp_path / "new")[CODECOV_YML]
        assert (tmp_path / CODECOV_YML).read_text() == written

    def test_what_the_repo_block_holds_is_the_repo_s_own_affair(self, tmp_path: Path) -> None:
        text = _sync(CoveredPython, tmp_path)[CODECOV_YML]
        own = f"{text}codecov:\n    branch: main\n"
        (tmp_path / CODECOV_YML).write_text(own)

        assert _sync(CoveredPython, tmp_path)[CODECOV_YML] == own

    def test_the_repo_s_own_count_replaces_one_bake_cannot_make(self, tmp_path: Path) -> None:
        class OwnCount(PythonWithMatrix):
            matrix: ClassVar[dict[str, str]] = {"include": "[{os: ubuntu-26.04-arm}]"}

            def _get_ci_uploads_waited(self, content: ManagedContent) -> int | None:  # noqa: ARG002
                return 3

        assert _wanted_uploads(_sync(OwnCount, tmp_path)) == 3

    def test_a_flow_whose_test_yml_another_space_replaced_names_that_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(OwnedTestFirst, tmp_path, capsys)

        assert f"{TEST_WORKFLOW!r}" in err
        assert "already manages" in err

    def test_a_space_that_already_manages_the_config_is_not_overwritten(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(FlowBeforeCodecovOwner, tmp_path / "after", capsys)
        assert "a Space already manages" in err
        assert f"{CODECOV_YML!r}" in err

        files = _sync(CodecovOwnerBeforeFlow, tmp_path / "before")
        assert files[CODECOV_YML].endswith("comment: false\n")

    def test_a_repo_that_writes_its_own_test_yml_keeps_its_own_count(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DetachesTest, tmp_path / "test", capsys)

        assert ".codecov.yml counts the coverage uploads of the test workflow" in err
        assert "`.detach()` on the entry '.codecov.yml'" in err
        assert CODECOV_YML not in _sync(DetachesCodecov, tmp_path / "codecov")
        assert not {CODECOV_YML, TEST_WORKFLOW} & _sync(DetachesBoth, tmp_path / "both").keys()

    def test_a_lock_bake_cannot_read_is_named_by_the_sync_that_follows(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(CoveredPython, tmp_path)
        (tmp_path / "bake.lock").write_text("<<<<<<<")

        assert "bake.lock" in sync_error(CoveredPython, tmp_path, capsys)
