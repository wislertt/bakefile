import contextlib
import subprocess
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bakelib.factories import (
    BAKEFILE_TOPIC,
    BaseFactory,
    DesignPrinciplesFactory,
    GlossaryTopic,
    LocalMarkdownTrackerFactory,
    ZervFlowFactory,
)
from bakelib.managed_content import ManagedFile
from bakelib.managed_content.testing import (
    STAND_IN_GITIGNORE,
    TemplateCase,
    TemplateSuite,
    _mise_executable,
)
from bakelib.spaces.base import (
    BaseSpace,
    BuildTarget,
    CiStep,
    DeployJob,
    TokenPermission,
)
from bakelib.spaces.deploy_events import RootDeployEventsSpace, UnitDeployEventsSpace
from bakelib.spaces.dvc import DvcSpace
from bakelib.spaces.git_hooks import PreCommitSpace
from bakelib.spaces.github_actions import (
    ZERV_CD_VERSIONING,
    ZERV_CHECK_DEPLOY_ENV_LABELS,
    ZERV_CHECK_DEPLOY_LABEL,
    ZERV_CI_VERSIONING,
    ZERV_CI_VERSIONING_MINIMAL,
    ZERV_FLOW,
    ZERV_FLOW_PYTHON_LIB,
    SecurityGitHubActionsSpace,
    ZervFlowGitHubActionsSpace,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowSection,
    ZervFlowWorkflow,
)
from bakelib.spaces.github_actions.zerv_flow import DEPLOY_REPORT
from bakelib.spaces.github_settings import (
    GitHubRepositorySetting,
    GitHubSettingsSpace,
    ZervFlowGitHubSettingsSpace,
)
from bakelib.spaces.misc import CodecovSpace, RenovateSpace, SonarQubeSpace
from bakelib.spaces.node import BunSpace, NodeLibSpace, NpmSpace
from bakelib.spaces.python import PythonLibSpace, PythonSpace
from bakelib.spaces.rust import RustLibSpace, RustSpace
from bakelib.utils.gitignore import Upstream
from tests.utils.quick_cases import mark_slow_except

SECURITY_PATH = ".github/workflows/security.yml"
OXFMT_CONFIG = "oxfmt.config.ts"
SNAPSHOT_DIR = Path(__file__).parent / "github_gitignore"
# templates downloaded once from github/gitignore at this commit, so the expected .gitignore is real
SNAPSHOT_SHA = "5e329a286aeb62cf9f7ffa6cf8721c4c3caae5b4"


def _snapshot_template(sha: str, path: str) -> str:
    snapshot = SNAPSHOT_DIR / f"{path}.gitignore"
    if snapshot.is_file():
        return snapshot.read_bytes().decode()
    # a stack's template only the CI cases render, whose expected .gitignore is not checked
    return STAND_IN_GITIGNORE.template(sha, path)


GITHUB_GITIGNORE_SNAPSHOT = Upstream(latest_sha=lambda: SNAPSHOT_SHA, template=_snapshot_template)


class ManagedFlow(ZervFlowGitHubActionsSpace):
    bake_manage_content = True


class ZervFlowPythonSpace(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonSpace):
    zerv_flow = ZERV_FLOW


class ZervFlowPythonLibSpace(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonLibSpace):
    zerv_flow = ZERV_FLOW_PYTHON_LIB


class ZervFlowPythonLibDeploysSpace(ZervFlowPythonLibSpace):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [
            DeployJob("cd", "pypi"),
            DeployJob("cd", "test-pypi", allow_fail=True),
            DeployJob("ci", "test-pypi", allow_fail=True, when="pre-release-label"),
            DeployJob("ci", "pypi", when="release-candidate"),
        ]


class ZervFlowPythonLibBothDeployEventsSpaces(
    RootDeployEventsSpace, UnitDeployEventsSpace, ZervFlowPythonLibDeploysSpace
): ...


