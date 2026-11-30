import contextlib
import tomllib
from collections.abc import Generator
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces import github_actions
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.github_actions import (
    ZERV_CD_VERSIONING,
    ZERV_CHECK_DEPLOY_ENV_LABELS,
    ZERV_CHECK_DEPLOY_LABEL,
    ZERV_CI_VERSIONING,
    ZERV_CI_VERSIONING_MINIMAL,
    ZERV_FLOW_BASE,
    ZERV_FLOW_PYTHON,
    ZERV_FLOW_PYTHON_LIB,
    ZERV_PRE_COMMIT,
    ZERV_PUBLISH_PYPI,
    ZERV_PYTHON_LIB_WORKFLOWS,
    ZERV_PYTHON_WORKFLOWS,
    ZERV_TEST,
    ZervFlowGitHubActionsSpace,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowSection,
    ZervFlowWorkflow,
    read_zerv_flow_jobs,
)
from bakelib.spaces.python import PythonLibSpace, PythonSpace
from tests.utils.cli import exit_code

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
TEST_WORKFLOW = ".github/workflows/test.yml"
PRE_COMMIT_WORKFLOW = ".github/workflows/pre-commit.yml"
PUBLISH_WORKFLOW = ".github/workflows/publish.yml"
SEMANTIC_PR_WORKFLOW = ".github/workflows/semantic-pull-request.yml"
RULE = "    # ====================================================\n"
MORE_JOBS = "    # (editable) more jobs below\n"
PIN = "        # (editable) pin\n"
VERSIONING_BANNER = f"{RULE}    # Versioning and Release\n{RULE}"
TEST_AND_LINT_BANNER = f"{RULE}    # Test and Lint\n{RULE}"
TEST_AND_LINT = (
    f"\n{TEST_AND_LINT_BANNER}"
    "    test:\n"
    "        uses: ./.github/workflows/test.yml\n"
    "\n"
    "    pre-commit:\n"
    "        uses: ./.github/workflows/pre-commit.yml\n"
    f"\n{MORE_JOBS}"
)
DEPLOY_BANNER = f"{RULE}    # Deployment without environment\n{RULE}"
DEPLOY_ENV_BANNER = f"{RULE}    # Deployment with environment\n{RULE}"
DEPLOY_PUBLISH_PYPI = (
    f"\n{DEPLOY_BANNER}"
    "    publish-pypi:\n"
    "        needs: zerv-versioning\n"
    "        uses: ./.github/workflows/publish.yml\n"
    f"\n{MORE_JOBS}"
)
EMPTY_EXTRA = f"\n{RULE}    # Extra\n{RULE}{MORE_JOBS}"
COMPANY_VERSIONING = Path(__file__).parent / "company-versioning.yml"
COMPANY_ZERV_VERSIONING = """\
needs: semantic-release
uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@v1
with:
    schema: standard-base-prerelease-post-dev-context
"""
AFFECTED_PROJECTS = ZervFlowJob("affected-projects", "uses: company/affected.yml@v1\n")
COMPANY_PRE_COMMIT = "uses: company/workflows/.github/workflows/pre-commit.yml@v1\n"
TEST_JOB = "uses: ./.github/workflows/test.yml\n"
PRE_COMMIT_JOB = "uses: ./.github/workflows/pre-commit.yml\n"
PUBLISH_PYPI_JOB = "needs: zerv-versioning\nuses: ./.github/workflows/publish.yml\n"


