from pathlib import Path

import pytest

from bakelib.managed_content import ManagedFile
from bakelib.managed_content.testing import TemplateCase, TemplateSuite
from bakelib.spaces import github_actions
from bakelib.spaces.dvc import DvcSpace
from bakelib.spaces.github_actions import (
    ZERV_CD_VERSIONING,
    ZERV_CHECK_DEPLOY_ENV_LABELS,
    ZERV_CHECK_DEPLOY_LABEL,
    ZERV_CI_VERSIONING,
    ZERV_CI_VERSIONING_MINIMAL,
    ZervFlowGitHubActionsSpace,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowSection,
    ZervFlowWorkflow,
)
from bakelib.utils.gitignore import Upstream

SNAPSHOT_DIR = Path(__file__).parent / "github_gitignore"
# templates downloaded once from github/gitignore at this commit, so the expected .gitignore is real
SNAPSHOT_SHA = "5e329a286aeb62cf9f7ffa6cf8721c4c3caae5b4"
GITHUB_GITIGNORE_SNAPSHOT = Upstream(
    latest_sha=lambda: SNAPSHOT_SHA,
    template=lambda _sha, path: (SNAPSHOT_DIR / f"{path}.gitignore").read_bytes().decode(),
)


class ReusableWorkflowsSpace(ZervFlowGitHubActionsSpace):
    # no bakelib Space declares jobs that call these; a repo adds them itself, as bakefile.py does
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for name in ("test.yml", "pre-commit.yml", "publish.yml"):
            jobs.workflows[f".github/workflows/{name}"] = ManagedFile(github_actions.__name__, name)
        return jobs


class ZervFlowMinimalSpace(ZervFlowGitHubActionsSpace):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING_MINIMAL),
        cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
    )


class ZervFlowGatesSpace(ZervFlowGitHubActionsSpace):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(
            versioning=ZERV_CI_VERSIONING,
            deploy_env=[ZERV_CHECK_DEPLOY_ENV_LABELS],
            deploy=[ZERV_CHECK_DEPLOY_LABEL],
        ),
        cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
    )


STEPS_JOB = """\
name: build
runs-on: ubuntu-24.04
timeout-minutes: 10
steps:
    - name: checkout
      uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

    - name: setup-mise
      uses: jdx/mise-action@924e7c586e33d7d4bae9c14e26c5d22e2beb6e78 # v5.3.0

    - name: build
      shell: bash
      run: bake build
"""


class ZervFlowStepsSpace(ZervFlowGitHubActionsSpace):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(
            versioning=ZERV_CI_VERSIONING,
            test_and_lint=[ZervFlowJob("build", STEPS_JOB)],
            extra=ZervFlowSection(shown=True),
        ),
        cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
    )


SUITE = TemplateSuite(
    packages=["bake", "bakelib"],
    expected_dir=Path(__file__).parent / "expected",
    gitignore_upstream=GITHUB_GITIGNORE_SNAPSHOT,
    space_attrs={DvcSpace: {"dvc_remote_name": "origin", "dvc_remote_url": "s3://bucket"}},
    spaces=[ReusableWorkflowsSpace, ZervFlowMinimalSpace, ZervFlowGatesSpace, ZervFlowStepsSpace],
)
CASES = SUITE.cases()
WORKFLOW_CASES = [case for case in CASES if case.path.startswith(".github/workflows/")]


def test_templates_are_found() -> None:
    assert "bakelib/spaces/base/managed/oxfmt-config.ts" in {case.template for case in CASES}


def test_every_template_in_a_managed_folder_is_written_by_a_space() -> None:
    SUITE.assert_all_templates_declared()


def test_every_expected_file_belongs_to_a_template() -> None:
    SUITE.assert_no_stale_expected()


@pytest.mark.parametrize("case", CASES, ids=str)
def test_template_renders_to_its_expected_file(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_renders(case, tmp_path)


@pytest.mark.parametrize("case", CASES, ids=str)
def test_template_block_names_match_their_snapshot(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_block_names(case, tmp_path)


@pytest.mark.parametrize("case", CASES, ids=str)
def test_template_renders_clean_and_stable(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_clean_and_stable(case, tmp_path)


def test_every_workflow_template_has_a_pedantic_case() -> None:
    templates = {case.template.rsplit("/", 1)[-1] for case in WORKFLOW_CASES}

    assert templates == {
        "cd.yml",
        "ci.yml",
        "pre-commit.yml",
        "publish.yml",
        "security.yml",
        "semantic-pull-request.yml",
        "test.yml",
    }


@pytest.mark.parametrize("case", WORKFLOW_CASES, ids=str)
def test_workflow_template_passes_jactionlint_pedantic(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_passes_jactionlint(case, tmp_path)