class ZervFlowDeployReportSpace(RootDeployEventsSpace, ZervFlowPythonLibSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        # oxfmt checks the workflow with the project's own config
        return {path: files[path] for path in (DEPLOY_REPORT, OXFMT_CONFIG)}


class ZervFlowRootDeployEventsSpace(RootDeployEventsSpace, ZervFlowGitHubSettingsSpace):
    bake_manage_content = True


class ZervFlowBunSpace(ManagedFlow, BunSpace):
    zerv_flow = ZERV_FLOW


class ZervFlowNpmSpace(ManagedFlow, NpmSpace):
    zerv_flow = ZERV_FLOW


class ZervFlowRustSpace(ManagedFlow, RustSpace):
    zerv_flow = ZERV_FLOW


class ZervFlowRustLibDeploysSpace(ManagedFlow, RustLibSpace):
    zerv_flow = ZERV_FLOW

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "crates")]


ZERV_BUILD_TARGETS = [
    BuildTarget("ubuntu-24.04", "x86_64-unknown-linux-gnu"),
    BuildTarget("ubuntu-24.04", "aarch64-unknown-linux-gnu"),
    BuildTarget("ubuntu-24.04", "x86_64-unknown-linux-musl"),
    BuildTarget("ubuntu-24.04", "aarch64-unknown-linux-musl"),
    BuildTarget("macos-latest", "aarch64-apple-darwin"),
    BuildTarget("macos-latest", "x86_64-apple-darwin"),
    BuildTarget("windows-latest", "x86_64-pc-windows-msvc"),
    BuildTarget("windows-latest", "aarch64-pc-windows-msvc"),
]


class ZervFlowRustPythonLibSpace(
    ManagedFlow, SonarQubeSpace, CodecovSpace, PythonLibSpace, RustSpace
):
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    def _get_build_targets(self) -> list[BuildTarget]:
        return ZERV_BUILD_TARGETS


class ZervFlowNodeLibDeploysSpace(ManagedFlow, NodeLibSpace):
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm")]


class ZervFlowRustPythonNodeLibDeploysSpace(
    ManagedFlow, SonarQubeSpace, CodecovSpace, PythonLibSpace, RustLibSpace, NodeLibSpace
):
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "crates"), DeployJob("cd", "npm")]


class ZervFlowPythonBunSpace(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonSpace, BunSpace):
    zerv_flow = ZERV_FLOW


class ZervFlowPythonPreCommitSpace(ZervFlowPythonSpace, PreCommitSpace): ...


class ZervFlowPythonNoSonarSpace(ManagedFlow, CodecovSpace, PythonSpace):
    zerv_flow = ZERV_FLOW


OIDC_STEP = """\
- name: request-oidc-token
  run: echo "$ACTIONS_ID_TOKEN_REQUEST_URL"
"""


class ZervFlowOidcStepSpace(ManagedFlow):
    zerv_flow = ZERV_FLOW

    def _get_ci_steps(self) -> dict[str, CiStep]:
        step = CiStep(
            "after_test",
            OIDC_STEP,
            workflows=frozenset({"report"}),
            permissions={"id-token": TokenPermission("write", "request an OIDC token")},
        )
        return {**super()._get_ci_steps(), "request-oidc-token": step}


class ZervFlowOidcStepDroppedSpace(ZervFlowOidcStepSpace):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        steps = super()._get_ci_steps()
        del steps["request-oidc-token"]
        return steps


class ZervFlowMinimalSpace(ManagedFlow):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING_MINIMAL),
        cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
    )


class ZervFlowGatesSpace(ManagedFlow):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(
            versioning=ZERV_CI_VERSIONING,
            deploy_with_env=[ZERV_CHECK_DEPLOY_ENV_LABELS],
            deploy_without_env=[ZERV_CHECK_DEPLOY_LABEL],
        ),
        cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
    )