class FlowOnly(ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True


class PythonJobs(ZervFlowGitHubActionsSpace):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            workflow.test_and_lint.jobs.append(ZervFlowJob("test", TEST_JOB))
            workflow.test_and_lint.jobs.append(ZervFlowJob("pre-commit", PRE_COMMIT_JOB))
        for path in (TEST_WORKFLOW, PRE_COMMIT_WORKFLOW):
            jobs.workflows[path] = ManagedFile(github_actions.__name__, path.rsplit("/", 1)[-1])
        return jobs


class PublishJobs(PythonJobs):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.deploy.jobs.append(ZervFlowJob("publish-pypi", PUBLISH_PYPI_JOB))
        jobs.workflows[PUBLISH_WORKFLOW] = ManagedFile(github_actions.__name__, "publish.yml")
        return jobs


class FlowFirst(PythonJobs, PythonSpace):
    bake_manage_content: bool = True


class FlowLast(PythonSpace, PythonJobs):
    bake_manage_content: bool = True


class FlowLib(PublishJobs, PythonLibSpace):
    bake_manage_content: bool = True


class LibFlowLast(PythonLibSpace, PublishJobs):
    bake_manage_content: bool = True


class FlowWithPythonLib(ZervFlowGitHubActionsSpace, PythonLibSpace):
    bake_manage_content: bool = True


class PythonNoFlow(PythonLibSpace):
    bake_manage_content: bool = True


class ShowsCiExtra(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.shown = True
        return jobs


class CompanySpace(PythonJobs):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            section = workflow.test_and_lint
            section.jobs[section.index("pre-commit")] = ZervFlowJob(
                "pre-commit", COMPANY_PRE_COMMIT
            )
            section.jobs.append(ZervFlowJob("lint-docs", "uses: company/docs.yml@v1\n"))
        del jobs.workflows[PRE_COMMIT_WORKFLOW]
        return jobs


class CompanyRepo(CompanySpace, PythonSpace):
    bake_manage_content: bool = True


class PlacesJobs(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            section = workflow.test_and_lint
            section.jobs.insert(0, ZervFlowJob("first", "uses: company/first.yml@v1\n"))
            section.jobs.append(ZervFlowJob("last", "uses: company/last.yml@v1\n"))
            section.jobs.insert(
                section.index("pre-commit"),
                ZervFlowJob("between", "uses: company/between.yml@v1\n"),
            )
        return jobs


class ReplacesTest(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            section = workflow.test_and_lint
            section.jobs[section.index("test")] = ZervFlowJob("test", "uses: company/test.yml@v1\n")
        return jobs


class DropsTest(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            del workflow.test_and_lint.jobs[workflow.test_and_lint.index("test")]
        del jobs.workflows[TEST_WORKFLOW]
        return jobs


class AnchorsOnMissingJob(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.ci.test_and_lint
        section.jobs.insert(section.index("renamed"), ZervFlowJob("mine", "uses: a.yml\n"))
        return jobs


class TwiceInOneSection(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.test_and_lint.jobs.append(ZervFlowJob("test", "uses: company/other.yml@v1\n"))
        return jobs


class Clash(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.jobs.append(ZervFlowJob("test", "uses: $/.github/workflows/other.yml\n"))
        return jobs


class ClaimsFlowPath(FlowOnly):
    claimed: ClassVar[str] = CI

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.workflows[self.claimed] = ManagedFile(github_actions.__name__, "test.yml")
        return jobs


class ClaimsReleaserc(ClaimsFlowPath):
    claimed: ClassVar[str] = ".releaserc.mjs"


class OtherOwner(BaseSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            TEST_WORKFLOW: ManagedFile.from_text("name: other\n"),
        }


class DeclaresTestWorkflow(ZervFlowGitHubActionsSpace):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.workflows[TEST_WORKFLOW] = ManagedFile(github_actions.__name__, "test.yml")
        return jobs


class FlowBeforeOtherOwner(DeclaresTestWorkflow, OtherOwner):
    bake_manage_content: bool = True


class OtherOwnerBeforeFlow(OtherOwner, DeclaresTestWorkflow):
    bake_manage_content: bool = True


class ChangesTestTimeout(DeclaresTestWorkflow):
    bake_manage_content: bool = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[TEST_WORKFLOW] = files[TEST_WORKFLOW].set_default("test_timeout", "45")
        return files


class AssignsLists(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning = ()  # ty: ignore[invalid-assignment]
        jobs.ci.extra = [AFFECTED_PROJECTS]  # ty: ignore[invalid-assignment]
        jobs.ci.extra.jobs.append(ZervFlowJob("mine", "uses: a.yml\n"))
        return jobs


class AssignsOneSectionTwice(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = ZervFlowSection([ZervFlowJob("mine", "uses: a.yml\n")])
        jobs.ci.extra = section
        jobs.cd.deploy = section
        jobs.cd.deploy.jobs.append(ZervFlowJob("cd-only", "uses: a.yml\n"))
        return jobs


class AnchorsOnSectionAssignedTwice(AssignsOneSectionTwice):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.index("absent")
        return jobs


class PreviousLayout(FlowOnly):
    # ci and cd as written before sections, with the `space_jobs` and `jobs` blocks
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        for path in (CI, CD):
            source = (
                files[path]
                .read_template()
                .replace(
                    "    {% hook zerv_flow_sections %}\n",
                    "\n    # (editable) jobs\n{% editable space_jobs %}\n{% endeditable %}\n"
                    "\n    # (editable) more jobs below\n{% editable jobs %}\n{% endeditable %}\n",
                )
            )
            files[path] = ManagedFile.from_text(source)
        return files


class MinimalVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs = list(ZERV_CI_VERSIONING_MINIMAL)
        return jobs


class CompanyVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs = list(read_zerv_flow_jobs(COMPANY_VERSIONING))
        return jobs


class CompanyCdZervVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.cd.versioning
        section.jobs[section.index("zerv-versioning")] = ZervFlowJob(
            "zerv-versioning", COMPANY_ZERV_VERSIONING
        )
        return jobs


class ExtraVersioningJob(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs.append(AFFECTED_PROJECTS)
        jobs.cd.versioning.jobs.append(AFFECTED_PROJECTS)
        return jobs


class ClearedVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs.clear()
        jobs.cd.versioning.jobs.clear()
        return jobs


class ClashesWithVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.jobs.append(ZervFlowJob("tag-pre-release", "uses: company/tag.yml@v1\n"))
        return jobs


class ClashesWithCompanyVersioning(CompanyVersioning):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy.jobs.append(ZervFlowJob("affected-projects", "uses: company/other.yml@v1\n"))
        return jobs


class ClashesWithCdVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.test_and_lint.jobs.append(
            ZervFlowJob("semantic-release", "uses: company/release.yml@v1\n")
        )
        return jobs


@contextlib.contextmanager
def _in_project(project: Path) -> Generator[None]:
    project.mkdir(parents=True, exist_ok=True)
    with context(chdir=project, dry_run=False), pytest.MonkeyPatch.context() as mp:
        mp.chdir(project)
        yield


def _files(project: Path) -> dict[str, str]:
    return {
        p.relative_to(project).as_posix(): p.read_text() for p in project.rglob("*") if p.is_file()
    }


def _sync(space_cls: type[BaseSpace], project: Path) -> dict[str, str]:
    with _in_project(project):
        space_cls().managed_content_sync()
    return _files(project)


def _sync_error(space_cls: type[BaseSpace], project: Path, capsys: pytest.CaptureFixture) -> str:
    with _in_project(project):
        before = _files(project)
        code = exit_code(space_cls().managed_content_sync)
    assert code == 2
    assert _files(project) == before
    return strip_ansi(capsys.readouterr().err)


def _workflows(files: dict[str, str]) -> set[str]:
    return {path for path in files if path.startswith(".github/workflows/")}


def _lock(project: Path, path: str) -> dict:
    return tomllib.loads((project / "bake.lock").read_text())["managed-content"][path]


class TestSections:
    @pytest.mark.parametrize("path", [CI, CD])
    def test_flow_alone_renders_only_versioning_and_release(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(FlowOnly, tmp_path)[path]

        assert f"jobs:\n{VERSIONING_BANNER}" in text
        assert text.count("# ====") == 2
        last = 'v_major_minor }}"\n                ]\n' if path == CD else "}}\"]'\n"
        assert text.endswith(f"{last}\n{MORE_JOBS}")

    @pytest.mark.parametrize("path", [CI, CD])
    def test_jobs_declared_through_the_hook_render_under_test_and_lint(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(FlowFirst, tmp_path)[path]

        assert text.endswith(TEST_AND_LINT)
        assert set(_lock(tmp_path, path).get("editable", {})) == set()

    def test_the_hook_writes_the_reusable_workflows_its_jobs_call(self, tmp_path: Path) -> None:
        files = _sync(FlowFirst, tmp_path)

        assert {TEST_WORKFLOW, PRE_COMMIT_WORKFLOW} <= _workflows(files)
        assert PUBLISH_WORKFLOW not in files

    def test_a_cd_deployment_job_renders_in_deployment_without_environment(
        self, tmp_path: Path
    ) -> None:
        files = _sync(FlowLib, tmp_path)

        assert files[CD].endswith(TEST_AND_LINT + DEPLOY_PUBLISH_PYPI)
        assert files[CI].endswith(TEST_AND_LINT)
        assert PUBLISH_WORKFLOW in files

    def test_python_spaces_declare_no_zerv_flow_jobs(self, tmp_path: Path) -> None:
        files = _sync(FlowWithPythonLib, tmp_path)

        assert files == _sync(FlowOnly, tmp_path / "flow")
        assert _workflows(files) == {CI, CD, SEMANTIC_PR_WORKFLOW}

    @pytest.mark.parametrize(("first", "last"), [(FlowFirst, FlowLast), (FlowLib, LibFlowLast)])
    def test_both_base_orders_render_identical_files(
        self, tmp_path: Path, first: type[BaseSpace], last: type[BaseSpace]
    ) -> None:
        assert _sync(first, tmp_path / "first") == _sync(last, tmp_path / "last")

    def test_without_the_flow_python_space_writes_no_workflow(self, tmp_path: Path) -> None:
        assert not _workflows(_sync(PythonNoFlow, tmp_path))

    def test_shown_renders_an_empty_section_in_that_workflow_only(self, tmp_path: Path) -> None:
        files = _sync(ShowsCiExtra, tmp_path)

        assert files[CI].endswith(EMPTY_EXTRA)
        assert "Extra" not in files[CD]


class TestDeclaringJobs:
    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_space_replaces_a_job_by_name_and_adds_its_own_after(
        self, tmp_path: Path, path: str
    ) -> None:
        files = _sync(CompanyRepo, tmp_path)

        assert (
            "    pre-commit:\n"
            f"{PIN}"
            "        uses: company/workflows/.github/workflows/pre-commit.yml@v1\n"
            "\n"
            "    lint-docs:\n"
            f"{PIN}"
            "        uses: company/docs.yml@v1\n"
            f"\n{MORE_JOBS}"
        ) in files[path]
        assert files[path].index("    test:\n") < files[path].index("    pre-commit:\n")
        assert PRE_COMMIT_WORKFLOW not in files

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_job_goes_first_last_or_between_two_jobs_of_a_parent(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(PlacesJobs, tmp_path)[path]

        assert text.endswith(
            f"{TEST_AND_LINT_BANNER}"
            "    first:\n"
            f"{PIN}"
            "        uses: company/first.yml@v1\n"
            "\n"
            "    test:\n"
            "        uses: ./.github/workflows/test.yml\n"
            "\n"
            "    between:\n"
            f"{PIN}"
            "        uses: company/between.yml@v1\n"
            "\n"
            "    pre-commit:\n"
            "        uses: ./.github/workflows/pre-commit.yml\n"
            "\n"
            "    last:\n"
            f"{PIN}"
            "        uses: company/last.yml@v1\n"
            f"\n{MORE_JOBS}"
        )

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_replaced_job_keeps_its_position(self, tmp_path: Path, path: str) -> None:
        text = _sync(ReplacesTest, tmp_path)[path]

        assert text.endswith(
            f"{TEST_AND_LINT_BANNER}"
            "    test:\n"
            f"{PIN}"
            "        uses: company/test.yml@v1\n"
            "\n"
            "    pre-commit:\n"
            "        uses: ./.github/workflows/pre-commit.yml\n"
            f"\n{MORE_JOBS}"
        )

    def test_index_of_a_missing_job_fails_naming_the_section_and_the_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = _sync_error(AnchorsOnMissingJob, tmp_path, capsys)

        assert "'renamed'" in err
        assert "'test_and_lint'" in err
        assert list(tmp_path.iterdir()) == []

    def test_a_job_twice_in_one_section_fails_naming_the_section_and_the_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = _sync_error(TwiceInOneSection, tmp_path, capsys)

        assert "'test'" in err
        assert "twice in section 'test_and_lint'" in err
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize(
        ("space_cls", "path"), [(ClaimsFlowPath, CI), (ClaimsReleaserc, ".releaserc.mjs")]
    )
    def test_a_reusable_workflow_on_a_path_the_flow_writes_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, space_cls: type[BaseSpace], path: str
    ) -> None:
        err = _sync_error(space_cls, tmp_path, capsys)

        assert f"{path!r}" in err
        assert "workflows" in err

    @pytest.mark.parametrize("space_cls", [FlowBeforeOtherOwner, OtherOwnerBeforeFlow])
    def test_a_reusable_workflow_another_space_manages_fails_in_either_base_order(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, space_cls: type[BaseSpace]
    ) -> None:
        err = _sync_error(space_cls, tmp_path, capsys)

        assert (
            f"ZervFlowJobs.workflows declares {TEST_WORKFLOW!r}, which a Space already manages"
            in err
        )

    def test_a_child_space_still_changes_a_default_of_a_declared_reusable_workflow(
        self, tmp_path: Path
    ) -> None:
        files = _sync(ChangesTestTimeout, tmp_path)

        assert "timeout-minutes: 45 # (editable)\n" in files[TEST_WORKFLOW]

    def test_a_list_or_tuple_assigned_to_a_section_in_the_hook_renders_as_its_jobs(
        self, tmp_path: Path
    ) -> None:
        text = _sync(AssignsLists, tmp_path)[CI]

        assert text.endswith(
            f"{VERSIONING_BANNER}{MORE_JOBS}\n"
            f"{RULE}    # Extra\n{RULE}"
            "    affected-projects:\n"
            f"{PIN}"
            "        uses: company/affected.yml@v1\n\n"
            "    mine:\n"
            "        uses: a.yml\n"
            f"\n{MORE_JOBS}"
        )

    def test_one_section_assigned_to_two_places_becomes_two_sections(self, tmp_path: Path) -> None:
        files = _sync(AssignsOneSectionTwice, tmp_path)

        assert files[CD].endswith(
            f"{DEPLOY_BANNER}    mine:\n        uses: a.yml\n\n"
            f"    cd-only:\n        uses: a.yml\n\n{MORE_JOBS}"
        )
        assert files[CI].endswith(
            f"{RULE}    # Extra\n{RULE}    mine:\n        uses: a.yml\n\n{MORE_JOBS}"
        )

    def test_a_missing_job_in_a_section_assigned_twice_names_the_section_asked(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = _sync_error(AnchorsOnSectionAssignedTwice, tmp_path, capsys)

        assert "section 'extra' has no job 'absent'" in err

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_repo_drops_a_job_by_name(self, tmp_path: Path, path: str) -> None:
        files = _sync(DropsTest, tmp_path)

        assert "test.yml" not in files[path]
        assert "    pre-commit:\n" in files[path]
        assert TEST_WORKFLOW not in files

    def test_a_job_in_two_sections_fails_naming_both_and_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = _sync_error(Clash, tmp_path, capsys)

        assert "'test'" in err
        assert "test_and_lint" in err
        assert "extra" in err
        assert list(tmp_path.iterdir()) == []


def _versioning_jobs(text: str) -> str:
    return text.split(VERSIONING_BANNER, 1)[1].split(f"\n{MORE_JOBS}", 1)[0]


class TestVersioning:
    def test_ci_defaults_to_the_pre_release_set(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(FlowOnly, tmp_path)[CI])

        assert block.startswith("    check-pre-release:\n")
        assert "\n    zerv-versioning:\n" in block
        assert "\n    tag-pre-release:\n" in block
        assert "'standard-base-prerelease-post-dev'" in block

    def test_the_minimal_set_renders_zerv_versioning_only(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(MinimalVersioning, tmp_path)[CI])

        assert block == (
            "    zerv-versioning:\n"
            "        name: zerv-versioning\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
        )

    def test_a_company_set_read_from_a_yaml_file_replaces_the_default_set(
        self, tmp_path: Path
    ) -> None:
        text = _sync(CompanyVersioning, tmp_path)[CI]

        assert _versioning_jobs(text) == (
            "    affected-projects:\n"
            f"{PIN}"
            "        uses: company/workflows/.github/workflows/affected.yml@v1\n"
            "\n"
            "    zerv-versioning:\n"
            "        needs: affected-projects\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@v1\n"
            "        with:\n"
            "            schema: standard-base-prerelease-post-dev-context\n"
        )
        assert set(_lock(tmp_path, CI).get("editable", {})) == set()

    def test_cd_defaults_to_its_own_set_whatever_ci_declares(self, tmp_path: Path) -> None:
        cd = _sync(FlowOnly, tmp_path / "default")[CD]
        block = _versioning_jobs(cd)

        assert _sync(CompanyVersioning, tmp_path / "company")[CD] == cd
        assert block.startswith("    semantic-release:\n")
        assert block.index("\n    zerv-versioning:\n") < block.index(
            "\n    create-version-prefix-tags:\n"
        )

    def test_a_space_replaces_one_cd_versioning_job_in_place(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(CompanyCdZervVersioning, tmp_path)[CD])

        assert (
            "            fail_on_invalid_workflow_dispatch_ref: true\n"
            "\n"
            "    zerv-versioning:\n"
            "        needs: semantic-release\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@v1\n"
            "        with:\n"
            "            schema: standard-base-prerelease-post-dev-context\n"
            "\n"
            "    create-version-prefix-tags:\n"
        ) in block

    @pytest.mark.parametrize("path", [CI, CD])
    def test_an_extra_versioning_job_renders_after_the_set(self, tmp_path: Path, path: str) -> None:
        text = _sync(ExtraVersioningJob, tmp_path)[path]

        assert text.endswith(
            f"\n\n    affected-projects:\n{PIN}        uses: company/affected.yml@v1\n\n{MORE_JOBS}"
        )
        assert text.count("# ====") == 2

    @pytest.mark.parametrize("path", [CI, CD])
    def test_cleared_versioning_keeps_the_section_with_an_empty_block(
        self, tmp_path: Path, path: str
    ) -> None:
        assert _sync(ClearedVersioning, tmp_path)[path].endswith(
            f"jobs:\n{VERSIONING_BANNER}{MORE_JOBS}"
        )

    @pytest.mark.parametrize(
        ("space_cls", "job", "section"),
        [
            (ClashesWithVersioning, "tag-pre-release", "extra"),
            (ClashesWithCompanyVersioning, "affected-projects", "deploy"),
            (ClashesWithCdVersioning, "semantic-release", "test_and_lint"),
        ],
    )
    def test_a_job_named_like_a_versioning_job_fails_naming_both(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space_cls: type[BaseSpace],
        job: str,
        section: str,
    ) -> None:
        err = _sync_error(space_cls, tmp_path, capsys)

        assert f"{job!r}" in err
        assert "'versioning'" in err
        assert f"{section!r}" in err


class DeploysEverywhere(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            workflow.deploy_env.jobs.append(
                ZervFlowJob("deploy-app", "uses: company/deploy-app.yml@v1\n")
            )
            workflow.deploy.jobs.append(
                ZervFlowJob("deploy-docs", "uses: company/deploy-docs.yml@v1\n")
            )
        return jobs


class GatedCiDeploys(DeploysEverywhere):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_env.jobs.insert(0, ZERV_CHECK_DEPLOY_ENV_LABELS)
        jobs.ci.deploy.jobs.insert(0, ZERV_CHECK_DEPLOY_LABEL)
        return jobs


class ShowsCiDeploy(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy.shown = True
        return jobs


class DeclaresCiDeployGate(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy.jobs.append(ZERV_CHECK_DEPLOY_LABEL)
        return jobs


class ReplacesGate(DeclaresCiDeployGate):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.ci.deploy
        section.jobs[section.index(ZERV_CHECK_DEPLOY_LABEL.name)] = ZervFlowJob(
            ZERV_CHECK_DEPLOY_LABEL.name, "uses: company/gate.yml@v1\n"
        )
        return jobs


class ClashesWithOwnGate(DeclaresCiDeployGate):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy.jobs.append(ZervFlowJob("check-deploy-label", "uses: company/gate.yml@v1\n"))
        return jobs


class ClashesWithLaterGate(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.test_and_lint.jobs.append(
            ZervFlowJob("check-deploy-env-labels", "uses: company/gate.yml@v1\n")
        )
        jobs.ci.deploy_env.jobs.append(ZERV_CHECK_DEPLOY_ENV_LABELS)
        return jobs


class SameNameAsGateInCd(GatedCiDeploys):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.deploy.jobs.append(ZervFlowJob("check-deploy-label", "uses: company/gate.yml@v1\n"))
        return jobs


class TestGates:
    def test_a_gate_put_first_renders_before_the_deployment_with_environment_jobs(
        self, tmp_path: Path
    ) -> None:
        text = _sync(GatedCiDeploys, tmp_path)[CI]

        assert (
            f"{DEPLOY_ENV_BANNER}"
            "    check-deploy-env-labels:\n"
            "        name: check-deploy-env-labels\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy-* labels of the pull request\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-labels-with-prefix.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
            "        with:\n"
            '            prefix: "deploy-"\n'
            "\n"
            "    deploy-app:\n"
        ) in text

    def test_a_gate_put_first_renders_before_the_deployment_without_environment_jobs(
        self, tmp_path: Path
    ) -> None:
        text = _sync(GatedCiDeploys, tmp_path)[CI]

        assert (
            f"{DEPLOY_BANNER}"
            "    check-deploy-label:\n"
            "        name: check-deploy-label\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy label of the pull request\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
            "        with:\n"
            '            target_label: "deploy"\n'
            "\n"
            "    deploy-docs:\n"
        ) in text

    def test_the_flow_adds_no_gate_on_its_own(self, tmp_path: Path) -> None:
        files = _sync(DeploysEverywhere, tmp_path / "jobs")
        shown = _sync(ShowsCiDeploy, tmp_path / "shown")[CI]

        assert "check-deploy" not in files[CI] + files[CD] + shown
        assert shown.endswith(f"\n{DEPLOY_BANNER}{MORE_JOBS}")

    def test_a_declared_gate_renders_its_section(self, tmp_path: Path) -> None:
        files = _sync(DeclaresCiDeployGate, tmp_path)

        assert files[CI].endswith(f'            target_label: "deploy"\n\n{MORE_JOBS}')
        assert "check-deploy-env-labels" not in files[CI]
        assert "Deployment" not in files[CD]

    def test_a_space_replaces_a_gate_with_its_own(self, tmp_path: Path) -> None:
        text = _sync(ReplacesGate, tmp_path)[CI]

        assert text.endswith(
            f"    check-deploy-label:\n{PIN}        uses: company/gate.yml@v1\n\n{MORE_JOBS}"
        )

    @pytest.mark.parametrize(
        ("space_cls", "job", "places"),
        [
            (ClashesWithOwnGate, "check-deploy-label", ("twice in section 'deploy'",)),
            (
                ClashesWithLaterGate,
                "check-deploy-env-labels",
                ("'test_and_lint'", "'deploy_env'"),
            ),
        ],
    )
    def test_a_job_named_like_a_gate_fails_naming_both(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space_cls: type[BaseSpace],
        job: str,
        places: tuple[str, ...],
    ) -> None:
        err = _sync_error(space_cls, tmp_path, capsys)

        assert f"{job!r}" in err
        assert all(place in err for place in places)
        assert "(gate)" not in err

    def test_a_gate_name_is_free_in_cd(self, tmp_path: Path) -> None:
        assert "    check-deploy-label:\n" in _sync(SameNameAsGateInCd, tmp_path)[CD]

    def test_gates_declared_in_ci_only_leave_cd_without_them(self, tmp_path: Path) -> None:
        text = _sync(GatedCiDeploys, tmp_path)[CD]

        assert "    deploy-app:\n" in text
        assert "    deploy-docs:\n" in text
        assert "check-deploy" not in text


class DeclaresLint(ShowsCiDeploy):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.test_and_lint.jobs.append(ZervFlowJob("lint", "uses: company/lint.yml@v1\n"))
        return jobs


def _edit_last_block(project: Path, space_cls: type[BaseSpace], job: str) -> None:
    _sync(space_cls, project)
    workflow = project / CI
    workflow.write_text(workflow.read_text() + f"    {job}:\n        uses: a.yml\n")
    _sync(space_cls, project)


class TestEditedBlocks:
    def test_a_declared_job_named_like_a_job_added_to_a_deployment_block_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _edit_last_block(tmp_path, ShowsCiDeploy, "lint")
        capsys.readouterr()

        err = _sync_error(DeclaresLint, tmp_path, capsys)

        assert "'lint'" in err
        assert "'test_and_lint'" in err
        assert "'deploy'" in err

    def test_a_declared_job_named_like_a_job_added_to_the_versioning_block_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _edit_last_block(tmp_path, FlowOnly, "deploy-docs")
        capsys.readouterr()

        err = _sync_error(DeploysEverywhere, tmp_path, capsys)

        assert "'deploy-docs'" in err
        assert "'versioning'" in err
        assert "'deploy'" in err


class TestUpgrade:
    @pytest.mark.parametrize("path", [CI, CD])
    def test_edited_blocks_of_the_previous_layout_drop_with_a_note(
        self, tmp_path: Path, path: str, capsys: pytest.CaptureFixture
    ) -> None:
        workflow = tmp_path / path
        _sync(PreviousLayout, tmp_path)
        workflow.write_text(
            workflow.read_text().replace(
                "    # (editable) jobs\n", "    # (editable) jobs\n    lint:\n        uses: a.yml\n"
            )
        )
        _sync(PreviousLayout, tmp_path)
        capsys.readouterr()

        files = _sync(FlowFirst, tmp_path)

        assert files[path].endswith(TEST_AND_LINT)
        assert "lint:" not in files[path]
        assert f"{path}: editable block 'space_jobs' is no longer in the template" in strip_ansi(
            capsys.readouterr().err
        )

    def test_an_edited_section_that_stops_rendering_drops_with_a_note(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        workflow = tmp_path / CI
        _sync(ShowsCiExtra, tmp_path)
        workflow.write_text(workflow.read_text() + "    lint:\n        uses: a.yml\n")
        _sync(ShowsCiExtra, tmp_path)
        assert _lock(tmp_path, CI)["editable"] == {"extra": "    lint:\n        uses: a.yml\n"}
        capsys.readouterr()

        files = _sync(FlowOnly, tmp_path)

        assert "lint:" not in files[CI]
        assert f"{CI}: editable block 'extra' is no longer in the template" in strip_ansi(
            capsys.readouterr().err
        )


LINT_PIN = "pin_lint_company_workflows"
OWN_JOB = "    mine:\n        uses: a.yml\n"
MIXED_USES_JOB = """\
runs-on: ubuntu-24.04
steps:
    - uses: actions/checkout@v4
    - name: again
      uses: actions/checkout@v4 # v4
    - uses: Jdx/mise-action@v2
    - uses: ./local/action
    - uses: docker/login-action@{% editable my_own %}v3{% endeditable %}
"""


class DeclaresLintJob(FlowOnly):
    lint_job: ClassVar[str] = "uses: company/workflows/.github/workflows/lint.yml@v1\n"

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.test_and_lint.jobs.append(ZervFlowJob("lint", self.lint_job))
        return jobs


class DeclaresLintOnFirstCall(FlowOnly):
    calls: ClassVar[list[int]] = []

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        self.calls.append(1)
        if len(self.calls) == 1:
            jobs.ci.test_and_lint.jobs.append(ZervFlowJob("lint", DeclaresLintJob.lint_job))
        else:
            jobs.ci.test_and_lint.shown = True
        return jobs


class ChangedLintJob(DeclaresLintJob):
    lint_job: ClassVar[str] = (
        "uses: company/workflows/.github/workflows/lint.yml@v1\nwith:\n    strict: true\n"
    )


class MovedLintJob(DeclaresLintJob):
    lint_job: ClassVar[str] = "uses: other-org/lint/.github/workflows/lint.yml@v9\n"


class TakesLintOver(DeclaresLintJob):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.ci.test_and_lint
        del section.jobs[section.index("lint")]
        section.shown = True
        return jobs


class DeclaresStepsJob(FlowOnly):
    build_job: ClassVar[str] = MIXED_USES_JOB

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs.clear()
        jobs.ci.extra.jobs.append(ZervFlowJob("build", self.build_job))
        return jobs


SCRIPT_JOB = """\
runs-on: ubuntu-24.04
env:
    NOTE: |
        uses: o/env@v1
steps:
    - uses: actions/checkout@v4
      with:
          uses: o/input@v1
    - run: |
          cat > workflow.yml <<YAML
          uses: o/x@v1
          - uses: o/y@v1
          YAML
    - name: last
      uses: o/last@v1
"""
QUOTED_JOB = """\
runs-on: ubuntu-24.04
steps:
    - uses: "actions/checkout@v4"
    - name: mise
      uses: 'jdx/mise-action@v2' # v2
"""
REPEATS_JOB = """\
runs-on: ubuntu-24.04
steps:
    - uses: o/r-2@v1
    - uses: o/r@v2
    - uses: o/r@v3
"""


class DeclaresScriptJob(DeclaresStepsJob):
    build_job: ClassVar[str] = SCRIPT_JOB


class DeclaresQuotedJob(DeclaresStepsJob):
    build_job: ClassVar[str] = QUOTED_JOB


class DeclaresRepeatsJob(DeclaresStepsJob):
    build_job: ClassVar[str] = REPEATS_JOB


class SamePinBlockFromTwoJobs(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.jobs.append(ZervFlowJob("a-b", "uses: company/lint.yml@v1\n"))
        jobs.ci.extra.jobs.append(ZervFlowJob("a_b", "uses: company/lint.yml@v1\n"))
        return jobs


def _edit(project: Path, space_cls: type[BaseSpace], old: str, new: str) -> None:
    workflow = project / CI
    text = workflow.read_text()
    assert text.count(old) == 1
    workflow.write_text(text.replace(old, new))
    _sync(space_cls, project)


def _bump_lint_and_add_own_job(project: Path) -> None:
    _sync(DeclaresLintJob, project)
    _edit(project, DeclaresLintJob, "lint.yml@v1\n", "lint.yml@v2\n")
    _edit(
        project,
        DeclaresLintJob,
        f"lint.yml@v2\n\n{MORE_JOBS}",
        f"lint.yml@v2\n\n{MORE_JOBS}{OWN_JOB}",
    )


class TestOneOwnerPerJob:
    def test_a_changed_declared_job_arrives_after_a_pin_bump_and_an_own_job(
        self, tmp_path: Path
    ) -> None:
        _bump_lint_and_add_own_job(tmp_path)

        text = _sync(ChangedLintJob, tmp_path)[CI]

        assert text.endswith(
            f"{TEST_AND_LINT_BANNER}"
            "    lint:\n"
            f"{PIN}"
            "        uses: company/workflows/.github/workflows/lint.yml@v2\n"
            "        with:\n"
            "            strict: true\n"
            f"\n{MORE_JOBS}{OWN_JOB}"
        )
        assert _lock(tmp_path, CI)["editable"] == {LINT_PIN: "v2", "test_and_lint": OWN_JOB}

    def test_a_job_moved_to_another_repository_drops_the_stored_pin_with_a_note(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bump_lint_and_add_own_job(tmp_path)
        capsys.readouterr()

        text = _sync(MovedLintJob, tmp_path)[CI]

        assert "        uses: other-org/lint/.github/workflows/lint.yml@v9\n" in text
        assert "@v2" not in text
        assert f"{CI}: editable block {LINT_PIN!r} is no longer in the template" in strip_ansi(
            capsys.readouterr().err
        )
        assert _lock(tmp_path, CI)["editable"] == {"test_and_lint": OWN_JOB}

    def test_every_pinned_call_gets_a_marker_and_its_own_block(self, tmp_path: Path) -> None:
        text = _sync(DeclaresStepsJob, tmp_path)[CI]

        assert text.endswith(
            "    build:\n"
            "        runs-on: ubuntu-24.04\n"
            "        steps:\n"
            "            # (editable) pin\n"
            "            - uses: actions/checkout@v4\n"
            "            - name: again\n"
            "              # (editable) pin\n"
            "              uses: actions/checkout@v4 # v4\n"
            "            # (editable) pin\n"
            "            - uses: Jdx/mise-action@v2\n"
            "            - uses: ./local/action\n"
            "            - uses: docker/login-action@v3\n"
            f"\n{MORE_JOBS}"
        )

    def test_pin_blocks_are_named_by_job_owner_and_repository(self, tmp_path: Path) -> None:
        workflow = tmp_path / CI
        _sync(DeclaresStepsJob, tmp_path)
        bumped = workflow.read_text().replace("@v", "@x")
        workflow.write_text(bumped)

        _sync(DeclaresStepsJob, tmp_path)

        assert workflow.read_text() == bumped
        assert _lock(tmp_path, CI)["editable"] == {
            "pin_build_actions_checkout": "x4",
            "pin_build_actions_checkout_2": "x4 # v4",
            "pin_build_jdx_mise_action": "x2",
            "my_own": "x3",
        }

    def test_only_a_uses_key_of_the_job_or_of_a_step_gets_a_pin_block(self, tmp_path: Path) -> None:
        text = _sync(DeclaresScriptJob, tmp_path)[CI]

        assert text.endswith(
            "    build:\n"
            "        runs-on: ubuntu-24.04\n"
            "        env:\n"
            "            NOTE: |\n"
            "                uses: o/env@v1\n"
            "        steps:\n"
            "            # (editable) pin\n"
            "            - uses: actions/checkout@v4\n"
            "              with:\n"
            "                  uses: o/input@v1\n"
            "            - run: |\n"
            "                  cat > workflow.yml <<YAML\n"
            "                  uses: o/x@v1\n"
            "                  - uses: o/y@v1\n"
            "                  YAML\n"
            "            - name: last\n"
            "              # (editable) pin\n"
            "              uses: o/last@v1\n"
            f"\n{MORE_JOBS}"
        )

    def test_a_bump_of_a_quoted_pin_is_kept(self, tmp_path: Path) -> None:
        workflow = tmp_path / CI
        text = _sync(DeclaresQuotedJob, tmp_path)[CI]
        assert text.endswith(
            "            # (editable) pin\n"
            '            - uses: "actions/checkout@v4"\n'
            "            - name: mise\n"
            "              # (editable) pin\n"
            "              uses: 'jdx/mise-action@v2' # v2\n"
            f"\n{MORE_JOBS}"
        )
        bumped = text.replace('@v4"', '@v5"').replace("@v2' # v2", "@v3' # v3")
        workflow.write_text(bumped)

        _sync(DeclaresQuotedJob, tmp_path)

        assert workflow.read_text() == bumped
        assert _lock(tmp_path, CI)["editable"] == {
            "pin_build_actions_checkout": 'v5"',
            "pin_build_jdx_mise_action": "v3' # v3",
        }

    def test_a_repeat_whose_suffix_is_another_repository_s_name_gets_the_next_free_name(
        self, tmp_path: Path
    ) -> None:
        workflow = tmp_path / CI
        _sync(DeclaresRepeatsJob, tmp_path)
        bumped = workflow.read_text().replace("@v", "@x")
        workflow.write_text(bumped)

        _sync(DeclaresRepeatsJob, tmp_path)

        assert workflow.read_text() == bumped
        assert _lock(tmp_path, CI)["editable"] == {
            "pin_build_o_r_2": "x1",
            "pin_build_o_r": "x2",
            "pin_build_o_r_3": "x3",
        }

    def test_two_jobs_that_give_one_pin_block_fail_naming_both(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = _sync_error(SamePinBlockFromTwoJobs, tmp_path, capsys)

        assert "'a-b'" in err
        assert "'a_b'" in err
        assert "'pin_a_b_company_lint_yml'" in err
        assert list(tmp_path.iterdir()) == []

    def test_declared_jobs_in_two_sections_fail_before_the_lock_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / "bake.lock").write_text("not toml =\n")

        err = _sync_error(Clash, tmp_path, capsys)

        assert "'test_and_lint'" in err
        assert "'extra'" in err
        assert "bake.lock" not in err

    def test_a_job_written_in_a_block_and_declared_fails_saying_to_remove_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + "    lint:\n        uses: a.yml\n")
        capsys.readouterr()

        err = _sync_error(DeclaresLintJob, tmp_path, capsys)

        assert "'lint'" in err
        assert "block 'test_and_lint'" in err
        assert "section 'test_and_lint'" in err
        assert "remove one of the two" in err

    def test_a_hook_that_changes_between_calls_cannot_split_the_check_from_the_render(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + "    lint:\n        uses: a.yml\n")
        DeclaresLintOnFirstCall.calls.clear()
        capsys.readouterr()

        err = _sync_error(DeclaresLintOnFirstCall, tmp_path, capsys)

        assert "job 'lint' is written in the editable block 'test_and_lint'" in err

    @pytest.mark.parametrize("key", ['"lint"', "'lint'", "lint ", '"lint" '])
    def test_a_quoted_or_spaced_job_key_in_a_block_still_counts_as_that_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, key: str
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + f"    {key}:\n        uses: a.yml\n")
        capsys.readouterr()

        err = _sync_error(DeclaresLintJob, tmp_path, capsys)

        assert "job 'lint' is written in the editable block 'test_and_lint'" in err

    def test_a_job_written_in_two_blocks_fails_naming_both_blocks(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(ShowsCiDeploy, tmp_path)
        workflow = tmp_path / CI
        own = "    docs:\n        uses: a.yml\n"
        text = workflow.read_text()
        assert text.count(MORE_JOBS) == 2
        workflow.write_text(text.replace(MORE_JOBS, MORE_JOBS + own))
        capsys.readouterr()

        err = _sync_error(ShowsCiDeploy, tmp_path, capsys)

        assert "'docs'" in err
        assert "'versioning'" in err
        assert "'deploy'" in err
        assert "remove one of the two" in err

    def test_a_repo_takes_a_declared_job_over_by_dropping_it_and_writing_it_in_the_block(
        self, tmp_path: Path
    ) -> None:
        own = "    lint:\n        uses: a.yml\n"
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(
            workflow.read_text().split(TEST_AND_LINT_BANNER)[0]
            + TEST_AND_LINT_BANNER
            + MORE_JOBS
            + own
        )

        text = _sync(TakesLintOver, tmp_path)[CI]

        assert text.endswith(f"{TEST_AND_LINT_BANNER}{MORE_JOBS}{own}")
        assert _lock(tmp_path, CI)["editable"] == {"test_and_lint": own}
        assert _sync(TakesLintOver, tmp_path)[CI] == text


def _reusable(*paths: str) -> dict[str, ManagedFile]:
    return {path: ManagedFile(github_actions.__name__, path.rsplit("/", 1)[-1]) for path in paths}


def _deploy_job(target: str) -> ZervFlowJob:
    return ZervFlowJob(
        f"deploy-{target}", f"uses: company/deploy.yml@v1\nwith:\n    to: {target}\n"
    )


PYTHON_CHECKS = [ZervFlowJob("test", TEST_JOB), ZervFlowJob("pre-commit", PRE_COMMIT_JOB)]
PYTHON_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING, test_and_lint=PYTHON_CHECKS),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        test_and_lint=PYTHON_CHECKS,
        deploy=[ZervFlowJob("publish-pypi", PUBLISH_PYPI_JOB)],
    ),
    workflows=_reusable(TEST_WORKFLOW, PRE_COMMIT_WORKFLOW, PUBLISH_WORKFLOW),
)
COMPANY_SERVICE = ZervFlowJobs(
    ci=ZervFlowWorkflow(
        versioning=ZERV_CI_VERSIONING_MINIMAL,
        deploy_env=(ZERV_CHECK_DEPLOY_ENV_LABELS, _deploy_job("staging")),
    ),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        deploy_env=ZervFlowSection([_deploy_job("production")]),
    ),
)
NO_VERSIONING_SET = ZervFlowJobs(ci=ZervFlowWorkflow(extra=[AFFECTED_PROJECTS]))


class PicksPythonLib(ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True
    zerv_flow = PYTHON_LIB


class PicksBase(FlowOnly):
    zerv_flow = ZERV_FLOW_BASE


class AddsOnTopOfPythonLib(ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True
    zerv_flow = PYTHON_LIB

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.test_and_lint.jobs.append(ZervFlowJob("lint-docs", "uses: company/docs.yml@v1\n"))
        del jobs.cd.deploy.jobs[jobs.cd.deploy.index("publish-pypi")]
        del jobs.workflows[PUBLISH_WORKFLOW]
        return jobs


class CompanyServiceSpace(ZervFlowGitHubActionsSpace):
    zerv_flow = COMPANY_SERVICE


class CompanyServiceRepo(CompanyServiceSpace, PythonSpace):
    bake_manage_content: bool = True


class CompanyServiceRepoFlowLast(PythonSpace, CompanyServiceSpace):
    bake_manage_content: bool = True


class CompanyRepoWithOwnKind(CompanyServiceSpace, PythonSpace):
    bake_manage_content: bool = True
    zerv_flow = PYTHON_LIB


class PythonLibAfterPython(PythonSpace, ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True
    zerv_flow = PYTHON_LIB


class PicksNoVersioningSet(FlowOnly):
    zerv_flow = NO_VERSIONING_SET


class ClearsPickedVersioning(PicksPythonLib):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs.clear()
        return jobs


class TestKinds:
    def test_a_kind_picked_by_the_attribute_renders_its_jobs_and_workflows(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PicksPythonLib, tmp_path)

        assert files[CI].endswith(TEST_AND_LINT)
        assert files[CD].endswith(TEST_AND_LINT + DEPLOY_PUBLISH_PYPI)
        assert _versioning_jobs(files[CI]).startswith("    check-pre-release:\n")
        assert _versioning_jobs(files[CD]).startswith("    semantic-release:\n")
        assert {TEST_WORKFLOW, PRE_COMMIT_WORKFLOW, PUBLISH_WORKFLOW} <= _workflows(files)

    def test_the_base_value_is_what_a_space_that_sets_nothing_gets(self, tmp_path: Path) -> None:
        assert _sync(PicksBase, tmp_path / "base") == _sync(FlowOnly, tmp_path / "default")

    def test_the_hook_changes_a_picked_kind_on_top(self, tmp_path: Path) -> None:
        files = _sync(AddsOnTopOfPythonLib, tmp_path)

        assert files[CI].endswith(
            TEST_AND_LINT.removesuffix(MORE_JOBS)
            + f"    lint-docs:\n{PIN}        uses: company/docs.yml@v1\n\n{MORE_JOBS}"
        )
        assert files[CD].endswith(TEST_AND_LINT)
        assert PUBLISH_WORKFLOW not in files

    def test_a_change_on_top_leaves_the_shared_kind_as_it_was(self, tmp_path: Path) -> None:
        before = _sync(PicksPythonLib, tmp_path / "before")

        _sync(AddsOnTopOfPythonLib, tmp_path / "changed")

        assert _sync(PicksPythonLib, tmp_path / "after") == before
        assert [job.name for job in PYTHON_CHECKS] == ["test", "pre-commit"]

    def test_a_list_shared_by_ci_and_cd_is_changed_in_one_workflow_only(
        self, tmp_path: Path
    ) -> None:
        files = _sync(AddsOnTopOfPythonLib, tmp_path)

        assert "lint-docs" in files[CI]
        assert "lint-docs" not in files[CD]

    def test_a_company_space_sets_the_kind_of_every_repo_that_composes_it(
        self, tmp_path: Path
    ) -> None:
        files = _sync(CompanyServiceRepo, tmp_path)

        assert files[CI].endswith(
            f"{DEPLOY_ENV_BANNER}"
            "    check-deploy-env-labels:\n"
            "        name: check-deploy-env-labels\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy-* labels of the pull request\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-labels-with-prefix.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
            "        with:\n"
            '            prefix: "deploy-"\n'
            "\n"
            "    deploy-staging:\n"
            f"{PIN}"
            "        uses: company/deploy.yml@v1\n"
            "        with:\n"
            "            to: staging\n"
            f"\n{MORE_JOBS}"
        )
        assert _versioning_jobs(files[CI]).startswith("    zerv-versioning:\n")
        assert files[CD].endswith(
            f"{DEPLOY_ENV_BANNER}"
            "    deploy-production:\n"
            f"{PIN}"
            "        uses: company/deploy.yml@v1\n"
            "        with:\n"
            "            to: production\n"
            f"\n{MORE_JOBS}"
        )

    def test_a_repo_s_own_kind_wins_over_its_space_s(self, tmp_path: Path) -> None:
        files = _sync(CompanyRepoWithOwnKind, tmp_path / "own")

        assert "deploy-staging" not in files[CI]
        assert files[CI] == _sync(PicksPythonLib, tmp_path / "lib")[CI]
        assert files[CD] == _sync(PicksPythonLib, tmp_path / "lib")[CD]

    @pytest.mark.parametrize(
        ("first", "last"),
        [(CompanyServiceRepo, CompanyServiceRepoFlowLast), (PicksPythonLib, PythonLibAfterPython)],
    )
    def test_a_picked_kind_renders_the_same_in_both_base_orders(
        self, tmp_path: Path, first: type[BaseSpace], last: type[BaseSpace]
    ) -> None:
        first_files = _sync(first, tmp_path / "first")
        last_files = _sync(last, tmp_path / "last")

        assert {path: first_files[path] for path in _workflows(first_files)} == {
            path: last_files[path] for path in _workflows(last_files)
        }

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_workflow_written_without_versioning_keeps_an_empty_versioning_section(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(PicksNoVersioningSet, tmp_path)[path]

        assert f"jobs:\n{VERSIONING_BANNER}" in text
        assert "zerv-versioning" not in text
        assert f"{VERSIONING_BANNER}{MORE_JOBS}" in text
        assert text.endswith(MORE_JOBS if path == CD else f"company/affected.yml@v1\n\n{MORE_JOBS}")

    def test_a_versioning_set_given_as_a_tuple_keeps_its_section_when_cleared(
        self, tmp_path: Path
    ) -> None:
        text = _sync(ClearsPickedVersioning, tmp_path)[CI]

        assert f"jobs:\n{VERSIONING_BANNER}{MORE_JOBS}{TEST_AND_LINT}" in text


TAKE_OVER = (
    "        # repository secrets; to use an environment, take this job over in the section's "
    "block and drop the ignore\n"
    "        # jactionlint ignore=secrets-outside-env\n"
)
SHIPPED_TEST = (
    "    test:\n"
    "        uses: $/.github/workflows/test.yml\n"
    f"{TAKE_OVER}"
    "        secrets:\n"
    "            SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}\n"
    "            CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}\n"
)
SHIPPED_PRE_COMMIT = "    pre-commit:\n        uses: $/.github/workflows/pre-commit.yml\n"
SHIPPED_TEST_AND_LINT = f"\n{TEST_AND_LINT_BANNER}{SHIPPED_TEST}\n{SHIPPED_PRE_COMMIT}\n{MORE_JOBS}"
SHIPPED_PUBLISH_PYPI = (
    "    publish-pypi:\n"
    "        needs: zerv-versioning\n"
    "        uses: $/.github/workflows/publish.yml\n"
    "        with:\n"
    "            version: ${{ fromJson(needs.zerv-versioning.outputs.versions).pep440 }}\n"
    "            registry: pypi\n"
    f"{TAKE_OVER}"
    "        secrets:\n"
    "            PYPI_API_TOKEN: ${{ secrets.PYPI_API_TOKEN }}\n"
)
SHIPPED_DEPLOY = f"\n{DEPLOY_BANNER}{SHIPPED_PUBLISH_PYPI}\n{MORE_JOBS}"
FLOW_WORKFLOWS = {CI, CD, SEMANTIC_PR_WORKFLOW}
CALLED = "\non:\n    workflow_call:\n"
COMPANY_TEST = ZervFlowJob("test", "uses: company/workflows/.github/workflows/test.yml@v1\n")
COMPANY_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING_MINIMAL, test_and_lint=[ZERV_PRE_COMMIT]),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        test_and_lint=[ZERV_PRE_COMMIT, ZERV_TEST],
        deploy=[ZERV_PUBLISH_PYPI],
    ),
    workflows=ZERV_PYTHON_LIB_WORKFLOWS,
)


class PicksShippedPython(PythonSpace, ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True
    zerv_flow = ZERV_FLOW_PYTHON


class PicksShippedPythonLib(PythonLibSpace, ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True
    zerv_flow = ZERV_FLOW_PYTHON_LIB


class ChangesShippedPythonLib(PicksShippedPythonLib):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy.jobs.insert(0, ZERV_CHECK_DEPLOY_LABEL)
        for workflow in (jobs.ci, jobs.cd):
            checks = workflow.test_and_lint
            del checks.jobs[checks.index("pre-commit")]
            checks.jobs[checks.index("test")] = COMPANY_TEST
        for path in ZERV_PYTHON_WORKFLOWS:
            del jobs.workflows[path]
        return jobs


class PicksCompanyLib(ZervFlowGitHubActionsSpace):
    bake_manage_content: bool = True
    zerv_flow = COMPANY_LIB


class TestShippedPythonKinds:
    def test_the_python_kind_writes_test_and_pre_commit_in_ci_and_cd_with_their_workflows(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PicksShippedPython, tmp_path)

        assert files[CI].endswith(SHIPPED_TEST_AND_LINT)
        assert files[CD].endswith(SHIPPED_TEST_AND_LINT)
        assert _versioning_jobs(files[CI]).startswith("    check-pre-release:\n")
        assert _versioning_jobs(files[CD]).startswith("    semantic-release:\n")
        assert _workflows(files) == FLOW_WORKFLOWS | {TEST_WORKFLOW, PRE_COMMIT_WORKFLOW}
        assert f"name: test\n{CALLED}" in files[TEST_WORKFLOW]
        assert f"name: pre-commit\n{CALLED}" in files[PRE_COMMIT_WORKFLOW]

    def test_the_python_library_kind_also_publishes_to_pypi_from_cd(self, tmp_path: Path) -> None:
        files = _sync(PicksShippedPythonLib, tmp_path)

        assert files[CI].endswith(SHIPPED_TEST_AND_LINT)
        assert files[CD].endswith(SHIPPED_TEST_AND_LINT + SHIPPED_DEPLOY)
        assert _workflows(files) == FLOW_WORKFLOWS | {
            TEST_WORKFLOW,
            PRE_COMMIT_WORKFLOW,
            PUBLISH_WORKFLOW,
        }
        assert f"name: publish-python-package\n{CALLED}" in files[PUBLISH_WORKFLOW]

    @pytest.mark.parametrize("space_cls", [PicksShippedPython, PicksShippedPythonLib])
    def test_a_second_sync_of_a_picked_kind_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, space_cls: type[BaseSpace]
    ) -> None:
        files = _sync(space_cls, tmp_path)
        capsys.readouterr()

        assert _sync(space_cls, tmp_path) == files
        assert "managed content up to date" in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize("path", [CI, CD])
    def test_the_shipped_jobs_call_local_workflows_so_they_get_no_pin_block(
        self, tmp_path: Path, path: str
    ) -> None:
        files = _sync(PicksShippedPythonLib, tmp_path)

        shipped = files[path].split(TEST_AND_LINT_BANNER)[1]

        assert "(editable) pin" not in shipped

    def test_the_hook_adds_a_gate_drops_pre_commit_and_replaces_test_on_a_shipped_kind(
        self, tmp_path: Path
    ) -> None:
        files = _sync(ChangesShippedPythonLib, tmp_path)

        company_test = (
            f"\n{TEST_AND_LINT_BANNER}"
            "    test:\n"
            f"{PIN}"
            "        uses: company/workflows/.github/workflows/test.yml@v1\n"
            f"\n{MORE_JOBS}"
        )
        assert company_test in files[CI]
        assert files[CI].endswith(
            f"{DEPLOY_BANNER}"
            "    check-deploy-label:\n"
            "        name: check-deploy-label\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy label of the pull request\n"
            f"{PIN}"
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
            "        with:\n"
            '            target_label: "deploy"\n'
            f"\n{MORE_JOBS}"
        )
        assert files[CD].endswith(company_test + SHIPPED_DEPLOY)
        assert _workflows(files) == FLOW_WORKFLOWS | {PUBLISH_WORKFLOW}

    def test_a_change_on_top_leaves_the_shipped_kinds_as_they_were(self, tmp_path: Path) -> None:
        before = _sync(PicksShippedPythonLib, tmp_path / "before")

        _sync(ChangesShippedPythonLib, tmp_path / "changed")

        assert _sync(PicksShippedPythonLib, tmp_path / "after") == before
        assert _sync(PicksShippedPython, tmp_path / "python")[CI] == before[CI]
        assert set(ZERV_PYTHON_WORKFLOWS) == {TEST_WORKFLOW, PRE_COMMIT_WORKFLOW}

    def test_a_kind_built_from_the_shipped_workflows_changes_its_own_copy(self) -> None:
        kind = ZervFlowJobs(workflows=ZERV_PYTHON_WORKFLOWS)

        kind.workflows[PUBLISH_WORKFLOW] = ZERV_PYTHON_LIB_WORKFLOWS[PUBLISH_WORKFLOW]

        assert set(ZERV_PYTHON_WORKFLOWS) == {TEST_WORKFLOW, PRE_COMMIT_WORKFLOW}

    def test_a_company_kind_built_from_the_shipped_jobs_takes_their_workflows_as_one_value(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PicksCompanyLib, tmp_path)

        assert files[CI].endswith(f"\n{TEST_AND_LINT_BANNER}{SHIPPED_PRE_COMMIT}\n{MORE_JOBS}")
        assert files[CD].endswith(
            f"\n{TEST_AND_LINT_BANNER}{SHIPPED_PRE_COMMIT}\n{SHIPPED_TEST}\n{MORE_JOBS}"
            + SHIPPED_DEPLOY
        )
        assert _workflows(files) == FLOW_WORKFLOWS | {
            TEST_WORKFLOW,
            PRE_COMMIT_WORKFLOW,
            PUBLISH_WORKFLOW,
        }

    def test_a_space_that_picks_nothing_gets_no_python_job_and_no_reusable_workflow(
        self, tmp_path: Path
    ) -> None:
        files = _sync(FlowWithPythonLib, tmp_path)

        assert _workflows(files) == FLOW_WORKFLOWS
        assert "Test and Lint" not in files[CI] + files[CD]


EVENTS_MARKER = "on:\n    # (editable)\n"
CI_EVENTS = "    pull_request:\n        types: [opened, synchronize, reopened]\n"
CD_EVENTS = "    push:\n        branches:\n            - main\n    workflow_dispatch:\n"
CD_EVENTS_WITH_INPUTS = """\
    push:
        branches:
            - main
    workflow_dispatch:
        inputs:
            target:
                description: where to deploy
                type: choice
                options: [staging, production]
"""
REPO_EVENTS = "    pull_request:\n    merge_group:\n"
CI_SETTINGS = """\
permissions:
    contents: read

concurrency:
    group: ci-caller-${{ github.event.pull_request.number || github.ref }}
    cancel-in-progress: true

jobs:
"""
CD_SETTINGS = """\
permissions:
    contents: read

concurrency:
    group: cd-caller-${{ github.ref }}
    cancel-in-progress: false

jobs:
"""


class CompanyTriggers(PythonJobs):
    bake_manage_content: bool = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[CD] = files[CD].set_default("events", CD_EVENTS_WITH_INPUTS)
        return files


class TestTriggers:
    @pytest.mark.parametrize(
        ("path", "events", "settings"),
        [(CI, CI_EVENTS, CI_SETTINGS), (CD, CD_EVENTS, CD_SETTINGS)],
        ids=["ci", "cd"],
    )
    def test_the_default_triggers_sit_in_one_editable_block_above_fixed_settings(
        self, tmp_path: Path, path: str, events: str, settings: str
    ) -> None:
        text = _sync(FlowOnly, tmp_path)[path]

        assert f"{EVENTS_MARKER}{events}\n{settings}{VERSIONING_BANNER}" in text
        assert "editable" not in _lock(tmp_path, path)

    def test_a_space_changes_the_default_triggers_of_cd(self, tmp_path: Path) -> None:
        files = _sync(CompanyTriggers, tmp_path)

        assert f"{EVENTS_MARKER}{CD_EVENTS_WITH_INPUTS}\n{CD_SETTINGS}" in files[CD]
        assert files[CD].endswith(TEST_AND_LINT)
        assert f"{EVENTS_MARKER}{CI_EVENTS}\n{CI_SETTINGS}" in files[CI]
        assert "editable" not in _lock(tmp_path, CD)

    def test_a_repo_s_edit_to_the_triggers_is_kept_across_syncs(self, tmp_path: Path) -> None:
        _sync(FlowOnly, tmp_path)
        _edit(tmp_path, FlowOnly, CI_EVENTS, REPO_EVENTS)

        text = _sync(FlowOnly, tmp_path)[CI]

        assert f"{EVENTS_MARKER}{REPO_EVENTS}\n{CI_SETTINGS}{VERSIONING_BANNER}" in text
        assert _lock(tmp_path, CI)["editable"] == {"events": REPO_EVENTS}

    def test_a_repo_s_triggers_win_over_a_space_s_default(self, tmp_path: Path) -> None:
        _sync(CompanyTriggers, tmp_path)
        workflow = tmp_path / CD
        workflow.write_text(workflow.read_text().replace(CD_EVENTS_WITH_INPUTS, REPO_EVENTS))
        _sync(CompanyTriggers, tmp_path)

        text = _sync(CompanyTriggers, tmp_path)[CD]

        assert f"{EVENTS_MARKER}{REPO_EVENTS}\n{CD_SETTINGS}" in text
        assert text.endswith(TEST_AND_LINT)
        assert _lock(tmp_path, CD)["editable"] == {"events": REPO_EVENTS}

    @pytest.mark.parametrize("block", ["permissions", "concurrency"])
    def test_permissions_and_concurrency_are_no_block_a_space_can_change(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, block: str
    ) -> None:
        class SetsDefault(FlowOnly):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                files[CI] = files[CI].set_default(block, f"{block}: {{}}\n")
                return files

        err = _sync_error(SetsDefault, tmp_path, capsys)

        assert f"there is no editable block {block!r}" in err

    @pytest.mark.parametrize("path", [CI, CD], ids=["ci", "cd"])
    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("permissions:\n    contents: read\n", "permissions:\n    contents: write\n"),
            ("permissions:\n    contents: read\n", "permissions: write-all\n"),
            ("    cancel-in-progress: ", "    queue: max\n    cancel-in-progress: "),
            ("concurrency:\n    group: ", "concurrency:\n    group: mine-"),
        ],
        ids=["permission-scope", "permissions-key", "concurrency-key", "concurrency-group"],
    )
    def test_a_repo_s_edit_to_permissions_or_concurrency_is_refused_and_stores_no_block(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, path: str, old: str, new: str
    ) -> None:
        workflow = tmp_path / path
        text = _sync(FlowOnly, tmp_path)[path]
        assert text.count(old) == 1
        workflow.write_text(text.replace(old, new))
        capsys.readouterr()

        err = _sync_error(FlowOnly, tmp_path, capsys)

        assert f"{path}: expected " in err
        assert "editable" not in _lock(tmp_path, path)


class TestReadingJobFiles:
    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("", "no job found"),
            ("# only a comment\n", "line 1"),
            ("    uses: a.yml\n", "line 1"),
            ("test:\n    uses: a.yml\n  name: test\n", "line 3"),
            ("test: {uses: a.yml}\n", "line 1"),
            ("test:\n\nlint:\n    uses: a.yml\n", "job 'test' has no body"),
            ("test:\n    uses: a.yml\n\ntest:\n    uses: b.yml\n", "job 'test' a second time"),
        ],
        ids=["empty", "comment", "body-first", "odd-indent", "inline-body", "no-body", "twice"],
    )
    def test_a_file_that_does_not_split_into_jobs_fails_naming_the_file(
        self, tmp_path: Path, text: str, message: str
    ) -> None:
        path = tmp_path / "jobs.yml"
        path.write_text(text)

        with pytest.raises(ManagedContentError) as error:
            read_zerv_flow_jobs(path)

        assert str(path) in str(error.value)
        assert message in str(error.value)


OLD_CHECKOUT = f"actions/checkout@{'a' * 40} # v1.0.0"
NEW_CHECKOUT = f"actions/checkout@{'b' * 40} # v1.1.0"
REPO_JOBS = """\
build:
    runs-on: ubuntu-24.04
    steps:
        - uses: {checkout}
        - uses: ./local/action
        - uses: docker/login-action@v3
"""


class ListsJobSources(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.jobs.extend(read_zerv_flow_jobs(Path("jobs/extra.yml")))
        return jobs

    def _get_action_pin_sources(self) -> list[Path]:
        return [*super()._get_action_pin_sources(), Path("jobs")]


class TestPinSources:
    def test_update_and_a_sync_leave_source_workflow_and_default_on_one_pin(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def bump(path: Path) -> None:
            path.write_text(path.read_text().replace(OLD_CHECKOUT, NEW_CHECKOUT))

        def actions_up_on_sources(args: list[str], **_kwargs: object) -> None:
            for workflow in Path(args[args.index("--dir") + 1]).rglob("*.yml"):
                bump(workflow)

        def actions_up_on_workflows(cmd: str, **_kwargs: object) -> None:
            if cmd.startswith("actions-up "):
                bump(tmp_path / CI)

        monkeypatch.setattr(
            "bakelib.spaces.github_actions.action_pins.subprocess.run", actions_up_on_sources
        )
        source = tmp_path / "jobs" / "extra.yml"
        source.parent.mkdir()
        source.write_text(REPO_JOBS.format(checkout=OLD_CHECKOUT))
        old_ci = _sync(ListsJobSources, tmp_path)[CI]
        assert f"uses: {OLD_CHECKOUT}\n" in old_ci

        with (
            _in_project(tmp_path),
            context(chdir=tmp_path, dry_run=False) as ctx,
            patch.object(ctx, "run", side_effect=actions_up_on_workflows),
        ):
            ListsJobSources()._update_project()
        files = _sync(ListsJobSources, tmp_path)

        assert files["jobs/extra.yml"] == REPO_JOBS.format(checkout=NEW_CHECKOUT)
        assert files[CI] == old_ci.replace(OLD_CHECKOUT, NEW_CHECKOUT)
        assert "editable" not in _lock(tmp_path, CI)
