import contextlib
import tomllib
from collections.abc import Generator
from pathlib import Path
from typing import ClassVar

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
VERSIONING_BANNER = (
    f"{RULE}    # Versioning and Release\n{RULE}    # (editable) versioning and release\n"
)
TEST_AND_LINT = (
    f"\n{RULE}"
    "    # Test and Lint\n"
    f"{RULE}"
    "    # (editable) test and lint\n"
    "    test:\n"
    "        uses: ./.github/workflows/test.yml\n"
    "\n"
    "    pre-commit:\n"
    "        uses: ./.github/workflows/pre-commit.yml\n"
)
DEPLOY_PUBLISH_PYPI = (
    f"\n{RULE}"
    "    # Deployment without environment\n"
    f"{RULE}"
    "    # (editable) deployment without environment\n"
    "    publish-pypi:\n"
    "        needs: zerv-versioning\n"
    "        uses: ./.github/workflows/publish.yml\n"
)
EMPTY_EXTRA = f"\n{RULE}    # Extra\n{RULE}    # (editable) extra\n"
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
        assert text.endswith('v_major_minor }}"\n                ]\n' if path == CD else "}}\"]'\n")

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
            "        uses: company/workflows/.github/workflows/pre-commit.yml@v1\n"
            "\n"
            "    lint-docs:\n"
            "        uses: company/docs.yml@v1\n"
        ) in files[path]
        assert files[path].index("    test:\n") < files[path].index("    pre-commit:\n")
        assert PRE_COMMIT_WORKFLOW not in files

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_job_goes_first_last_or_between_two_jobs_of_a_parent(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(PlacesJobs, tmp_path)[path]

        assert text.endswith(
            "    # (editable) test and lint\n"
            "    first:\n"
            "        uses: company/first.yml@v1\n"
            "\n"
            "    test:\n"
            "        uses: ./.github/workflows/test.yml\n"
            "\n"
            "    between:\n"
            "        uses: company/between.yml@v1\n"
            "\n"
            "    pre-commit:\n"
            "        uses: ./.github/workflows/pre-commit.yml\n"
            "\n"
            "    last:\n"
            "        uses: company/last.yml@v1\n"
        )

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_replaced_job_keeps_its_position(self, tmp_path: Path, path: str) -> None:
        text = _sync(ReplacesTest, tmp_path)[path]

        assert text.endswith(
            "    # (editable) test and lint\n"
            "    test:\n"
            "        uses: company/test.yml@v1\n"
            "\n"
            "    pre-commit:\n"
            "        uses: ./.github/workflows/pre-commit.yml\n"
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


def _versioning_block(text: str) -> str:
    return text.split(VERSIONING_BANNER, 1)[1]


class TestVersioning:
    def test_ci_defaults_to_the_pre_release_set(self, tmp_path: Path) -> None:
        block = _versioning_block(_sync(FlowOnly, tmp_path)[CI])

        assert block.startswith("    check-pre-release:\n")
        assert "\n    zerv-versioning:\n" in block
        assert "\n    tag-pre-release:\n" in block
        assert "'standard-base-prerelease-post-dev'" in block

    def test_the_minimal_set_renders_zerv_versioning_only(self, tmp_path: Path) -> None:
        block = _versioning_block(_sync(MinimalVersioning, tmp_path)[CI])

        assert block == (
            "    zerv-versioning:\n"
            "        name: zerv-versioning\n"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
        )

    def test_a_company_set_read_from_a_yaml_file_replaces_the_default_set(
        self, tmp_path: Path
    ) -> None:
        text = _sync(CompanyVersioning, tmp_path)[CI]

        assert _versioning_block(text) == (
            "    affected-projects:\n"
            "        uses: company/workflows/.github/workflows/affected.yml@v1\n"
            "\n"
            "    zerv-versioning:\n"
            "        needs: affected-projects\n"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@v1\n"
            "        with:\n"
            "            schema: standard-base-prerelease-post-dev-context\n"
        )
        assert set(_lock(tmp_path, CI).get("editable", {})) == set()

    def test_cd_defaults_to_its_own_set_whatever_ci_declares(self, tmp_path: Path) -> None:
        cd = _sync(FlowOnly, tmp_path / "default")[CD]
        block = _versioning_block(cd)

        assert _sync(CompanyVersioning, tmp_path / "company")[CD] == cd
        assert block.startswith("    semantic-release:\n")
        assert block.index("\n    zerv-versioning:\n") < block.index(
            "\n    create-version-prefix-tags:\n"
        )

    def test_a_space_replaces_one_cd_versioning_job_in_place(self, tmp_path: Path) -> None:
        block = _versioning_block(_sync(CompanyCdZervVersioning, tmp_path)[CD])

        assert (
            "            fail_on_invalid_workflow_dispatch_ref: true\n"
            "\n"
            "    zerv-versioning:\n"
            "        needs: semantic-release\n"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@v1\n"
            "        with:\n"
            "            schema: standard-base-prerelease-post-dev-context\n"
            "\n"
            "    create-version-prefix-tags:\n"
        ) in block

    @pytest.mark.parametrize("path", [CI, CD])
    def test_an_extra_versioning_job_renders_after_the_set(self, tmp_path: Path, path: str) -> None:
        text = _sync(ExtraVersioningJob, tmp_path)[path]

        assert text.endswith("\n\n    affected-projects:\n        uses: company/affected.yml@v1\n")
        assert text.count("# ====") == 2

    @pytest.mark.parametrize("path", [CI, CD])
    def test_cleared_versioning_keeps_the_section_with_an_empty_block(
        self, tmp_path: Path, path: str
    ) -> None:
        assert _sync(ClearedVersioning, tmp_path)[path].endswith(f"jobs:\n{VERSIONING_BANNER}")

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
            "    # (editable) deployment with environment\n"
            "    check-deploy-env-labels:\n"
            "        name: check-deploy-env-labels\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy-* labels of the pull request\n"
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
            "    # (editable) deployment without environment\n"
            "    check-deploy-label:\n"
            "        name: check-deploy-label\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy label of the pull request\n"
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
        assert shown.endswith("    # (editable) deployment without environment\n")

    def test_a_declared_gate_renders_its_section(self, tmp_path: Path) -> None:
        files = _sync(DeclaresCiDeployGate, tmp_path)

        assert files[CI].endswith('            target_label: "deploy"\n')
        assert "check-deploy-env-labels" not in files[CI]
        assert "Deployment" not in files[CD]

    def test_a_space_replaces_a_gate_with_its_own(self, tmp_path: Path) -> None:
        text = _sync(ReplacesGate, tmp_path)[CI]

        assert text.endswith("    check-deploy-label:\n        uses: company/gate.yml@v1\n")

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
    workflow.write_text(workflow.read_text() + f"\n    {job}:\n        uses: a.yml\n")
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
        assert _versioning_block(files[CI]).startswith("    check-pre-release:\n")
        assert _versioning_block(files[CD]).startswith("    semantic-release:\n")
        assert {TEST_WORKFLOW, PRE_COMMIT_WORKFLOW, PUBLISH_WORKFLOW} <= _workflows(files)

    def test_the_base_value_is_what_a_space_that_sets_nothing_gets(self, tmp_path: Path) -> None:
        assert _sync(PicksBase, tmp_path / "base") == _sync(FlowOnly, tmp_path / "default")

    def test_the_hook_changes_a_picked_kind_on_top(self, tmp_path: Path) -> None:
        files = _sync(AddsOnTopOfPythonLib, tmp_path)

        assert files[CI].endswith(
            TEST_AND_LINT + "\n    lint-docs:\n        uses: company/docs.yml@v1\n"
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
            "    # (editable) deployment with environment\n"
            "    check-deploy-env-labels:\n"
            "        name: check-deploy-env-labels\n"
            "        permissions:\n"
            "            pull-requests: read # read the deploy-* labels of the pull request\n"
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-labels-with-prefix.yml"
            "@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42\n"
            "        with:\n"
            '            prefix: "deploy-"\n'
            "\n"
            "    deploy-staging:\n"
            "        uses: company/deploy.yml@v1\n"
            "        with:\n"
            "            to: staging\n"
        )
        assert _versioning_block(files[CI]).startswith("    zerv-versioning:\n")
        assert files[CD].endswith(
            "    # (editable) deployment with environment\n"
            "    deploy-production:\n"
            "        uses: company/deploy.yml@v1\n"
            "        with:\n"
            "            to: production\n"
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
        assert text.endswith(VERSIONING_BANNER if path == CD else "uses: company/affected.yml@v1\n")

    def test_a_versioning_set_given_as_a_tuple_keeps_its_section_when_cleared(
        self, tmp_path: Path
    ) -> None:
        text = _sync(ClearsPickedVersioning, tmp_path)[CI]

        assert f"jobs:\n{VERSIONING_BANNER}{TEST_AND_LINT}" in text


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