class ZervFlowGatesGitHubSettingsSpace(GitHubSettingsSpace, ZervFlowGatesSpace):
    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [
            *super()._get_github_repository_settings(),
            GitHubRepositorySetting("allow_squash_merge", True),
        ]


class NoReleaseAgeRenovateSpace(RenovateSpace):
    bake_manage_content = True
    release_age_days = None


class DvcPreCommitSpace(DvcSpace, PreCommitSpace):
    bake_manage_content = True


STEPS_JOB = """\
name: build
runs-on: ubuntu-24.04
timeout-minutes: 10
steps:
    - name: checkout
      uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      with:
          persist-credentials: false

    - name: setup-mise
      uses: jdx/mise-action@924e7c586e33d7d4bae9c14e26c5d22e2beb6e78 # v5.3.0

    - name: build
      shell: bash
      run: bake build
"""


class ZervFlowStepsSpace(ManagedFlow):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(
            versioning=ZERV_CI_VERSIONING,
            checks=[ZervFlowJob("build", STEPS_JOB)],
            extra=ZervFlowSection(shown=True),
        ),
        cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
    )


class LocalMarkdownFactory(LocalMarkdownTrackerFactory, BaseFactory):
    pass


class ZervFlowLocalMarkdownFactory(ZervFlowFactory, LocalMarkdownFactory):
    pass


class SharedGlossaryFactory(LocalMarkdownFactory):
    def _get_glossary_topics(self) -> list[GlossaryTopic]:
        return [BAKEFILE_TOPIC]


class DesignPrinciplesLocalMarkdownFactory(DesignPrinciplesFactory, LocalMarkdownFactory):
    pass


PIN_LAST_JOB = """\
name: call
permissions:
    contents: read
uses: company/workflows/.github/workflows/call.yml@0123456789abcdef0123456789abcdef01234567 # v1.0.0
"""


class ZervFlowPinLastJobSpace(ManagedFlow):
    zerv_flow = ZervFlowJobs(
        # a section whose last job ends on its pin, followed by a shown section with no job
        ci=ZervFlowWorkflow(
            versioning=ZERV_CI_VERSIONING,
            checks=[ZervFlowJob("call", PIN_LAST_JOB)],
            extra=ZervFlowSection(shown=True),
        ),
        # the file ends on the pin of the last section's last job
        cd=ZervFlowWorkflow(
            versioning=ZERV_CD_VERSIONING,
            extra=[ZervFlowJob("call", PIN_LAST_JOB)],
        ),
    )


AUDIT_JOB = """\
audit:
    name: audit
    runs-on: {% editable audit_runs_on %}ubuntu-26.04{% endeditable %}
    timeout-minutes: 5
    steps:
        - name: checkout
          uses: actions/checkout@PIN
          with:
              persist-credentials: false

""".replace(
    "PIN",
    "{% editable pin_audit_actions_checkout %}"
    "3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1{% endeditable %}",
)


class CompanySecuritySpace(SecurityGitHubActionsSpace):
    bake_manage_content = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[SECURITY_PATH] = files[SECURITY_PATH].insert("jobs", AUDIT_JOB)
        return files


SUITE = TemplateSuite(
    packages=["bake", "bakelib"],
    expected_dir=Path(__file__).parent / "expected",
    gitignore_upstream=GITHUB_GITIGNORE_SNAPSHOT,
    space_attrs={
        DvcSpace: {"dvc_remote_name": "origin", "dvc_remote_url": "s3://bucket"},
        CodecovSpace: {
            "_get_ci_report_files": lambda _self: {"coverage.xml"},
            "_get_ci_uploads_waited": lambda _self, _content: 10,
        },
    },
    spaces=[
        ZervFlowPythonSpace,
        ZervFlowPythonLibSpace,
        ZervFlowPythonLibDeploysSpace,
        ZervFlowPythonLibBothDeployEventsSpaces,
        ZervFlowDeployReportSpace,
        ZervFlowRootDeployEventsSpace,
        ZervFlowBunSpace,
        ZervFlowNpmSpace,
        ZervFlowRustSpace,
        ZervFlowRustLibDeploysSpace,
        ZervFlowNodeLibDeploysSpace,
        ZervFlowRustPythonNodeLibDeploysSpace,
        ZervFlowRustPythonLibSpace,
        ZervFlowPythonBunSpace,
        ZervFlowPythonPreCommitSpace,
        ZervFlowPythonNoSonarSpace,
        ZervFlowOidcStepSpace,
        ZervFlowOidcStepDroppedSpace,
        ZervFlowMinimalSpace,
        ZervFlowGatesSpace,
        ZervFlowGatesGitHubSettingsSpace,
        ZervFlowStepsSpace,
        ZervFlowPinLastJobSpace,
        CompanySecuritySpace,
        DvcPreCommitSpace,
        NoReleaseAgeRenovateSpace,
        LocalMarkdownFactory,
        ZervFlowLocalMarkdownFactory,
        SharedGlossaryFactory,
        DesignPrinciplesLocalMarkdownFactory,
    ],
)
CASES = SUITE.cases()
# with QUICK_BLOCK_NAMES, one case of every template in the quick run
QUICK_RENDERS = {
    "agents.md@LocalMarkdownFactory->AGENTS.md",
    "contributing.md@ZervFlowLocalMarkdownFactory->CONTRIBUTING.md",
    "gitkeep->docs/adr/.gitkeep",
    "glossary-map.md@SharedGlossaryFactory->GLOSSARY-MAP.md",
    "shared-glossary.md@SharedGlossaryFactory->docs/reference/SHARED-GLOSSARY.md",
    "steering.md@LocalMarkdownFactory->docs/agents/steering.md",
    "gitignore->.gitignore",
    "pre-commit-config.yaml@PreCommitSpace->.pre-commit-config.yaml",
    "build.yml@ZervFlowRustPythonLibSpace->.github/workflows/build.yml",
    "cd.yml@ZervFlowPythonLibSpace->.github/workflows/cd.yml",
    "ci.yml@ZervFlowPythonLibSpace->.github/workflows/ci.yml",
    "lint.yml@ZervFlowPythonLibSpace->.github/workflows/lint.yml",
    "codecov.yml->.codecov.yml",
    "test-leg.yml@ZervFlowPythonLibSpace->.github/workflows/test-leg.yml",
    "test-legs.yml@ZervFlowPythonLibSpace->.github/workflows/test.yml",
    "test.yml@ZervFlowBunSpace->.github/workflows/test.yml",
    "deploy-report.yml@ZervFlowDeployReportSpace->.github/workflows/deploy-report.yml",
    "github-settings.yml@ZervFlowGitHubSettingsSpace->.github/settings.yml",
    "renovate.json5@RenovateSpace->.github/renovate.json5",
}
QUICK_BLOCK_NAMES = {
    "coding-standards.md->CODING_STANDARDS.md",
    "comment-sicko.md->docs/agents/pstack/comment-sicko.md",
    "debrief.md@LocalMarkdownFactory->docs/agents/debrief.md",
    "design-principles.md->docs/reference/design-principles.md",
    "domain.md->docs/agents/domain.md",
    "pstack-license.md->docs/agents/pstack/LICENSE.md",
    "unslop.md->docs/agents/pstack/unslop.md",
    "local-markdown-issue-tracker.md@LocalMarkdownTrackerFactory->docs/agents/issue-tracker.md",
    "local-markdown-triage-labels.md->docs/agents/triage-labels.md",
    "oxfmt-config.ts->oxfmt.config.ts",
    "worktreeinclude->.worktreeinclude",
    "ci.yml@ZervFlowMinimalSpace->.github/workflows/ci.yml",
    "regressed-in.yml@ZervFlowPythonLibBothDeployEventsSpaces->.github/workflows/regressed-in.yml",
    "releaserc.mjs->.releaserc.mjs",
    "security.yml->.github/workflows/security.yml",
    "semantic-pull-request.yml->.github/workflows/semantic-pull-request.yml",
}
WORKFLOW_CASES = [case for case in CASES if case.path.startswith(".github/workflows/")]


def _short_name(case: TemplateCase) -> str:
    return str(case).rpartition("/managed/")[2]


def _slow_but(quick: set[str]) -> list[pytest.ParameterSet]:
    return mark_slow_except(quick, ((_short_name(case), pytest.param(case)) for case in CASES))


def test_every_template_has_a_quick_case() -> None:
    quick = QUICK_RENDERS | QUICK_BLOCK_NAMES

    assert {case.template for case in CASES if _short_name(case) in quick} == {
        case.template for case in CASES
    }


def test_templates_are_found() -> None:
    assert "bakelib/spaces/base/managed/oxfmt-config.ts" in {case.template for case in CASES}


def test_every_template_in_a_managed_folder_is_written_by_a_space() -> None:
    SUITE.assert_all_templates_declared()


def test_every_expected_file_belongs_to_a_template() -> None:
    SUITE.assert_no_stale_expected()


@pytest.mark.parametrize("case", _slow_but(QUICK_RENDERS), ids=str)
def test_template_renders_to_its_expected_file(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_renders(case, tmp_path)


@pytest.mark.parametrize("case", _slow_but(QUICK_BLOCK_NAMES), ids=str)
def test_template_block_names_match_their_snapshot(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_block_names(case, tmp_path)


@pytest.mark.parametrize("case", CASES, ids=str)
@pytest.mark.slow
def test_template_renders_clean_and_stable(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_clean_and_stable(case, tmp_path)


@pytest.mark.parametrize("case", CASES, ids=str)
@pytest.mark.slow
def test_template_renders_no_editable_comment(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_no_editable_comment(case, tmp_path)


def test_every_workflow_template_has_a_pedantic_case() -> None:
    templates = {case.template.rsplit("/", 1)[-1] for case in WORKFLOW_CASES}

    assert templates == {
        "cd.yml",
        "ci.yml",
        "build.yml",
        "deploy-report.yml",
        "lint.yml",
        "regressed-in.yml",
        "security.yml",
        "semantic-pull-request.yml",
        "test-leg.yml",
        "test-legs.yml",
        "test.yml",
    }


@pytest.mark.parametrize("case", WORKFLOW_CASES, ids=str)
@pytest.mark.slow
def test_workflow_template_passes_arbitre_pedantic(case: TemplateCase, tmp_path: Path) -> None:
    SUITE.assert_passes_arbitre(case, tmp_path)


class OxfmtConfigSpace(BaseSpace):
    bake_manage_content = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {OXFMT_CONFIG: super()._get_managed_files()[OXFMT_CONFIG]}


@pytest.mark.parametrize(
    "block",
    [
        pytest.param("", id="empty"),
        pytest.param(
            '    ignorePatterns: ["**/managed/"],\n    proseWrap: "always",\n', id="filled"
        ),
    ],
)
def test_oxfmt_config_with_an_edited_block_is_kept_and_passes_oxfmt(
    block: str, tmp_path: Path
) -> None:
    config = tmp_path / OXFMT_CONFIG
    with contextlib.chdir(tmp_path), context(chdir=tmp_path, dry_run=False):
        OxfmtConfigSpace().managed_content_sync()
        edited = config.read_text(encoding="utf-8").replace("    ignorePatterns: [],\n", block)
        # bytes, so Windows writes LF as sync does and oxfmt accepts the file
        config.write_bytes(edited.encode())
        OxfmtConfigSpace().managed_content_sync()

    result = subprocess.run(
        [_mise_executable("oxfmt"), "--check", OXFMT_CONFIG],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert config.read_text(encoding="utf-8") == edited
    assert block in edited
    assert result.returncode == 0, result.stdout + result.stderr
