import copy
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import threading
import tomllib
from collections.abc import Iterator, Mapping
from contextlib import nullcontext
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from textwrap import indent
from typing import ClassVar, Literal
from unittest.mock import patch
from urllib.parse import unquote

import pytest
import typer
import yaml

from bake import Context, Step, Steps
from bake._typer_compat import get_current_context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces import github_actions
from bakelib.spaces.base import (
    DIST_DOWNLOAD_DIRS,
    BaseSpace,
    BuildTarget,
    CiStep,
    DeployJob,
    DistDownload,
    RegistryJob,
    TokenPermission,
)
from bakelib.spaces.base.steps import (
    ON_TARGET_LEG,
    OWN_REPO,
    TRUSTED,
    CiHook,
    CiWorkflow,
    TokenAccess,
)
from bakelib.spaces.deploy_events import RootDeployEventsSpace, UnitDeployEventsSpace
from bakelib.spaces.github_actions import (
    ZERV_CD_VERSIONING,
    ZERV_CHECK_DEPLOY_ENV_LABELS,
    ZERV_CHECK_DEPLOY_LABEL,
    ZERV_CI_VERSIONING,
    ZERV_CI_VERSIONING_MINIMAL,
    ZERV_FLOW,
    ZERV_FLOW_BASE,
    ZERV_FLOW_PYTHON_LIB,
    ZERV_LINT,
    ZERV_PYTHON_LIB_WORKFLOWS,
    ZERV_TEST,
    ZERV_WORKFLOWS,
    SecurityGitHubActionsSpace,
    ZervFlowGitHubActionsSpace,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowSection,
    ZervFlowWorkflow,
    read_zerv_flow_jobs,
)
from bakelib.spaces.github_actions._deploy_jobs import DOWNLOAD_DIST, SETUP_STEPS
from bakelib.spaces.lib import Publisher
from bakelib.spaces.misc import CodecovSpace, SonarQubeSpace
from bakelib.spaces.node import BunSpace, NodeLibSpace, NpmPublisher
from bakelib.spaces.node import npm as npm_module
from bakelib.spaces.node.npm import NPM_ARGS, PhaseReport
from bakelib.spaces.python import PythonLibSpace, PythonSpace
from bakelib.spaces.python.lib import SETUP_UV
from bakelib.spaces.python.pypi import PyPIPublisher
from bakelib.spaces.rust import RustLibSpace, RustSpace
from bakelib.spaces.rust.crates import CRATE_TAR, UNPACK_CRATE, CratesPublisher
from bakelib.spaces.rust.lib import CRATES_AUTH
from tests.utils.cargo import write_packed_crate
from tests.utils.misc import write_pyproject
from tests.utils.post_update import PostUpdateProcess
from tests.utils.sync import files_of, in_project, sync_error

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
TEST_WORKFLOW = ".github/workflows/test.yml"
LINT_WORKFLOW = ".github/workflows/lint.yml"
LEG_WORKFLOW = ".github/workflows/test-leg.yml"
CODECOV_YML = ".codecov.yml"
DOCS_WORKFLOW = ".github/workflows/docs.yml"
PUBLISH_WORKFLOW = ".github/workflows/publish.yml"
BUILD_WORKFLOW = ".github/workflows/build.yml"
DEPLOY_NPM_WORKFLOW = ".github/workflows/deploy-npm.yml"
OLD_PRE_COMMIT_WORKFLOW = ".github/workflows/pre-commit.yml"
OLD_PRE_COMMIT_TEXT = "name: pre-commit\non:\n    workflow_call:\n"
SEMANTIC_PR_WORKFLOW = ".github/workflows/semantic-pull-request.yml"
RULE = "    # ====================================================\n"
MORE_JOBS = "    # additional jobs\n"
TRUSTED_IF = f"        if: ${{{{ {TRUSTED} }}}}\n"
CHECK_TRUST = f"""\
    check-trust:
        name: check-trust
        runs-on: ubuntu-26.04
        timeout-minutes: 5
        permissions: {{}} # it reads only the event
        outputs:
            trusted: ${{{{ steps.check-trust.outputs.trusted }}}}
        steps:
            - name: check-trust
              id: check-trust
              env:
                  TRUSTED: ${{{{ {OWN_REPO} }}}}
              shell: bash
              run: echo "trusted=$TRUSTED" >> "$GITHUB_OUTPUT"
"""


def _zerv_pin() -> str:
    # the pin the shipped templates carry, so a zerv bump only edits the templates and snapshots
    jobs = resources.files(github_actions.__name__) / "zerv_flow_jobs"
    match = re.search(r"@\w{40} # v[\d.]+", (jobs / "ci-versioning-minimal.yml").read_text())
    assert match is not None
    return match[0]


ZERV_PIN = _zerv_pin()
VERSIONING_BANNER = f"{RULE}    # Versioning\n{RULE}"
CHECKS_BANNER = f"{RULE}    # Checks\n{RULE}"
TEST_AND_LINT = (
    f"\n{CHECKS_BANNER}"
    "    test:\n"
    "        uses: ./.github/workflows/test.yml\n"
    "\n"
    "    lint:\n"
    "        uses: ./.github/workflows/lint.yml\n"
    f"\n{MORE_JOBS}"
)
DEPLOY_BANNER = f"{RULE}    # Deployment without environment\n{RULE}"
DEPLOY_ENV_BANNER = f"{RULE}    # Deployment with environment\n{RULE}"
DEPLOY_DOCS = (
    f"\n{DEPLOY_BANNER}"
    "    deploy-docs:\n"
    "        needs: zerv-versioning\n"
    "        uses: ./.github/workflows/docs.yml\n"
    f"\n{MORE_JOBS}"
)
EMPTY_EXTRA = f"\n{RULE}    # Extra\n{RULE}{MORE_JOBS}"
COMPANY_VERSIONING = Path(__file__).parent / "company-versioning.yml"
# what v0.0.162 wrote for pypi, test-pypi and npm, where npm has step list 2 and its own action
SHARED_STEPS_CD = Path(__file__).parent / "shared-steps-cd.yml"
SHARED_STEPS_LOCK = Path(__file__).parent / "shared-steps-bake.lock"
COMPANY_ZERV_VERSIONING = """\
needs: semantic-release
uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@v1
with:
    schema: standard-base-prerelease-post-dev-context
"""
AFFECTED_PROJECTS = ZervFlowJob("affected-projects", "uses: company/affected.yml@v1\n")
COMPANY_LINT = "uses: company/workflows/.github/workflows/lint.yml@v1\n"
TEST_JOB = "uses: ./.github/workflows/test.yml\n"
LINT_JOB = "uses: ./.github/workflows/lint.yml\n"
DEPLOY_DOCS_JOB = "needs: zerv-versioning\nuses: ./.github/workflows/docs.yml\n"
DOCS_TEMPLATE = ManagedFile.from_text(
    """\
name: docs

on:
    workflow_call:

{% editable workflow_keys %}
permissions:
    contents: read
{% endeditable %}

jobs:
    docs:
        runs-on: ubuntu-26.04
        steps:
            - run: echo docs
""",
    package=__name__,
    name="docs.yml",
)


class ManagedFlow(ZervFlowGitHubActionsSpace):
    bake_manage_content = True


class FlowOnly(ManagedFlow): ...


class PythonJobs(ManagedFlow):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            workflow.checks.jobs.append(ZervFlowJob("test", TEST_JOB))
            workflow.checks.jobs.append(ZervFlowJob("lint", LINT_JOB))
        for path in (TEST_WORKFLOW, LINT_WORKFLOW):
            jobs.workflows[path] = ManagedFile(github_actions.__name__, path.rsplit("/", 1)[-1])
        return jobs


class DocsJobs(PythonJobs):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.deploy_without_env.jobs.append(ZervFlowJob("deploy-docs", DEPLOY_DOCS_JOB))
        jobs.workflows[DOCS_WORKFLOW] = DOCS_TEMPLATE
        return jobs


class FlowFirst(PythonJobs, PythonSpace): ...


class FlowLast(PythonSpace, PythonJobs): ...


class FlowLib(DocsJobs, PythonLibSpace): ...


class LibFlowLast(PythonLibSpace, DocsJobs): ...


class FlowWithPythonLib(ManagedFlow, PythonLibSpace): ...


class PythonNoFlow(PythonLibSpace):
    bake_manage_content = True


class ShowsCiExtra(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.shown = True
        return jobs


class CompanySpace(PythonJobs):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            section = workflow.checks
            section.jobs[section.index("lint")] = ZervFlowJob("lint", COMPANY_LINT)
            section.jobs.append(ZervFlowJob("lint-docs", "uses: company/docs.yml@v1\n"))
        del jobs.workflows[LINT_WORKFLOW]
        return jobs


class CompanyRepo(CompanySpace, PythonSpace): ...


class PlacesJobs(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            section = workflow.checks
            section.jobs.insert(0, ZervFlowJob("first", "uses: company/first.yml@v1\n"))
            section.jobs.append(ZervFlowJob("last", "uses: company/last.yml@v1\n"))
            section.jobs.insert(
                section.index("lint"),
                ZervFlowJob("between", "uses: company/between.yml@v1\n"),
            )
        return jobs


class ReplacesTest(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            section = workflow.checks
            section.jobs[section.index("test")] = ZervFlowJob("test", "uses: company/test.yml@v1\n")
        return jobs


class DropsTest(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            del workflow.checks.jobs[workflow.checks.index("test")]
        del jobs.workflows[TEST_WORKFLOW]
        return jobs


class AnchorsOnMissingJob(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.ci.checks
        section.jobs.insert(section.index("renamed"), ZervFlowJob("mine", "uses: a.yml\n"))
        return jobs


class TwiceInOneSection(FlowFirst):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.checks.jobs.append(ZervFlowJob("test", "uses: company/other.yml@v1\n"))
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
    bake_manage_content = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            TEST_WORKFLOW: ManagedFile.from_text("name: other\n"),
        }


class DeclaresTestWorkflow(ManagedFlow):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.workflows[TEST_WORKFLOW] = ManagedFile(github_actions.__name__, "test.yml")
        return jobs


class FlowBeforeOtherOwner(DeclaresTestWorkflow, OtherOwner): ...


class OtherOwnerBeforeFlow(OtherOwner, DeclaresTestWorkflow): ...


class ChangesTestTimeout(DeclaresTestWorkflow):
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
        jobs.cd.deploy_without_env = section
        jobs.cd.deploy_without_env.jobs.append(ZervFlowJob("cd-only", "uses: a.yml\n"))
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
                    "    {% hook zerv_flow_sections %}\n"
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


class DeclaresCheckTrust(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.jobs.append(ZervFlowJob("check-trust", "uses: company/trust.yml@v1\n"))
        return jobs


SHARED_JOBS = ZervFlowJobs(ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING))


class ReturnsSharedJobs(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        return SHARED_JOBS


class ClashesWithVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.extra.jobs.append(ZervFlowJob("tag-pre-release", "uses: company/tag.yml@v1\n"))
        return jobs


class ClashesWithCompanyVersioning(CompanyVersioning):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_without_env.jobs.append(
            ZervFlowJob("affected-projects", "uses: company/other.yml@v1\n")
        )
        return jobs


class ClashesWithCdVersioning(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.checks.jobs.append(
            ZervFlowJob("semantic-release", "uses: company/release.yml@v1\n")
        )
        return jobs


def _sync(space_cls: type[BaseSpace], project: Path) -> dict[str, str]:
    with in_project(project):
        space_cls().managed_content_sync()
    return files_of(project)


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
    def test_jobs_declared_through_the_hook_render_under_checks(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(FlowFirst, tmp_path)[path]

        assert text.endswith(TEST_AND_LINT)
        assert set(_lock(tmp_path, path).get("editable", {})) == set()

    def test_the_hook_writes_the_reusable_workflows_its_jobs_call(self, tmp_path: Path) -> None:
        files = _sync(FlowFirst, tmp_path)

        assert {TEST_WORKFLOW, LINT_WORKFLOW} <= _workflows(files)
        assert DOCS_WORKFLOW not in files

    def test_a_cd_deployment_job_renders_in_deployment_without_environment(
        self, tmp_path: Path
    ) -> None:
        files = _sync(FlowLib, tmp_path)

        assert files[CD].endswith(TEST_AND_LINT + DEPLOY_DOCS)
        assert files[CI].endswith(TEST_AND_LINT)
        assert DOCS_WORKFLOW in files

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
            "    lint:\n"
            "        uses: company/workflows/.github/workflows/lint.yml@v1\n"
            "\n"
            "    lint-docs:\n"
            "        uses: company/docs.yml@v1\n"
            f"\n{MORE_JOBS}"
        ) in files[path]
        assert files[path].index("    test:\n") < files[path].index("    lint:\n")
        assert LINT_WORKFLOW not in files

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_job_goes_first_last_or_between_two_jobs_of_a_parent(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(PlacesJobs, tmp_path)[path]

        assert text.endswith(
            f"{CHECKS_BANNER}"
            "    first:\n"
            "        uses: company/first.yml@v1\n"
            "\n"
            "    test:\n"
            "        uses: ./.github/workflows/test.yml\n"
            "\n"
            "    between:\n"
            "        uses: company/between.yml@v1\n"
            "\n"
            "    lint:\n"
            "        uses: ./.github/workflows/lint.yml\n"
            "\n"
            "    last:\n"
            "        uses: company/last.yml@v1\n"
            f"\n{MORE_JOBS}"
        )

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_replaced_job_keeps_its_position(self, tmp_path: Path, path: str) -> None:
        text = _sync(ReplacesTest, tmp_path)[path]

        assert text.endswith(
            f"{CHECKS_BANNER}"
            "    test:\n"
            "        uses: company/test.yml@v1\n"
            "\n"
            "    lint:\n"
            "        uses: ./.github/workflows/lint.yml\n"
            f"\n{MORE_JOBS}"
        )

    def test_index_of_a_missing_job_fails_naming_the_section_and_the_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(AnchorsOnMissingJob, tmp_path, capsys)

        assert "'renamed'" in err
        assert "'checks'" in err
        assert [path.name for path in tmp_path.iterdir()] == ["pyproject.toml"]

    def test_a_job_twice_in_one_section_fails_naming_the_section_and_the_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(TwiceInOneSection, tmp_path, capsys)

        assert "'test'" in err
        assert "twice in section 'checks'" in err
        assert [path.name for path in tmp_path.iterdir()] == ["pyproject.toml"]

    @pytest.mark.parametrize(
        ("space_cls", "path"), [(ClaimsFlowPath, CI), (ClaimsReleaserc, ".releaserc.mjs")]
    )
    def test_a_reusable_workflow_on_a_path_the_flow_writes_fails(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space_cls: type[BaseSpace],
        path: str,
    ) -> None:
        err = sync_error(space_cls, tmp_path, capsys)

        assert f"{path!r}" in err
        assert "workflows" in err

    @pytest.mark.parametrize("space_cls", [FlowBeforeOtherOwner, OtherOwnerBeforeFlow])
    def test_a_reusable_workflow_another_space_manages_fails_in_either_base_order(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, space_cls: type[BaseSpace]
    ) -> None:
        err = sync_error(space_cls, tmp_path, capsys)

        assert (
            f"ZervFlowJobs.workflows declares {TEST_WORKFLOW!r}, which a Space already manages"
            in err
        )
        assert "replace its entry in ZervFlowJobs.workflows" in err
        assert "not in `_get_managed_files()`" in err

    def test_a_child_space_still_changes_a_default_of_a_declared_reusable_workflow(
        self, tmp_path: Path
    ) -> None:
        files = _sync(ChangesTestTimeout, tmp_path)

        assert "timeout-minutes: 45\n" in files[TEST_WORKFLOW]

    def test_a_list_or_tuple_assigned_to_a_section_in_the_hook_renders_as_its_jobs(
        self, tmp_path: Path
    ) -> None:
        text = _sync(AssignsLists, tmp_path)[CI]

        assert text.endswith(
            f"{VERSIONING_BANNER}{MORE_JOBS}\n"
            f"{RULE}    # Extra\n{RULE}"
            "    affected-projects:\n"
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
        err = sync_error(AnchorsOnSectionAssignedTwice, tmp_path, capsys)

        assert "section 'extra' has no job 'absent'" in err

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_repo_drops_a_job_by_name(self, tmp_path: Path, path: str) -> None:
        files = _sync(DropsTest, tmp_path)

        assert "test.yml" not in files[path]
        assert "    lint:\n" in files[path]
        assert TEST_WORKFLOW not in files

    def test_a_job_in_two_sections_fails_naming_both_and_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(Clash, tmp_path, capsys)

        assert "'test'" in err
        assert "checks" in err
        assert "extra" in err
        assert [path.name for path in tmp_path.iterdir()] == ["pyproject.toml"]


class TestCheckTrust:
    def test_the_flow_adds_it_only_to_a_workflow_with_a_job_that_reads_it(
        self, tmp_path: Path
    ) -> None:
        files = _sync(CompanyVersioning, tmp_path)

        assert "check-trust" not in files[CI]
        assert files[CD].count(CHECK_TRUST) == 1

    def test_a_hook_that_returns_a_shared_value_syncs_twice_unchanged(self, tmp_path: Path) -> None:
        first = _sync(ReturnsSharedJobs, tmp_path)

        assert first[CI].count(CHECK_TRUST) == 1
        assert _sync(ReturnsSharedJobs, tmp_path) == first

    def test_a_written_check_trust_job_stays_where_the_flow_adds_none(self, tmp_path: Path) -> None:
        _sync(CompanyVersioning, tmp_path)
        written = "    check-trust:\n        uses: a.yml\n"
        path = tmp_path / CI
        path.write_text(path.read_text() + written)

        assert _sync(CompanyVersioning, tmp_path)[CI].endswith(written)

    def test_a_written_check_trust_job_fails_with_the_way_out(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _sync(FlowOnly, tmp_path)
        path = tmp_path / CI
        path.write_text(path.read_text() + "    check-trust:\n        uses: a.yml\n")
        capsys.readouterr()

        err = sync_error(FlowOnly, tmp_path, capsys, records_edits=True)

        assert "job 'check-trust' is written in the editable block 'versioning'" in err
        assert "(delete the written job)" in err


def _versioning_jobs(text: str) -> str:
    return text.split(VERSIONING_BANNER, 1)[1].split(f"\n{MORE_JOBS}", 1)[0]


class TestVersioning:
    def test_ci_defaults_to_the_pre_release_set(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(FlowOnly, tmp_path)[CI])

        assert block.startswith(f"{CHECK_TRUST}\n    check-pre-release:\n")
        assert "\n    zerv-versioning:\n" in block
        assert "\n    tag-pre-release:\n" in block
        assert "'standard-base-prerelease-post-dev'" in block

    def test_the_minimal_set_renders_zerv_versioning_only(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(MinimalVersioning, tmp_path)[CI])

        assert block == (
            "    zerv-versioning:\n"
            "        name: zerv-versioning\n"
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml"
            f"{ZERV_PIN}\n"
        )

    def test_a_company_set_read_from_a_yaml_file_replaces_the_default_set(
        self, tmp_path: Path
    ) -> None:
        text = _sync(CompanyVersioning, tmp_path)[CI]

        assert _versioning_jobs(text) == (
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
        block = _versioning_jobs(cd)

        assert _sync(CompanyVersioning, tmp_path / "company")[CD] == cd
        assert block.startswith(f"{CHECK_TRUST}\n    semantic-release:\n")
        assert block.index("\n    zerv-versioning:\n") < block.index(
            "\n    create-version-prefix-tags:\n"
        )

    def test_cd_prefix_tags_move_only_when_semantic_release_published_a_release(
        self, tmp_path: Path
    ) -> None:
        block = _versioning_jobs(_sync(FlowOnly, tmp_path)[CD])

        assert (
            "    create-version-prefix-tags:\n"
            "        name: create-version-prefix-tags\n"
            "        needs: [check-trust, semantic-release, zerv-versioning]\n"
            "        if: ${{ needs.semantic-release.outputs.new_release_published == 'true' "
            f"&& {TRUSTED} }}}}\n"
        ) in block

    def test_every_cd_versioning_job_has_a_name(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(FlowOnly, tmp_path)[CD])

        for job in ["semantic-release", "zerv-versioning", "create-version-prefix-tags"]:
            assert f"    {job}:\n        name: {job}\n" in block

    def test_a_space_replaces_one_cd_versioning_job_in_place(self, tmp_path: Path) -> None:
        block = _versioning_jobs(_sync(CompanyCdZervVersioning, tmp_path)[CD])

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

        assert text.endswith(
            f"\n\n    affected-projects:\n        uses: company/affected.yml@v1\n\n{MORE_JOBS}"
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
            (DeclaresCheckTrust, "check-trust", "extra"),
            (ClashesWithCompanyVersioning, "affected-projects", "deploy_without_env"),
            (ClashesWithCdVersioning, "semantic-release", "checks"),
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
        err = sync_error(space_cls, tmp_path, capsys)

        assert f"{job!r}" in err
        assert "'versioning'" in err
        assert f"{section!r}" in err


class DeploysEverywhere(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for workflow in (jobs.ci, jobs.cd):
            workflow.deploy_with_env.jobs.append(
                ZervFlowJob("deploy-app", "uses: company/deploy-app.yml@v1\n")
            )
            workflow.deploy_without_env.jobs.append(
                ZervFlowJob("deploy-docs", "uses: company/deploy-docs.yml@v1\n")
            )
        return jobs


class GatedCiDeploys(DeploysEverywhere):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_with_env.jobs.insert(0, ZERV_CHECK_DEPLOY_ENV_LABELS)
        jobs.ci.deploy_without_env.jobs.insert(0, ZERV_CHECK_DEPLOY_LABEL)
        return jobs


class ShowsCiDeploy(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_without_env.shown = True
        return jobs


class DeclaresCiDeployGate(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_without_env.jobs.append(ZERV_CHECK_DEPLOY_LABEL)
        return jobs


class ReplacesGate(DeclaresCiDeployGate):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.ci.deploy_without_env
        section.jobs[section.index(ZERV_CHECK_DEPLOY_LABEL.name)] = ZervFlowJob(
            ZERV_CHECK_DEPLOY_LABEL.name, "uses: company/gate.yml@v1\n"
        )
        return jobs


class ClashesWithOwnGate(DeclaresCiDeployGate):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_without_env.jobs.append(
            ZervFlowJob("check-deploy-label", "uses: company/gate.yml@v1\n")
        )
        return jobs


class ClashesWithLaterGate(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.checks.jobs.append(
            ZervFlowJob("check-deploy-env-labels", "uses: company/gate.yml@v1\n")
        )
        jobs.ci.deploy_with_env.jobs.append(ZERV_CHECK_DEPLOY_ENV_LABELS)
        return jobs


class SameNameAsGateInCd(GatedCiDeploys):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.deploy_without_env.jobs.append(
            ZervFlowJob("check-deploy-label", "uses: company/gate.yml@v1\n")
        )
        return jobs


NO_LABELS_BY_HAND = (
    "            # a run without a pull request, such as a manual one, has no labels\n"
    "            labels: ${{ !github.event.pull_request && '[]' || '' }}\n"
)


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
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-labels-with-prefix.yml"
            f"{ZERV_PIN}\n"
            "        with:\n"
            '            prefix: "deploy-"\n'
            f"{NO_LABELS_BY_HAND}"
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
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml"
            f"{ZERV_PIN}\n"
            "        with:\n"
            '            target_label: "deploy"\n'
            f"{NO_LABELS_BY_HAND}"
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

        assert files[CI].endswith(
            f'            target_label: "deploy"\n{NO_LABELS_BY_HAND}\n{MORE_JOBS}'
        )
        assert "check-deploy-env-labels" not in files[CI]
        assert "Deployment" not in files[CD]

    def test_a_space_replaces_a_gate_with_its_own(self, tmp_path: Path) -> None:
        text = _sync(ReplacesGate, tmp_path)[CI]

        assert text.endswith(
            f"    check-deploy-label:\n        uses: company/gate.yml@v1\n\n{MORE_JOBS}"
        )

    @pytest.mark.parametrize(
        ("space_cls", "job", "places"),
        [
            (ClashesWithOwnGate, "check-deploy-label", ("twice in section 'deploy_without_env'",)),
            (
                ClashesWithLaterGate,
                "check-deploy-env-labels",
                ("'checks'", "'deploy_with_env'"),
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
        err = sync_error(space_cls, tmp_path, capsys)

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
        jobs.ci.checks.jobs.append(ZervFlowJob("lint", "uses: company/lint.yml@v1\n"))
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

        err = sync_error(DeclaresLint, tmp_path, capsys)

        assert "'lint'" in err
        assert "'checks'" in err
        assert "'deploy_without_env'" in err

    def test_a_declared_job_named_like_a_job_added_to_the_versioning_block_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _edit_last_block(tmp_path, FlowOnly, "deploy-docs")
        capsys.readouterr()

        err = sync_error(DeploysEverywhere, tmp_path, capsys)

        assert "'deploy-docs'" in err
        assert "'versioning'" in err
        assert "'deploy_without_env'" in err


class ShowsCdChecks(ShowsCiDeploy):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.checks.shown = True
        return jobs


class DeclaresLintTwice(ShowsCdChecks, DeclaresLint):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.cd.checks.jobs.append(ZervFlowJob("lint", "uses: company/lint.yml@v1\n"))
        return jobs


WRITTEN_LINT = "    lint:\n        uses: a.yml\n"
WRITTEN_NOTIFY = "    notify:\n        uses: b.yml\n"


class TestFollowingTheBlockJobError:
    def test_dropping_the_declared_job_keeps_the_edits_of_every_file_it_was_in(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresLintTwice, tmp_path)
        for path, written in ((CI, WRITTEN_LINT), (CD, WRITTEN_NOTIFY)):
            workflow = tmp_path / path
            workflow.write_text(workflow.read_text() + written)
        capsys.readouterr()
        sync_error(DeclaresLintTwice, tmp_path, capsys, records_edits=True)

        files = _sync(ShowsCdChecks, tmp_path)

        assert files[CI].endswith(WRITTEN_LINT)
        assert files[CD].endswith(WRITTEN_NOTIFY)

    def test_the_error_says_to_show_a_section_that_dropping_the_job_would_empty(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + WRITTEN_LINT)
        capsys.readouterr()

        err = sync_error(DeclaresLintJob, tmp_path, capsys, records_edits=True)

        assert "set `shown = True` on section 'checks', which has no other job" in err

        class ShowsChecks(FlowOnly):
            def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
                jobs = super()._get_zerv_flow_jobs()
                jobs.ci.checks.shown = True
                return jobs

        assert _sync(ShowsChecks, tmp_path)[CI].endswith(WRITTEN_LINT)

    def test_the_error_says_nothing_of_shown_when_the_section_keeps_a_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresTwoChecks, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + WRITTEN_LINT)
        capsys.readouterr()

        err = sync_error(DeclaresTwoChecks, tmp_path, capsys, records_edits=True)

        assert "to keep the written one" in err
        assert "shown" not in err


class DeclaresTwoChecks(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for name in ("lint", "test"):
            jobs.ci.checks.jobs.append(ZervFlowJob(name, f"uses: company/{name}.yml@v1\n"))
        return jobs


class TestUpgrade:
    @staticmethod
    def _with_old_pre_commit_workflow(project: Path, text: str) -> None:
        # what a v0.0.94 sync left: the file and its bake.lock entry
        _sync(FlowFirst, project)
        (project / OLD_PRE_COMMIT_WORKFLOW).write_text(text)
        digest = hashlib.sha256(OLD_PRE_COMMIT_TEXT.encode()).hexdigest()
        with (project / "bake.lock").open("a") as lock:
            lock.write(
                f'\n[managed-content."{OLD_PRE_COMMIT_WORKFLOW}"]\n'
                'template = "bakelib.spaces.github_actions:pre-commit.yml"\n'
                f'hash = "sha256:{digest}"\n'
            )

    def test_sync_deletes_the_old_pre_commit_workflow(self, tmp_path: Path) -> None:
        self._with_old_pre_commit_workflow(tmp_path, OLD_PRE_COMMIT_TEXT)

        files = _sync(FlowFirst, tmp_path)

        assert OLD_PRE_COMMIT_WORKFLOW not in files
        assert LINT_WORKFLOW in files
        assert OLD_PRE_COMMIT_WORKFLOW not in files["bake.lock"]

    def test_sync_keeps_an_edited_old_pre_commit_workflow_as_the_project_own(
        self, tmp_path: Path
    ) -> None:
        edited = OLD_PRE_COMMIT_TEXT + "# my own step\n"
        self._with_old_pre_commit_workflow(tmp_path, edited)

        files = _sync(FlowFirst, tmp_path)

        assert files[OLD_PRE_COMMIT_WORKFLOW] == edited
        assert OLD_PRE_COMMIT_WORKFLOW not in files["bake.lock"]

    @pytest.mark.parametrize("path", [CI, CD])
    def test_edited_blocks_of_the_previous_layout_drop_with_a_note(
        self, tmp_path: Path, path: str, capsys: pytest.CaptureFixture
    ) -> None:
        workflow = tmp_path / path
        _sync(PreviousLayout, tmp_path)
        workflow.write_text(
            workflow.read_text().replace(
                "    # (editable) jobs\n", "    # (editable) jobs\n    docs:\n        uses: a.yml\n"
            )
        )
        _sync(PreviousLayout, tmp_path)
        capsys.readouterr()

        files = _sync(FlowFirst, tmp_path)

        assert files[path].endswith(TEST_AND_LINT)
        assert "docs:" not in files[path]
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
        jobs.ci.checks.jobs.append(ZervFlowJob("lint", self.lint_job))
        return jobs


class DeclaresLintOnFirstCall(FlowOnly):
    calls: ClassVar[list[int]] = []

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        self.calls.append(1)
        if len(self.calls) == 1:
            jobs.ci.checks.jobs.append(ZervFlowJob("lint", DeclaresLintJob.lint_job))
        else:
            jobs.ci.checks.shown = True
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
        section = jobs.ci.checks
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
            f"{CHECKS_BANNER}"
            "    lint:\n"
            "        uses: company/workflows/.github/workflows/lint.yml@v2\n"
            "        with:\n"
            "            strict: true\n"
            f"\n{MORE_JOBS}{OWN_JOB}"
        )
        assert _lock(tmp_path, CI)["editable"] == {LINT_PIN: "v2", "checks": OWN_JOB}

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
        assert _lock(tmp_path, CI)["editable"] == {"checks": OWN_JOB}

    def test_every_pinned_call_gets_its_own_block_and_no_comment(self, tmp_path: Path) -> None:
        text = _sync(DeclaresStepsJob, tmp_path)[CI]

        assert text.endswith(
            "    build:\n"
            "        runs-on: ubuntu-24.04\n"
            "        steps:\n"
            "            - uses: actions/checkout@v4\n"
            "            - name: again\n"
            "              uses: actions/checkout@v4 # v4\n"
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
            "            - uses: actions/checkout@v4\n"
            "              with:\n"
            "                  uses: o/input@v1\n"
            "            - run: |\n"
            "                  cat > workflow.yml <<YAML\n"
            "                  uses: o/x@v1\n"
            "                  - uses: o/y@v1\n"
            "                  YAML\n"
            "            - name: last\n"
            "              uses: o/last@v1\n"
            f"\n{MORE_JOBS}"
        )

    def test_a_bump_of_a_quoted_pin_is_kept(self, tmp_path: Path) -> None:
        workflow = tmp_path / CI
        text = _sync(DeclaresQuotedJob, tmp_path)[CI]
        assert text.endswith(
            '            - uses: "actions/checkout@v4"\n'
            "            - name: mise\n"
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
        err = sync_error(SamePinBlockFromTwoJobs, tmp_path, capsys)

        assert "'a-b'" in err
        assert "'a_b'" in err
        assert "'pin_a_b_company_lint_yml'" in err
        assert [path.name for path in tmp_path.iterdir()] == ["pyproject.toml"]

    def test_declared_jobs_in_two_sections_fail_before_the_lock_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / "bake.lock").write_text("not toml =\n")

        err = sync_error(Clash, tmp_path, capsys)

        assert "'checks'" in err
        assert "'extra'" in err
        assert "bake.lock" not in err

    def test_a_job_written_in_a_block_and_declared_fails_saying_to_remove_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + "    lint:\n        uses: a.yml\n")
        capsys.readouterr()

        err = sync_error(DeclaresLintJob, tmp_path, capsys, records_edits=True)

        assert "'lint'" in err
        assert "block 'checks'" in err
        assert "section 'checks'" in err
        assert "remove one of the two" in err

    def test_a_hook_that_changes_between_calls_cannot_split_the_check_from_the_render(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + "    lint:\n        uses: a.yml\n")
        DeclaresLintOnFirstCall.calls.clear()
        capsys.readouterr()

        err = sync_error(DeclaresLintOnFirstCall, tmp_path, capsys, records_edits=True)

        assert "job 'lint' is written in the editable block 'checks'" in err

    @pytest.mark.parametrize("key", ['"lint"', "'lint'", "lint ", '"lint" '])
    def test_a_quoted_or_spaced_job_key_in_a_block_still_counts_as_that_job(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, key: str
    ) -> None:
        _sync(DeclaresLintJob, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text() + f"    {key}:\n        uses: a.yml\n")
        capsys.readouterr()

        err = sync_error(DeclaresLintJob, tmp_path, capsys, records_edits=True)

        assert "job 'lint' is written in the editable block 'checks'" in err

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

        err = sync_error(ShowsCiDeploy, tmp_path, capsys, records_edits=True)

        assert "'docs'" in err
        assert "'versioning'" in err
        assert "'deploy_without_env'" in err
        assert "remove one of the two" in err

    def test_a_repo_takes_a_declared_job_over_by_dropping_it_and_writing_it_in_the_block(
        self, tmp_path: Path
    ) -> None:
        own = "    lint:\n        uses: a.yml\n"
        _sync(DeclaresLintJob, tmp_path)

        dropped = _sync(TakesLintOver, tmp_path)[CI]
        assert dropped.endswith(f"{CHECKS_BANNER}{MORE_JOBS}")
        (tmp_path / CI).write_text(dropped + own)

        assert _sync(TakesLintOver, tmp_path)[CI] == dropped + own
        assert _lock(tmp_path, CI)["editable"] == {"checks": own}

    def test_a_job_dropped_and_written_in_one_go_stops_sync(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        text = _sync(DeclaresLintJob, tmp_path)[CI]
        own = "    lint:\n        uses: a.yml\n"
        (tmp_path / CI).write_text(text.split(CHECKS_BANNER)[0] + CHECKS_BANNER + MORE_JOBS + own)
        capsys.readouterr()

        err = sync_error(TakesLintOver, tmp_path, capsys)

        assert "To write it yourself instead, undo your edit, sync, then make the edit" in err


def _reusable(*paths: str) -> dict[str, ManagedFile]:
    return {path: ManagedFile(github_actions.__name__, path.rsplit("/", 1)[-1]) for path in paths}


def _deploy_job(target: str) -> ZervFlowJob:
    return ZervFlowJob(
        f"deploy-{target}", f"uses: company/deploy.yml@v1\nwith:\n    to: {target}\n"
    )


PYTHON_CHECKS = [ZervFlowJob("test", TEST_JOB), ZervFlowJob("lint", LINT_JOB)]
PYTHON_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING, checks=PYTHON_CHECKS),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        checks=PYTHON_CHECKS,
        deploy_without_env=[ZervFlowJob("deploy-docs", DEPLOY_DOCS_JOB)],
    ),
    workflows={**_reusable(TEST_WORKFLOW, LINT_WORKFLOW), DOCS_WORKFLOW: DOCS_TEMPLATE},
)
COMPANY_SERVICE = ZervFlowJobs(
    ci=ZervFlowWorkflow(
        versioning=ZERV_CI_VERSIONING_MINIMAL,
        deploy_with_env=(ZERV_CHECK_DEPLOY_ENV_LABELS, _deploy_job("staging")),
    ),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        deploy_with_env=ZervFlowSection([_deploy_job("production")]),
    ),
)
NO_VERSIONING_SET = ZervFlowJobs(ci=ZervFlowWorkflow(extra=[AFFECTED_PROJECTS]))


class PicksPythonLib(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonSpace):
    zerv_flow = PYTHON_LIB


class PicksBase(FlowOnly):
    zerv_flow = ZERV_FLOW_BASE


class AddsOnTopOfPythonLib(ManagedFlow):
    zerv_flow = PYTHON_LIB

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.checks.jobs.append(ZervFlowJob("lint-docs", "uses: company/docs.yml@v1\n"))
        del jobs.cd.deploy_without_env.jobs[jobs.cd.deploy_without_env.index("deploy-docs")]
        del jobs.workflows[DOCS_WORKFLOW]
        return jobs


class CompanyServiceSpace(ManagedFlow):
    zerv_flow = COMPANY_SERVICE


class CompanyServiceRepo(CompanyServiceSpace, PythonSpace): ...


class CompanyServiceRepoFlowLast(PythonSpace, CompanyServiceSpace): ...


class CompanyRepoWithOwnKind(CompanyServiceSpace, SonarQubeSpace, CodecovSpace, PythonSpace):
    zerv_flow = PYTHON_LIB


class PythonLibAfterPython(SonarQubeSpace, CodecovSpace, PythonSpace, ManagedFlow):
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

        assert files[CI].endswith(OWN_TEST_AND_LINT)
        assert files[CD].endswith(OWN_TEST_AND_LINT + DEPLOY_DOCS)
        assert _versioning_jobs(files[CI]).startswith(f"{CHECK_TRUST}\n    check-pre-release:\n")
        assert _versioning_jobs(files[CD]).startswith(f"{CHECK_TRUST}\n    semantic-release:\n")
        assert {TEST_WORKFLOW, LINT_WORKFLOW, DOCS_WORKFLOW} <= _workflows(files)

    def test_the_base_value_is_what_a_space_that_sets_nothing_gets(self, tmp_path: Path) -> None:
        assert _sync(PicksBase, tmp_path / "base") == _sync(FlowOnly, tmp_path / "default")

    def test_the_hook_changes_a_picked_kind_on_top(self, tmp_path: Path) -> None:
        files = _sync(AddsOnTopOfPythonLib, tmp_path)

        assert files[CI].endswith(
            TEST_AND_LINT.removesuffix(MORE_JOBS)
            + f"    lint-docs:\n        uses: company/docs.yml@v1\n\n{MORE_JOBS}"
        )
        assert files[CD].endswith(TEST_AND_LINT)
        assert DOCS_WORKFLOW not in files

    def test_a_change_on_top_leaves_the_shared_kind_as_it_was(self, tmp_path: Path) -> None:
        before = _sync(PicksPythonLib, tmp_path / "before")

        _sync(AddsOnTopOfPythonLib, tmp_path / "changed")

        assert _sync(PicksPythonLib, tmp_path / "after") == before
        assert [job.name for job in PYTHON_CHECKS] == ["test", "lint"]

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
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-labels-with-prefix.yml"
            f"{ZERV_PIN}\n"
            "        with:\n"
            '            prefix: "deploy-"\n'
            f"{NO_LABELS_BY_HAND}"
            "\n"
            "    deploy-staging:\n"
            "        uses: company/deploy.yml@v1\n"
            "        with:\n"
            "            to: staging\n"
            f"\n{MORE_JOBS}"
        )
        assert _versioning_jobs(files[CI]).startswith("    zerv-versioning:\n")
        assert files[CD].endswith(
            f"{DEPLOY_ENV_BANNER}"
            "    deploy-production:\n"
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

        assert f"jobs:\n{VERSIONING_BANNER}{CHECK_TRUST}\n{MORE_JOBS}{OWN_TEST_AND_LINT}" in text


TAKE_OVER = (
    "        # repository secrets; to use an environment, take this job over in the section's "
    "block and drop the ignore\n"
    "        # arbitre ignore=secrets-outside-env\n"
)
SONAR_OIDC = "SonarQube Cloud secretless analysis"
REPORT_RIGHTS = (
    "        permissions:\n"
    "            contents: read\n"
    f"            id-token: write # upload coverage to Codecov by OIDC; {SONAR_OIDC}\n"
)
NEEDS_TRUST = "        needs: check-trust\n"
PASSED_REPORT = f"        with:\n            report: ${{{{ {TRUSTED} }}}}\n"
SHIPPED_TEST = (
    f"    test:\n{REPORT_RIGHTS}{NEEDS_TRUST}"
    f"        uses: $/.github/workflows/test.yml\n{PASSED_REPORT}"
)
OWN_TEST_CALL = "        uses: ./.github/workflows/test.yml\n"
OWN_TEST_AND_LINT = TEST_AND_LINT.replace(
    OWN_TEST_CALL, f"{REPORT_RIGHTS}{NEEDS_TRUST}{OWN_TEST_CALL}{PASSED_REPORT}"
)
SHIPPED_LINT = "    lint:\n        uses: $/.github/workflows/lint.yml\n"
SHIPPED_TEST_AND_LINT = f"\n{CHECKS_BANNER}{SHIPPED_TEST}\n{SHIPPED_LINT}\n{MORE_JOBS}"
SHIPPED_BUILD = (
    "    build:\n"
    "        needs: zerv-versioning\n"
    "        uses: $/.github/workflows/build.yml\n"
    "        with:\n"
    "            version: ${{ fromJson(needs.zerv-versioning.outputs.versions).pep440 }}\n"
)


def _shipped_pin(action: str, text: str) -> str:
    # read from the source, so a `bake update` pin bump needs no edit here
    match = re.search(rf"uses: {re.escape(action)}@(\w{{40}} # v[\d.]+)", text)
    assert match is not None, f"no pinned {action} in the source"
    return match[1]


CHECKOUT_PIN = _shipped_pin("actions/checkout", SETUP_STEPS)
# a private repo needs the token to fetch old blobs, and every repo to push its events
FULL_HISTORY_CHECKOUT = {"fetch-depth": 0, "filter": "blob:none", "persist-credentials": True}
MISE_PIN = _shipped_pin("jdx/mise-action", SETUP_STEPS)
DOWNLOAD_PIN = _shipped_pin("actions/download-artifact", DOWNLOAD_DIST)
BUILD_ARTIFACT_IDS = "${{ needs.build.outputs.dist_artifact_ids }}"
SETUP_UV_PIN = _shipped_pin("astral-sh/setup-uv", SETUP_UV)
MERGED_FOLDER = "${{ runner.temp }}/dist"
MERGE_DIST = """\
                  mkdir -p dist
                  for folder in "${folders[@]}"; do
                      cp -R "$folder." dist/
                  done
"""


def _download_steps(ids: str, folder: str, merge: str = "") -> str:
    return f"""\
            - name: download-dist
              uses: actions/download-artifact@{DOWNLOAD_PIN}
              with:
                  artifact-ids: {ids}
                  path: {folder}/dist-default/

            - name: check-dist
              env:
                  ARTIFACT_IDS: {ids}
                  DOWNLOADED: {folder}
              run: |
                  # download-artifact only warns when one of several artifacts is missing
                  shopt -s nullglob
                  read -ra ids <<< "${{ARTIFACT_IDS//,/ }}"
                  folders=("$DOWNLOADED"/dist-*/)
                  if [ "${{#ids[@]}}" -ne 1 ] || [ "${{#folders[@]}}" -ne 1 ]; then
                      echo "::error::legs: 1, artifact IDs: ${{#ids[@]}}, \
downloads: ${{#folders[@]}}"
                      exit 1
                  fi
{merge}"""


CHECK_DEPLOY_STEPS = f"""\
            - name: checkout
              uses: actions/checkout@{CHECKOUT_PIN}
              with:
                  persist-credentials: true # the deploy may use git on origin

            - name: setup-mise
              uses: jdx/mise-action@{MISE_PIN}
              with:
                  cache: false # no cache beside a token that may hold contents: write

            - name: install-dependencies
              run: uv sync --all-extras --all-groups --frozen

            - name: setup-path
              run: echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"

{_download_steps(BUILD_ARTIFACT_IDS, MERGED_FOLDER, MERGE_DIST)}
            - name: post-deploy
              run: bake deploy --registry "$REGISTRY" --version "$VERSION" --tier post-deploy

            - name: check-deploy
              run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"
"""


RAISED_SHA = "0123456789abcdef0123456789abcdef01234567"
RAISED_PIN = f"{RAISED_SHA} # v7.0.2"


DEPLOY_NEEDS = "        needs: [check-trust, build, zerv-versioning]\n"
DEPLOY_HEAD = f"{DEPLOY_NEEDS}{TRUSTED_IF}"
UPLOAD_HEAD = f"        needs: [check-trust, build]\n{TRUSTED_IF}"
SEMVER_VERSION = "${{ fromJson(needs.zerv-versioning.outputs.versions).semver }}"
PEP440_VERSION = "${{ fromJson(needs.zerv-versioning.outputs.versions).pep440 }}"
ALLOW_FAIL = (
    "        # allow_fail: a failed job shows red without failing the workflow\n"
    "        # arbitre ignore=continue-on-error\n"
    "        continue-on-error: true\n"
)
PUBLISH_COMMANDS = {
    "pypi": (
        "uv publish --publish-url https://upload.pypi.org/legacy/ "
        "--check-url https://pypi.org/simple/"
    ),
    "test-pypi": (
        "uv publish --publish-url https://test.pypi.org/legacy/ "
        "--check-url https://test.pypi.org/simple/"
    ),
    "crates": (
        'cargo publish --no-verify --locked --allow-dirty --manifest-path "$crate/Cargo.toml"'
    ),
}


CRATES_ACTION_PIN = _shipped_pin("rust-lang/crates-io-auth-action", CRATES_AUTH)
UV_SETUP = f"""\
            - name: setup-uv
              uses: astral-sh/setup-uv@{SETUP_UV_PIN}
              with:
                  version: latest-known
                  require-checksums: true
                  enable-cache: false # a publishing job restores no cache
"""
CRATES_IO_AUTH = f"""\
            - name: crates-io-auth
              id: crates-io-auth
              uses: rust-lang/crates-io-auth-action@{CRATES_ACTION_PIN}
"""
PUBLISH_PYPI = """\
              run: |
                  {command}
"""
PUBLISH_CRATE = """\
              env:
                  CARGO_REGISTRY_TOKEN: ${{{{ steps.crates-io-auth.outputs.token }}}}
              run: |
{unpack}
                  # a rerun passes when the version is there from an earlier run
                  {command} 2>&1 | tee "$RUNNER_TEMP/publish.log" ||
                      grep -qF -e "already exists on crates.io" "$RUNNER_TEMP/publish.log"
"""


def _rendered_upload(registry: str, head: str) -> str:
    setup, publish = (
        (CRATES_IO_AUTH, PUBLISH_CRATE) if registry == "crates" else (UV_SETUP, PUBLISH_PYPI)
    )
    return f"""\
    deploy-{registry}:
        name: deploy-{registry}
{head}        runs-on: ubuntu-26.04
        timeout-minutes: 15
        # it may upload, so it runs no project code: no checkout, no install, no cache
        environment: {registry}
        permissions:
            id-token: write # upload by trusted publishing
        outputs:
            uploaded: ${{{{ steps.set-uploaded.outputs.uploaded }}}}
        defaults:
            run:
                shell: bash
        steps:
{_download_steps(BUILD_ARTIFACT_IDS, MERGED_FOLDER, MERGE_DIST)}
{setup}
            - name: publish
{publish.format(command=PUBLISH_COMMANDS[registry], unpack=indent(UNPACK_CRATE, " " * 18))}
            - name: set-uploaded
              id: set-uploaded
              run: echo "uploaded=true" >> "$GITHUB_OUTPUT"
"""


def _rendered_deploy(
    registry: str, head: str = UPLOAD_HEAD, *, check: str = CHECK_DEPLOY_STEPS
) -> str:
    version = SEMVER_VERSION if registry == "crates" else PEP440_VERSION
    uploaded = f"!cancelled() && needs.deploy-{registry}.outputs.uploaded == 'true' && {TRUSTED}"
    return (
        f"{_rendered_upload(registry, head)}\n"
        f"    check-deploy-{registry}:\n"
        f"        name: check-deploy-{registry}\n"
        f"        needs: [check-trust, build, zerv-versioning, deploy-{registry}]\n"
        f"        if: ${{{{ {uploaded} }}}}\n"
        f"{ALLOW_FAIL if head.endswith(ALLOW_FAIL) else ''}"
        "        runs-on: ubuntu-26.04\n"
        "        timeout-minutes: 15\n"
        "        permissions:\n"
        "            contents: read\n"
        "        env:\n"
        f"            REGISTRY: {registry}\n"
        f"            VERSION: {version}\n"
        "        defaults:\n"
        "            run:\n"
        "                shell: bash\n"
        f"        steps:\n{check}"
    )


SHIPPED_BUILD_AND_DEPLOY = f"{SHIPPED_BUILD}\n{_rendered_deploy('pypi')}"
SHIPPED_CI_BUILD = f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n{MORE_JOBS}"
SHIPPED_DEPLOY = f"\n{DEPLOY_BANNER}{SHIPPED_BUILD_AND_DEPLOY}\n{MORE_JOBS}"
FLOW_WORKFLOWS = {CI, CD, SEMANTIC_PR_WORKFLOW}
CALLED = "\non:\n    workflow_call:\n"
COMPANY_TEST = ZervFlowJob("test", "uses: company/workflows/.github/workflows/test.yml@v1\n")
COMPANY_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING_MINIMAL, checks=[ZERV_LINT]),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        checks=[ZERV_LINT, ZERV_TEST],
    ),
    workflows=ZERV_PYTHON_LIB_WORKFLOWS,
)


class PicksShippedPython(SonarQubeSpace, CodecovSpace, PythonSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW


class PicksShippedPythonLib(SonarQubeSpace, CodecovSpace, PythonLibSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW_PYTHON_LIB


class ChangesShippedPythonLib(PythonLibSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.deploy_without_env.jobs.insert(0, ZERV_CHECK_DEPLOY_LABEL)
        for workflow in (jobs.ci, jobs.cd):
            checks = workflow.checks
            del checks.jobs[checks.index("lint")]
            checks.jobs[checks.index("test")] = COMPANY_TEST
        for path in ZERV_WORKFLOWS:
            del jobs.workflows[path]
        return jobs


class PicksCompanyLib(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonLibSpace):
    zerv_flow = COMPANY_LIB


class TestShippedPythonKinds:
    def test_the_python_kind_writes_test_and_lint_in_ci_and_cd_with_their_workflows(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PicksShippedPython, tmp_path)

        assert files[CI].endswith(SHIPPED_TEST_AND_LINT)
        assert files[CD].endswith(SHIPPED_TEST_AND_LINT)
        assert _versioning_jobs(files[CI]).startswith(f"{CHECK_TRUST}\n    check-pre-release:\n")
        assert _versioning_jobs(files[CD]).startswith(f"{CHECK_TRUST}\n    semantic-release:\n")
        assert _workflows(files) == FLOW_WORKFLOWS | {
            TEST_WORKFLOW,
            LINT_WORKFLOW,
            LEG_WORKFLOW,
        }
        assert f"name: test\n{CALLED}" in files[TEST_WORKFLOW]
        assert f"name: test-leg\n{CALLED}" in files[LEG_WORKFLOW]
        assert f"name: lint\n{CALLED}" in files[LINT_WORKFLOW]

    def test_the_python_library_kind_builds_once_and_deploys_to_pypi_from_cd(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PicksShippedPythonLib, tmp_path)

        assert files[CI].endswith(SHIPPED_TEST_AND_LINT + SHIPPED_CI_BUILD)
        assert files[CD].endswith(SHIPPED_TEST_AND_LINT + SHIPPED_DEPLOY)
        assert _workflows(files) == FLOW_WORKFLOWS | {
            TEST_WORKFLOW,
            LINT_WORKFLOW,
            LEG_WORKFLOW,
            BUILD_WORKFLOW,
        }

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

        shipped = files[path].split(CHECKS_BANNER)[1]

        assert "(editable) pin" not in shipped

    def test_the_hook_adds_a_gate_drops_lint_and_replaces_test_on_a_shipped_kind(
        self, tmp_path: Path
    ) -> None:
        files = _sync(ChangesShippedPythonLib, tmp_path)

        company_test = (
            f"\n{CHECKS_BANNER}"
            "    test:\n"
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
            "        uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml"
            f"{ZERV_PIN}\n"
            "        with:\n"
            '            target_label: "deploy"\n'
            f"{NO_LABELS_BY_HAND}"
            f"\n{SHIPPED_BUILD}\n{MORE_JOBS}"
        )
        assert files[CD].endswith(company_test + SHIPPED_DEPLOY)
        assert _workflows(files) == FLOW_WORKFLOWS | {BUILD_WORKFLOW}

    def test_a_change_on_top_leaves_the_shipped_kinds_as_they_were(self, tmp_path: Path) -> None:
        before = _sync(PicksShippedPythonLib, tmp_path / "before")

        _sync(ChangesShippedPythonLib, tmp_path / "changed")

        assert _sync(PicksShippedPythonLib, tmp_path / "after") == before
        assert _sync(PicksShippedPython, tmp_path / "python")[CI] + SHIPPED_CI_BUILD == before[CI]
        assert set(ZERV_WORKFLOWS) == {TEST_WORKFLOW, LINT_WORKFLOW}

    def test_a_kind_built_from_the_shipped_workflows_changes_its_own_copy(self) -> None:
        kind = ZervFlowJobs(workflows=ZERV_WORKFLOWS)

        kind.workflows[BUILD_WORKFLOW] = ZERV_PYTHON_LIB_WORKFLOWS[BUILD_WORKFLOW]

        assert set(ZERV_WORKFLOWS) == {TEST_WORKFLOW, LINT_WORKFLOW}

    def test_a_company_kind_built_from_the_shipped_jobs_takes_their_workflows_as_one_value(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PicksCompanyLib, tmp_path)

        assert files[CI].endswith(
            f"\n{CHECKS_BANNER}{SHIPPED_LINT}\n{MORE_JOBS}" + SHIPPED_CI_BUILD
        )
        assert files[CD].endswith(
            f"\n{CHECKS_BANNER}{SHIPPED_LINT}\n{SHIPPED_TEST}\n{MORE_JOBS}" + SHIPPED_DEPLOY
        )
        assert _workflows(files) == FLOW_WORKFLOWS | {
            TEST_WORKFLOW,
            LINT_WORKFLOW,
            LEG_WORKFLOW,
            BUILD_WORKFLOW,
        }

    def test_a_space_that_picks_nothing_gets_no_python_job_and_no_reusable_workflow(
        self, tmp_path: Path
    ) -> None:
        files = _sync(FlowWithPythonLib, tmp_path)

        assert _workflows(files) == FLOW_WORKFLOWS
        assert "Checks" not in files[CI] + files[CD]


OWN_TEST_WITH_MATRIX = ManagedFile.from_text("""\
name: mine
on:
    workflow_call:
        inputs: {}
jobs:
    test:
        strategy:
            matrix:
                os: [ubuntu-26.04]
        runs-on: ${{ matrix.os }}
        steps:
            - run: echo test
""")
OWN_BARE_WORKFLOW = ManagedFile.from_text("name: mine\n")


class ChangesWorkflows(ManagedFlow, PythonSpace):
    zerv_flow = ZERV_FLOW
    # a path with no file is dropped
    changed: ClassVar[dict[str, ManagedFile | None]] = {}
    detached: ClassVar[tuple[str, ...]] = ()

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        for path, managed_file in self.changed.items():
            jobs.workflows.pop(path)
            if managed_file:
                jobs.workflows[path] = managed_file
        for path in self.detached:
            jobs.workflows[path] = jobs.workflows[path].detach()
        return jobs


class ScannedChange(SonarQubeSpace, ChangesWorkflows): ...


class ScannedChangeAfterTheFlow(ChangesWorkflows, SonarQubeSpace): ...


class CoveredChange(CodecovSpace, ChangesWorkflows): ...


class CoveredChangeAfterTheFlow(ChangesWorkflows, CodecovSpace): ...


class OwnReportStepChange(ChangesWorkflows):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        own = CiStep("after_test", "- run: echo publish\n", frozenset({"report"}))
        return {**super()._get_ci_steps(), "own-report": own}


class TestReportStepsWithNowhereToRun:
    @pytest.mark.parametrize(
        ("space", "step"),
        [
            (ScannedChange, "sonarqube-scan"),
            (ScannedChangeAfterTheFlow, "sonarqube-scan"),
            (CoveredChange, "upload-coverage-reports-to-codecov"),
            (CoveredChangeAfterTheFlow, "upload-coverage-reports-to-codecov"),
            (OwnReportStepChange, "own-report"),
        ],
    )
    @pytest.mark.parametrize(
        ("changed", "named"),
        [
            ({TEST_WORKFLOW: None}, TEST_WORKFLOW),
            ({TEST_WORKFLOW: None, LEG_WORKFLOW: None}, TEST_WORKFLOW),
            ({TEST_WORKFLOW: OWN_TEST_WITH_MATRIX}, TEST_WORKFLOW),
            ({TEST_WORKFLOW: OWN_BARE_WORKFLOW}, TEST_WORKFLOW),
            ({LEG_WORKFLOW: None}, LEG_WORKFLOW),
            ({LEG_WORKFLOW: OWN_BARE_WORKFLOW}, LEG_WORKFLOW),
        ],
        ids=[
            "test-dropped",
            "both-dropped",
            "test-replaced",
            "test-replaced-with-no-matrix",
            "leg-dropped",
            "leg-replaced",
        ],
    )
    def test_a_hook_that_drops_or_replaces_their_workflow_fails_naming_file_and_step(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space: type[ChangesWorkflows],
        step: str,
        changed: dict[str, ManagedFile | None],
        named: str,
    ) -> None:
        space_cls = type("Changed", (space,), {"changed": changed})

        err = sync_error(space_cls, tmp_path, capsys)

        assert f"CI step {step!r} publishes the test results" in err
        assert f"{named} is not the one bake generates" in err

    def test_with_no_report_step_the_hook_may_replace_the_workflow(self, tmp_path: Path) -> None:
        space_cls = type(
            "Changed", (ChangesWorkflows,), {"changed": {TEST_WORKFLOW: OWN_BARE_WORKFLOW}}
        )

        assert _sync(space_cls, tmp_path)[TEST_WORKFLOW].endswith("name: mine\n")

    @pytest.mark.parametrize(
        ("space", "detached"),
        [
            (ScannedChange, (TEST_WORKFLOW,)),
            (ScannedChange, (LEG_WORKFLOW,)),
            (ScannedChange, (TEST_WORKFLOW, LEG_WORKFLOW)),
            (CoveredChange, (LEG_WORKFLOW,)),
        ],
    )
    def test_a_detached_workflow_is_the_repo_s_own_choice(
        self, tmp_path: Path, space: type[ChangesWorkflows], detached: tuple[str, ...]
    ) -> None:
        space_cls = type("Detached", (space,), {"detached": detached})

        files = _sync(space_cls, tmp_path)

        assert {TEST_WORKFLOW, LEG_WORKFLOW} - files.keys() == set(detached)

    def test_a_kind_that_detaches_test_yml_needs_no_leg(self, tmp_path: Path) -> None:
        test = ManagedFile(github_actions.__name__, "test.yml").detach()
        kind = ZervFlowJobs(workflows={TEST_WORKFLOW: test})
        space_cls = type("Detached", (OwnReportStepChange,), {"zerv_flow": kind})

        assert not {TEST_WORKFLOW, LEG_WORKFLOW} & _sync(space_cls, tmp_path).keys()


NOT_BY_HAND = "github.event_name != 'workflow_dispatch'"
DRY_RUN_LABEL = f"${{{{ needs.check-pre-release.outputs.has_label == 'true' && {TRUSTED} }}}}"
PRE_RELEASE_LABEL = (
    f"${{{{ {NOT_BY_HAND} && needs.check-pre-release.outputs.has_label == 'true' && {TRUSTED} }}}}"
)
RELEASE_CANDIDATE = (
    f"${{{{ {NOT_BY_HAND} && needs.check-pre-release.outputs.is_valid == 'true' && {TRUSTED} }}}}"
)
CD_TEST_PYPI_HEAD = f"{UPLOAD_HEAD}{ALLOW_FAIL}"
UPLOAD_WHEN_NEEDS = "        needs: [check-trust, build, check-pre-release]\n"
OLD_PUBLISH_TEXT = "name: publish-python-package\non:\n    workflow_call:\n"


def _without_ci_versioning() -> ZervFlowJobs:
    jobs = copy.deepcopy(ZERV_FLOW_PYTHON_LIB)
    jobs.ci.versioning = ()  # ty: ignore[invalid-assignment]
    return jobs


class BakefileDeploys(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [
            DeployJob("cd", "pypi"),
            DeployJob("cd", "test-pypi", allow_fail=True),
            DeployJob("ci", "test-pypi", allow_fail=True, when="pre-release-label"),
            DeployJob("ci", "pypi", when="release-candidate"),
        ]


class CiDeployOnEveryPr(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "test-pypi"), DeployJob("ci", "pypi", when="release-candidate")]


class NoDeploys(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return []


class BuildsOnEveryCiRun(NoDeploys):
    ci_build = "always"


class BuildsOnEveryCiRunWithDeploys(BakefileDeploys):
    ci_build = "always"


class BuildsOnEveryCiRunWithoutVersioning(BuildsOnEveryCiRun):
    zerv_flow = _without_ci_versioning()


class BuildsWithCiDeploys(BakefileDeploys):
    ci_build = "with-deploys"


class BuildsWithUnknownValue(PicksShippedPythonLib):
    ci_build = "with_cd"  # ty: ignore[invalid-assignment]


class BuildsInCdWithoutCiVersioning(PicksShippedPythonLib):
    zerv_flow = _without_ci_versioning()


class WhenInCd(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi", when="release-candidate")]


class WhenWithoutPreReleaseCheck(PicksCompanyLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "pypi", when="pre-release-label")]


class UnknownWhen(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "pypi", when="nightly")]  # ty: ignore[invalid-argument-type]


class UnknownWorkflow(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("release", "pypi")]  # ty: ignore[invalid-argument-type]


class PicksPythonLibKindWithoutALibrary(SonarQubeSpace, CodecovSpace, PythonSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW_PYTHON_LIB


class DeploysTwiceToOneRegistry(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "pypi", allow_fail=True)]


class PicksRustLib(RustLibSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW


class DeploysToCrates(PicksRustLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "crates")]


class DeploysToCratesAndDryRunsInCi(PicksRustLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "crates"), DeployJob("ci", "crates", dry_run=True)]


class TwoLegsToCrates(DeploysToCrates):
    def _get_build_targets(self) -> list[BuildTarget]:
        return [BuildTarget("ubuntu-latest", "linux"), BuildTarget("macos-latest", "mac")]


class DeploysPypiAndCratesWithoutBuildWorkflow(PythonLibSpace, RustLibSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "crates")]


class BuildsOnEveryCiRunWithoutBuildWorkflow(PicksRustLib):
    ci_build = "always"


class PicksRustPythonLib(PythonLibSpace, RustLibSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW_PYTHON_LIB


class DeploysToPypiAndCrates(PicksRustPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "test-pypi"), DeployJob("cd", "crates")]


class DeploysToCratesAfterPypi(PicksRustPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "crates", after=("pypi",))]


class BuildsOnEveryCiRunAndDeploysToCrates(PicksRustLib):
    ci_build = "always"

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "crates")]


class DryRunsPypiOnLabel(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "pypi", when="pre-release-label", dry_run=True)]


class DryRunsCratesOnLabel(PicksRustLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "crates", when="pre-release-label", dry_run=True)]


class DeploysToAnUppercaseRegistry(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "PyPI")]


def _without_cd_versioning() -> ZervFlowJobs:
    # deploy jobs are added inside _get_zerv_flow_jobs, so the picked flow must lack the job
    jobs = copy.deepcopy(ZERV_FLOW_PYTHON_LIB)
    jobs.cd.versioning = ()  # ty: ignore[invalid-assignment]
    return jobs


class DeploysWithoutVersioning(PicksShippedPythonLib):
    zerv_flow = _without_cd_versioning()


class BringsPlainRegistry(BaseSpace):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        return {**super()._get_registry_jobs(), "plain": RegistryJob({}, dist=None)}


class DeploysPlainWithoutVersioning(BringsPlainRegistry, DeploysWithoutVersioning):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "plain")]


class DeploysCratesWithoutVersioning(BringsPlainRegistry, PicksRustPythonLib):
    zerv_flow = _without_cd_versioning()

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "plain"), DeployJob("cd", "crates")]


class CheckedVersion:
    needs_version: ClassVar[bool] = False
    version_format: ClassVar[Literal["pep440"]] = "pep440"


class BringsChecked(BaseSpace):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        checked = RegistryJob({}, publisher=CheckedVersion, dist=None)
        return {**super()._get_registry_jobs(), "checked": checked}


class DeploysToChecked(BringsChecked, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "checked")]


class DeploysCheckedWithoutVersioning(BringsChecked, BringsPlainRegistry, DeploysWithoutVersioning):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "plain"), DeployJob("cd", "checked")]


class DeploysPlainWithVersioning(BringsPlainRegistry, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "plain"), DeployJob("ci", "plain")]


class NpmVersion:
    needs_version: ClassVar[bool] = True
    version_format: ClassVar[Literal["semver"]] = "semver"


NPM_AUTH = """\
- name: npm-auth
  id: npm-auth
  run: echo "token=x" >> "$GITHUB_OUTPUT"

"""
SETUP_NODE = f"""\
- name: setup-node
  uses: actions/setup-node@{"8" * 40} # v7.0.0

"""
NPM_JOB = RegistryJob(
    {"contents": TokenPermission("write", "upload the release assets")},
    publisher=NpmVersion,
    dist="by-target",
    auth=NPM_AUTH,
    token="${{ steps.npm-auth.outputs.token }}",
    env={"NPM_CONFIG_PROVENANCE": '"true"'},
)


class BringsNpm(BaseSpace):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        return {**super()._get_registry_jobs(), "npm": NPM_JOB}


class DeploysToPypiTestPypiAndNpm(BringsNpm, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "test-pypi"), DeployJob("cd", "npm")]


NOTIFY_STEP = "            - name: notify\n              run: echo done\n"
BEFORE_TEST_PYPI = "\n    deploy-test-pypi:\n"


class DeploysToPypiAndTestPypi(BringsNpm, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "test-pypi")]


class DeploysToPypiAndNpm(BringsNpm, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "npm")]


class DeploysToNpmFirst(BringsNpm, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm"), DeployJob("cd", "test-pypi"), DeployJob("cd", "pypi")]


class DeploysToTestPypiWithOtherSteps(DeploysToPypiTestPypiAndNpm):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        jobs = super()._get_registry_jobs()
        return {**jobs, "test-pypi": replace(jobs["test-pypi"], env={"UV_HTTP_TIMEOUT": "60"})}


class UpgradesFromSharedSteps(BringsNpm, PicksShippedPythonLib):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        jobs = super()._get_registry_jobs()
        return {
            **jobs,
            "npm": replace(jobs["npm"], auth=SETUP_NODE, token=None),
            "test-pypi": replace(jobs["test-pypi"], env={"UV_HTTP_TIMEOUT": "60"}),
        }

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm"), DeployJob("cd", "test-pypi"), DeployJob("cd", "pypi")]


# each has what the generated check has: REGISTRY, a dry run and, in the last one, a pinned action
OWN_DEPLOY_CHECK = """\
runs-on: ubuntu-26.04
env:
    REGISTRY: {registry}
steps:
    - run: bake deploy --registry "$REGISTRY" --dry-run
    - run: bake check-deploy --registry "$REGISTRY"
"""
OWN_CHECK_WITH_CHECKOUT = OWN_DEPLOY_CHECK.replace(
    "steps:\n", "steps:\n    - uses: actions/checkout@v4\n"
)


class DeclaresAnOwnDeployJobFirst(UpgradesFromSharedSteps):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        own = ZervFlowJob("deploy-docs", OWN_DEPLOY_CHECK.format(registry="docs"))
        jobs.cd.deploy_without_env.jobs.insert(0, own)
        return jobs


class UpgradesWithoutTestPypi(UpgradesFromSharedSteps):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm"), DeployJob("cd", "pypi")]


class DeploysToNpm(BringsNpm, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm")]


class BringsCratesInline(BaseSpace):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        return {
            **super()._get_registry_jobs(),
            "my-crates": RegistryJob({}, publisher=CratesPublisher, dist=None),
        }


class DeploysToInlineCrates(BringsCratesInline, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "my-crates")]


class BringsOwnPypi(BaseSpace):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        own = RegistryJob(
            {"id-token": TokenPermission("write", "upload by trusted publishing")},
            env={"UV_PUBLISH_URL": "https://pypi.example.com"},
        )
        return {**super()._get_registry_jobs(), "pypi": own}


class OverridesPypi(BringsOwnPypi, PicksShippedPythonLib): ...


class DeploysTestPypiAfterPypi(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [
            DeployJob("cd", "pypi"),
            DeployJob("cd", "test-pypi", allow_fail=True, after=("pypi",)),
        ]


class DeploysInAChain(BringsPlainRegistry, PicksRustPythonLib):
    deploys: ClassVar[list[DeployJob]] = []

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return self.deploys


class DeploysAfterALaterRegistry(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "test-pypi", after=("pypi",)), DeployJob("cd", "pypi")]


class DeploysToAnUnknownRegistry(PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm")]


class SplitsNpm(NodeLibSpace, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm")]


class SplitsPypiCratesAndNpm(NodeLibSpace, PicksRustPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "pypi"), DeployJob("cd", "crates"), DeployJob("cd", "npm")]


class DryRunsSplitNpm(NodeLibSpace, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("ci", "npm", when="pre-release-label", dry_run=True)]


class DeploysToNpmAndDryRunsInCi(NodeLibSpace, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "npm"), DeployJob("ci", "npm", dry_run=True)]


class TwoLegsToCratesAndNpm(NodeLibSpace, TwoLegsToCrates):
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "crates"), DeployJob("cd", "npm")]


class DeploysToNpmRegistries(NodeLibSpace, PicksShippedPythonLib):
    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [
            DeployJob("cd", "local-npm"),
            DeployJob("cd", "npm"),
            DeployJob("ci", "local-npm"),
            DeployJob("ci", "npm", when="release-candidate"),
        ]


class DeploysPypiFromOneJob(PicksShippedPythonLib):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        jobs = super()._get_registry_jobs()
        return {**jobs, "pypi": replace(jobs["pypi"], publish_step=None)}


class DeploysPypiWithAuthAndEnv(PicksShippedPythonLib):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        jobs = super()._get_registry_jobs()
        pypi = replace(jobs["pypi"], auth=NPM_AUTH, env={"UV_HTTP_TIMEOUT": '"60"'})
        return {**jobs, "pypi": pypi}


class TwoLinePublisher(PyPIPublisher):
    @property
    def publish_command(self) -> str:
        return "uv publish --dry-run\nuv publish"


class DeploysWithOwnPublishCommand(PicksShippedPythonLib):
    def get_publisher(self, registry: str) -> Publisher:
        return TwoLinePublisher(registry)


class NoCommandPublisher(Publisher):
    valid_registries = ("pypi", "test-pypi")
    _upload_command = PyPIPublisher._upload_command
    _token_env = PyPIPublisher._token_env
    _is_already_exists_error = PyPIPublisher._is_already_exists_error
    _is_auth_failure = PyPIPublisher._is_auth_failure


class DeploysWithoutPublishCommand(PicksShippedPythonLib):
    def get_publisher(self, registry: str) -> Publisher:
        return NoCommandPublisher(registry)


class SplitsWithoutALibrary(PythonSpace, ManagedFlow):
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        split = RegistryJob({}, publisher=CheckedVersion, publish_step="upload")
        return {**super()._get_registry_jobs(), "checked": split}

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "checked")]


class DeploysWithOwnStep(PicksShippedPythonLib):
    own_step: ClassVar[Step] = Step(lambda: None)

    def _get_deploy_steps(self, **options) -> Steps[Step]:
        return super()._get_deploy_steps(**options).add({"announce": self.own_step})


class DeploysWithOwnPreStep(DeploysWithOwnStep):
    own_step = Step(lambda: None, at="pre-deploy")


class DeploysWithOwnPostStep(DeploysWithOwnStep):
    own_step = Step(lambda: None, at="post-deploy")


class DeploysWithOwnStepInTwoTiers(DeploysWithOwnStep):
    own_step = Step(lambda: None, tier=("deploy", "post-deploy"))


class DeploysWithOwnStepFromOneJob(DeploysWithOwnStep, DeploysPypiFromOneJob): ...


class ReplacesPublishStep(PicksShippedPythonLib):
    def _get_deploy_steps(self, **options) -> Steps[Step]:
        return super()._get_deploy_steps(**options).replace("uv-publish", run=lambda: None)


class RemovesPublishStep(PicksShippedPythonLib):
    def _get_deploy_steps(self, **options) -> Steps[Step]:
        return super()._get_deploy_steps(**options).remove("uv-publish")


class OwnUploadPublisher(PyPIPublisher):
    def _upload_command(self, *, check: bool) -> str:
        return f"{super()._upload_command(check=check)} --no-attestations"


class OverridesUploadCommand(PicksShippedPythonLib):
    def get_publisher(self, registry: str) -> Publisher:
        return OwnUploadPublisher(registry)


class OwnPhasesPublisher(NpmPublisher):
    def publish_phases(self, *args, **kwargs) -> PhaseReport:
        return super().publish_phases(*args, **kwargs)


class OverridesPublishPhases(SplitsNpm):
    def get_publisher(self, registry: str) -> Publisher:
        return (
            OwnPhasesPublisher(registry) if registry == "npm" else super().get_publisher(registry)
        )


class OwnWaitPublisher(NpmPublisher):
    def wait_until_served(self, *args, **kwargs) -> None:
        super().wait_until_served(*args, **kwargs)


class OverridesTheNpmWait(SplitsNpm):
    def get_publisher(self, registry: str) -> Publisher:
        return OwnWaitPublisher(registry) if registry == "npm" else super().get_publisher(registry)


class AddsDeployContext(PicksShippedPythonLib):
    context_phases: ClassVar[tuple[str, ...]] = ()

    def _get_deploy_steps(self, **options) -> Steps[Step]:
        steps = super()._get_deploy_steps(**options)
        return steps.add_context("signing", nullcontext, phases=self.context_phases)


class AddsPreDeployContext(AddsDeployContext):
    context_phases = ("pre-deploy",)


class RenamesPublishHelp(PicksShippedPythonLib):
    def _get_deploy_steps(self, **options) -> Steps[Step]:
        return super()._get_deploy_steps(**options).replace("uv-publish", help="Upload")


class SplitsPypiWith(PicksShippedPythonLib):
    changes: ClassVar[dict] = {}

    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        jobs = super()._get_registry_jobs()
        return {**jobs, "pypi": replace(jobs["pypi"], **self.changes)}


class DeploysPypiWithToken(SplitsPypiWith):
    changes: ClassVar[dict] = {"token": "${{ secrets.PYPI_TOKEN }}"}


class SplitsWithoutDist(SplitsPypiWith):
    changes: ClassVar[dict] = {"dist": None}


class SplitsWithoutPublisher(SplitsPypiWith):
    changes: ClassVar[dict] = {"publisher": None}


def _local_npm_deploy(head: str) -> str:
    return f"""\
    deploy-local-npm:
        name: deploy-local-npm
{head}        runs-on: ubuntu-26.04
        timeout-minutes: 15
        permissions:
            contents: read
        env:
            REGISTRY: local-npm
            VERSION: {SEMVER_VERSION}
        defaults:
            run:
                shell: bash
        steps:
            - name: checkout
              uses: actions/checkout@{CHECKOUT_PIN}
              with:
                  persist-credentials: true # the deploy may use git on origin

            - name: setup-mise
              uses: jdx/mise-action@{MISE_PIN}
              with:
                  cache: false # no cache beside a token that may hold contents: write

            - name: install-dependencies
              run: uv sync --all-extras --all-groups --frozen

            - name: setup-path
              run: echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"

{_download_steps(BUILD_ARTIFACT_IDS, "artifacts")}
            - name: deploy
              run: bake deploy --registry "$REGISTRY" --version "$VERSION"

            - name: check-deploy
              run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"
"""


class TwoLegsToPypi(BakefileDeploys):
    def _get_build_targets(self) -> list[BuildTarget]:
        return [BuildTarget("ubuntu-latest", "linux"), BuildTarget("macos-latest", "mac")]


class TwoLegsToNpm(DeploysToNpm):
    def _get_build_targets(self) -> list[BuildTarget]:
        return [BuildTarget("ubuntu-latest", "linux"), BuildTarget("macos-latest", "mac")]


posix_only = pytest.mark.skipif(sys.platform == "win32", reason="these jobs run on Ubuntu")


def _stem(file: str) -> str:
    return Path(file).stem


def _ids(legs: list[str]) -> str:
    return ",".join(str(number) for number, _ in enumerate(legs, 1))


def _sync_deploy_job(space: type[BaseSpace], tmp_path: Path) -> dict:
    jobs = yaml.safe_load(_sync(space, tmp_path)[CD])["jobs"]
    return next(job for name, job in jobs.items() if name.startswith("deploy-"))


def _pins_of(text: str, job: str, action: str) -> list[str]:
    steps = yaml.safe_load(text)["jobs"][job]["steps"]
    uses = [step["uses"].partition("@") for step in steps if "uses" in step]
    return [ref for name, _, ref in uses if name == action]


def _write_shared_steps(project: Path, text: str, **blocks: str) -> None:
    (project / CD).parent.mkdir(parents=True)
    (project / CD).write_text(text)
    digest = hashlib.sha256(text.encode()).hexdigest()
    lock = re.sub(r"sha256:\w+", f"sha256:{digest}", SHARED_STEPS_LOCK.read_text())
    lines = (f"editable.{name} = {json.dumps(content)}\n" for name, content in blocks.items())
    (project / "bake.lock").write_text(lock + "".join(lines))


def _own_job(name: str, body: str) -> str:
    return f"    {name}:\n{indent(body, ' ' * 8)}"


def _without_jobs(text: str, registry: str) -> str:
    jobs = re.split(r"^(?=    \S)", text, flags=re.MULTILINE)
    names = (f"    deploy-{registry}:", f"    check-deploy-{registry}:")
    return "".join(job for job in jobs if not job.startswith(names))


def _write_shared_steps_with(project: Path, section: str, job: str) -> None:
    before, banner, after = SHARED_STEPS_CD.read_text().partition(f"    # {section}\n")
    own_jobs = after.replace(MORE_JOBS, f"{MORE_JOBS}{job}", 1)
    block = {"Versioning": "versioning", "Checks": "checks"}.get(section, "deploy_without_env")
    _write_shared_steps(project, f"{before}{banner}{own_jobs}", **{block: job})


def _assert_shared_edits_arrived(text: str) -> None:
    shipped_download = _pins_of(text, "deploy-pypi", "actions/download-artifact")
    for job in ("check-deploy-pypi", "check-deploy-test-pypi"):
        assert _pins_of(text, job, "actions/checkout") == ["a" * 40, "c" * 40]
        assert _pins_of(text, job, "actions/download-artifact") == shipped_download
    assert _pins_of(text, "deploy-npm", "actions/checkout") == ["b" * 40]
    assert _pins_of(text, "deploy-npm", "actions/download-artifact") == ["d" * 40]
    assert _pins_of(text, "deploy-npm", "actions/setup-node") == ["e" * 40]
    steps = yaml.safe_load(text)["jobs"]["deploy-npm"]["steps"]
    assert [step["name"] for step in steps].count("notify") == 1
    assert steps[-1]["name"] == "notify"


def _run_check_dist(
    job: dict, tmp_path: Path, *, ids: str, downloaded: list[str]
) -> subprocess.CompletedProcess[str]:
    steps = {step["name"]: step for step in job["steps"]}

    def local(path: str) -> Path:
        return tmp_path / path.replace("${{ runner.temp }}", "runner-temp")

    target = local(steps["download-dist"]["with"]["path"])
    for leg in downloaded:
        # as download-artifact does: one artifact goes in the path itself, more in a folder each
        folder = target if len(downloaded) == 1 else target / f"dist-{leg}"
        folder.mkdir(parents=True)
        (folder / f"lib-{leg}.whl").touch()
    check = steps["check-dist"]
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", check["run"]],
        cwd=tmp_path,
        env={
            "PATH": os.environ["PATH"],
            "ARTIFACT_IDS": ids,
            "DOWNLOADED": str(local(check["env"]["DOWNLOADED"])),
        },
        capture_output=True,
        text=True,
        check=False,
    )


class TestDeployJobs:
    def test_local_npm_deploys_from_cd_after_the_build(self, tmp_path: Path) -> None:
        files = _sync(DeploysToNpmRegistries, tmp_path)

        assert (
            f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n{_local_npm_deploy(DEPLOY_HEAD)}\n    deploy-npm:\n"
        ) in files[CD]

    def test_ci_rehearses_on_local_npm_and_uploads_a_release_candidate_to_npm(
        self, tmp_path: Path
    ) -> None:
        files = _sync(DeploysToNpmRegistries, tmp_path)
        local_npm_head = f"{DEPLOY_NEEDS}        if: ${{{{ {NOT_BY_HAND} && {TRUSTED} }}}}\n"
        npm_head = f"{UPLOAD_WHEN_NEEDS}        if: {RELEASE_CANDIDATE}\n"

        assert (
            f"{_local_npm_deploy(local_npm_head)}\n"
            f"    deploy-npm:\n        name: deploy-npm\n{npm_head}"
        ) in files[CI]

    def test_bakefile_s_list_builds_once_per_workflow_and_deploys_in_parallel(
        self, tmp_path: Path
    ) -> None:
        files = _sync(BakefileDeploys, tmp_path)

        assert files[CD].endswith(
            f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n"
            f"{_rendered_deploy('pypi')}\n"
            f"{_rendered_deploy('test-pypi', CD_TEST_PYPI_HEAD)}"
            f"\n{MORE_JOBS}"
        )
        test_pypi_head = f"{UPLOAD_WHEN_NEEDS}        if: {PRE_RELEASE_LABEL}\n{ALLOW_FAIL}"
        pypi_head = f"{UPLOAD_WHEN_NEEDS}        if: {RELEASE_CANDIDATE}\n"
        assert files[CI].endswith(
            f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n"
            f"{_rendered_deploy('test-pypi', test_pypi_head)}\n"
            f"{_rendered_deploy('pypi', pypi_head)}"
            f"\n{MORE_JOBS}"
        )

    @pytest.mark.parametrize(
        "bakebook",
        [BakefileDeploys, CiDeployOnEveryPr, DeploysToNpmRegistries],
    )
    def test_no_ci_job_tags_or_uploads_on_a_manual_run(
        self, bakebook: type[BaseSpace], tmp_path: Path
    ) -> None:
        ci = yaml.safe_load(_sync(bakebook, tmp_path)[CI])

        assert "workflow_dispatch" in ci[True]
        writes = {
            name: job
            for name, job in ci["jobs"].items()
            if name.startswith(("tag-", "deploy-", "check-deploy-"))
            or "write" in job.get("permissions", {}).values()
        }
        # its rights reach Codecov and SonarQube alone, and they report a manual run too
        writes.pop("test", None)
        assert "tag-pre-release" in writes
        for name in [name for name in writes if name.startswith("check-deploy-")]:
            uploaded = f"needs.{name.removeprefix('check-')}.outputs.uploaded == 'true'"
            assert uploaded in writes.pop(name)["if"]
        assert all(NOT_BY_HAND in job.get("if", "") for job in writes.values()), writes

    def test_every_label_check_reads_no_labels_without_a_pull_request(self, tmp_path: Path) -> None:
        ci = yaml.safe_load(_sync(GatedCiDeploys, tmp_path)[CI])

        checks = [
            job for job in ci["jobs"].values() if "shared-check-pr-label" in job.get("uses", "")
        ]
        assert len(checks) == 3
        for job in checks:
            assert job["with"]["labels"] == "${{ !github.event.pull_request && '[]' || '' }}"

    def test_a_ci_deploy_job_with_no_when_builds_on_every_pull_request(
        self, tmp_path: Path
    ) -> None:
        text = _sync(CiDeployOnEveryPr, tmp_path)[CI]

        assert f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n" in text

    def test_no_deploy_job_means_no_build_job(self, tmp_path: Path) -> None:
        files = _sync(NoDeploys, tmp_path)

        assert files[CD].endswith(SHIPPED_TEST_AND_LINT)
        assert BUILD_WORKFLOW in files

    def test_a_ci_build_set_to_with_deploys_runs_only_under_its_deploys_when(
        self, tmp_path: Path
    ) -> None:
        text = _sync(BuildsWithCiDeploys, tmp_path)[CI]

        assert (
            "    build:\n"
            "        needs: [zerv-versioning, check-pre-release]\n"
            "        if: ${{ needs.check-pre-release.outputs.has_label == 'true' || "
            "needs.check-pre-release.outputs.is_valid == 'true' }}\n"
            "        uses: $/.github/workflows/build.yml\n"
        ) in text

    def test_ci_with_no_versioning_job_syncs_without_the_build_cd_has(self, tmp_path: Path) -> None:
        files = _sync(BuildsInCdWithoutCiVersioning, tmp_path)

        assert "\n    build:\n" in files[CD]
        assert "\n    build:\n" not in files[CI]

    def test_an_always_on_ci_build_renders_with_no_deploy_job(self, tmp_path: Path) -> None:
        files = _sync(BuildsOnEveryCiRun, tmp_path)

        assert files[CI].endswith(f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n{MORE_JOBS}")
        assert files[CD].endswith(SHIPPED_TEST_AND_LINT)

    def test_an_always_on_ci_build_is_not_gated_by_its_deploys_when(self, tmp_path: Path) -> None:
        files = _sync(BuildsOnEveryCiRunWithDeploys, tmp_path / "always")

        assert f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n" in files[CI]
        assert files[CD] == _sync(BakefileDeploys, tmp_path / "default")[CD]

    def test_an_always_on_ci_build_with_no_versioning_job_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        error = sync_error(BuildsOnEveryCiRunWithoutVersioning, tmp_path, capsys)

        assert (
            "ci_build: ci builds or passes a version but declares no job 'zerv-versioning'" in error
        )

    def test_an_always_on_ci_build_in_a_kind_without_build_yml_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        error = sync_error(BuildsOnEveryCiRunWithoutBuildWorkflow, tmp_path, capsys)

        assert "ci_build: 'always' renders the build job" in error
        assert "the picked zerv_flow has no .github/workflows/build.yml" in error

    def test_an_unknown_ci_build_value_fails_naming_the_ones_allowed(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        error = sync_error(BuildsWithUnknownValue, tmp_path, capsys)

        assert "ci_build is 'with_cd'; give one of ['with-cd', 'with-deploys', 'always']" in error

    @pytest.mark.parametrize(
        ("space_cls", "workflow", "way_out"),
        [
            (BakefileDeploys, CD, "(delete the written job)"),
            (CiDeployOnEveryPr, CI, "(delete the written job)"),
            (
                BuildsOnEveryCiRun,
                CI,
                '(delete the written job, or set `ci_build = "with-deploys"`)',
            ),
        ],
    )
    def test_a_written_build_job_beside_the_generated_one_fails_with_the_way_out(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        space_cls: type[BaseSpace],
        workflow: str,
        way_out: str,
    ) -> None:
        _sync(space_cls, tmp_path)
        path = tmp_path / workflow
        path.write_text(path.read_text() + "    build:\n        uses: a.yml\n")

        capsys.readouterr()

        err = sync_error(space_cls, tmp_path, capsys, records_edits=True)

        assert "job 'build' is written in the editable block" in err
        assert way_out in err

    def test_a_kind_without_build_yml_skips_the_deploys_that_upload_what_bake_build_makes(
        self, tmp_path: Path
    ) -> None:
        text = _sync(DeploysPypiAndCratesWithoutBuildWorkflow, tmp_path)[CD]

        assert "deploy-pypi" not in text
        assert "    deploy-crates:\n" in text

    def test_only_a_library_deploys_by_default(self, tmp_path: Path) -> None:
        files = _sync(PicksPythonLibKindWithoutALibrary, tmp_path)

        assert files[CD].endswith(SHIPPED_TEST_AND_LINT)

    def test_a_deploy_job_s_runner_timeout_and_own_steps_are_editable(self, tmp_path: Path) -> None:
        _sync(BakefileDeploys, tmp_path)
        workflow = tmp_path / CD
        own_step = "            - name: notify\n              run: echo done\n"
        before, text = workflow.read_text().split("    deploy-pypi:\n")
        text = text.replace("runs-on: ubuntu-26.04\n", "runs-on: macos-latest\n", 1)
        text = text.replace("timeout-minutes: 15\n", "timeout-minutes: 30\n", 1)
        check_run = (
            '              run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"\n'
        )
        text = text.replace(check_run, f"{check_run}{own_step}", 1)
        workflow.write_text(f"{before}    deploy-pypi:\n{text}")

        text = _sync(BakefileDeploys, tmp_path)[CD]

        assert "runs-on: macos-latest\n" in text
        assert "timeout-minutes: 30\n" in text
        assert own_step in text
        assert _lock(tmp_path, CD)["editable"] == {
            "deploy_pypi_runs_on": "macos-latest",
            "deploy_pypi_timeout": "30",
            "check_deploy_pypi_steps": own_step,
        }

    @posix_only
    @pytest.mark.parametrize(
        ("space", "dist", "files"),
        [
            (BakefileDeploys, "merged", {"lib-default.whl"}),
            (DeploysToNpm, "by-target", {"dist-default/lib-default.whl"}),
            (TwoLegsToPypi, "merged", {"lib-linux.whl", "lib-mac.whl"}),
            (
                TwoLegsToNpm,
                "by-target",
                {"dist-linux/lib-linux.whl", "dist-mac/lib-mac.whl"},
            ),
        ],
    )
    def test_a_deploy_job_puts_what_every_leg_built_in_its_dist_download_dir(
        self, space: type[BaseSpace], dist: DistDownload, files: set[str], tmp_path: Path
    ) -> None:
        job = _sync_deploy_job(space, tmp_path)
        legs = sorted(name.removeprefix("lib-") for name in map(_stem, files))

        result = _run_check_dist(job, tmp_path, ids=_ids(legs), downloaded=legs)

        assert result.returncode == 0, result.stdout + result.stderr
        folder = tmp_path / DIST_DOWNLOAD_DIRS[dist]
        assert {p.relative_to(folder).as_posix() for p in folder.rglob("*.whl")} == files

    @posix_only
    @pytest.mark.parametrize(
        ("space", "ids", "downloaded"),
        [
            pytest.param(TwoLegsToPypi, "1,2", ["linux"], id="one-of-two-replaced"),
            pytest.param(TwoLegsToNpm, "1,2", ["linux"], id="one-of-two-replaced-by-target"),
            pytest.param(TwoLegsToPypi, "1,", ["linux"], id="a-leg-gave-no-id"),
            pytest.param(BakefileDeploys, "", ["default"], id="build-gave-no-id"),
        ],
    )
    def test_a_deploy_job_fails_before_the_deploy_when_an_artifact_is_missing(
        self, space: type[BaseSpace], ids: str, downloaded: list[str], tmp_path: Path
    ) -> None:
        job = _sync_deploy_job(space, tmp_path)

        result = _run_check_dist(job, tmp_path, ids=ids, downloaded=downloaded)

        assert result.returncode == 1
        assert "::error::legs: " in result.stdout
        names = [step["name"] for step in job["steps"]]
        deploy = "publish" if "publish" in names else "deploy"
        assert names.index("check-dist") < names.index(deploy)

    def test_a_space_brings_a_registry_s_deploy_job_through_the_hook(self, tmp_path: Path) -> None:
        text = _sync(DeploysToNpm, tmp_path)[CD]

        assert (
            "    deploy-npm:\n"
            "        name: deploy-npm\n"
            "        needs: [check-trust, build, zerv-versioning]\n"
            f"{TRUSTED_IF}"
            "        runs-on: ubuntu-26.04\n"
            "        timeout-minutes: 15\n"
            "        permissions:\n"
            "            contents: write # upload the release assets\n"
            "        env:\n"
            "            REGISTRY: npm\n"
            "            VERSION: ${{ fromJson(needs.zerv-versioning.outputs.versions).semver }}\n"
        ) in text
        assert (
            "                  fi\n"
            "\n"
            "            - name: npm-auth\n"
            "              id: npm-auth\n"
            '              run: echo "token=x" >> "$GITHUB_OUTPUT"\n'
            "\n"
            "            - name: deploy\n"
            "              env:\n"
            '                  NPM_CONFIG_PROVENANCE: "true"\n'
            "                  BAKE_PUBLISH_TOKEN: ${{ steps.npm-auth.outputs.token }}\n"
            '              run: bake deploy --registry "$REGISTRY" --version "$VERSION"\n'
            "\n"
            "            - name: check-deploy\n"
            "              env:\n"
            '                  NPM_CONFIG_PROVENANCE: "true"\n'
            '              run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"\n'
        ) in text
        assert text.count("BAKE_PUBLISH_TOKEN") == 1
        assert "merge-multiple" not in text

    def test_the_version_comes_from_the_registry_s_publisher(self, tmp_path: Path) -> None:
        text = _sync(DeploysToInlineCrates, tmp_path)[CD]

        assert (
            "        needs: [check-trust, zerv-versioning]\n"
            f"{TRUSTED_IF}"
            "        runs-on: ubuntu-26.04\n"
            "        timeout-minutes: 15\n"
            "        permissions:\n"
            "            contents: read\n"
            "        env:\n"
            "            REGISTRY: my-crates\n"
            "            VERSION: ${{ fromJson(needs.zerv-versioning.outputs.versions).semver }}\n"
        ) in text
        assert 'run: bake deploy --registry "$REGISTRY" --version "$VERSION"\n' in text
        assert 'run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"\n' in text
        assert "download-dist" not in text

    def test_a_space_earlier_in_the_mro_overrides_a_registry_another_brings(
        self, tmp_path: Path
    ) -> None:
        text = _sync(OverridesPypi, tmp_path)[CD]

        assert (
            "            - name: deploy\n"
            "              env:\n"
            "                  UV_PUBLISH_URL: https://pypi.example.com\n"
            '              run: bake deploy --registry "$REGISTRY"\n'
            "\n"
            "            - name: check-deploy\n"
            "              env:\n"
            "                  UV_PUBLISH_URL: https://pypi.example.com\n"
            '              run: bake check-deploy --registry "$REGISTRY"\n'
        ) in text
        assert "zerv-versioning).pep440" not in text.split("    deploy-pypi:\n")[1]

    def test_a_deploy_job_runs_after_the_registries_it_names(self, tmp_path: Path) -> None:
        text = _sync(DeploysTestPypiAfterPypi, tmp_path)[CD]

        assert f"    deploy-pypi:\n        name: deploy-pypi\n{UPLOAD_HEAD}" in text
        assert (
            "    deploy-test-pypi:\n"
            "        name: deploy-test-pypi\n"
            "        needs: [check-trust, build, check-deploy-pypi]\n"
        ) in text

    def test_after_naming_a_registry_not_deployed_earlier_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysAfterALaterRegistry, tmp_path, capsys)

        assert "registry='test-pypi'" in err
        assert "after names 'pypi', which cd does not deploy before it" in err

    def test_a_registry_no_space_brings_fails_listing_the_known_ones(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysToAnUnknownRegistry, tmp_path, capsys)

        assert "registry 'npm'" in err
        assert "['pypi', 'test-pypi']" in err
        assert "_get_registry_jobs()" in err

    def test_when_in_cd_fails_naming_check_pre_release(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(WhenInCd, tmp_path, capsys)

        assert "reads the outputs of job 'check-pre-release'" in err

    def test_when_without_a_pre_release_check_in_ci_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(WhenWithoutPreReleaseCheck, tmp_path, capsys)

        assert "reads the outputs of job 'check-pre-release'" in err

    def test_an_unknown_when_fails_listing_the_conditions(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(UnknownWhen, tmp_path, capsys)

        assert "when is 'nightly'; give one of ['pre-release-label', 'release-candidate']" in err

    def test_two_deploy_jobs_to_one_registry_in_a_workflow_fail(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysTwiceToOneRegistry, tmp_path, capsys)

        assert "cd deploys to 'pypi' twice" in err

    def test_a_crates_only_repo_deploys_with_the_build_workflow_its_kind_lacks(
        self, tmp_path: Path
    ) -> None:
        files = _sync(DeploysToCrates, tmp_path)

        install = (
            "            - name: install-dependencies\n"
            "              run: uv sync --all-extras --all-groups --frozen\n\n"
        )
        check = CHECK_DEPLOY_STEPS.replace(install, "")
        crates = _rendered_deploy("crates", check=check)
        assert files[CD].endswith(f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n{crates}\n{MORE_JOBS}")
        assert "    build:\n" in files[BUILD_WORKFLOW]
        assert ".github/workflows/deploy-crates.yml" not in files

    def test_pypi_and_crates_in_one_workflow_share_one_build(self, tmp_path: Path) -> None:
        files = _sync(DeploysToPypiAndCrates, tmp_path)

        assert files[CD].endswith(
            f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n"
            f"{_rendered_deploy('pypi')}\n"
            f"{_rendered_deploy('test-pypi')}\n"
            f"{_rendered_deploy('crates')}\n{MORE_JOBS}"
        )

    def test_a_crates_deploy_with_after_needs_the_earlier_deploy(self, tmp_path: Path) -> None:
        text = _sync(DeploysToCratesAfterPypi, tmp_path)[CD]

        assert (
            "    deploy-crates:\n"
            "        name: deploy-crates\n"
            "        needs: [check-trust, build, check-deploy-pypi]\n"
        ) in text

    def test_an_always_on_ci_build_needs_no_build_kind_when_crates_deploys(
        self, tmp_path: Path
    ) -> None:
        text = _sync(BuildsOnEveryCiRunAndDeploysToCrates, tmp_path)[CI]

        assert f"\n{DEPLOY_BANNER}{SHIPPED_BUILD}\n    deploy-crates:\n" in text

    def test_a_raised_pin_stays_with_its_registry_in_another_deploy_order(
        self, tmp_path: Path
    ) -> None:
        workflow = tmp_path / CD
        before, npm = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD].split("    deploy-npm:\n")
        workflow.write_text(f"{before}    deploy-npm:\n{npm.replace(CHECKOUT_PIN, RAISED_PIN)}")
        _sync(DeploysToPypiTestPypiAndNpm, tmp_path)

        text = _sync(DeploysToNpmFirst, tmp_path)[CD]

        shipped = CHECKOUT_PIN.split(" ")[0]
        assert _pins_of(text, "deploy-npm", "actions/checkout") == [RAISED_SHA]
        assert _pins_of(text, "check-deploy-pypi", "actions/checkout") == [shipped]
        assert _pins_of(text, "check-deploy-test-pypi", "actions/checkout") == [shipped]

    def test_a_raised_pin_stays_in_a_deploy_job_whose_steps_change(self, tmp_path: Path) -> None:
        workflow = tmp_path / CD
        text = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD]
        before, npm = text.split("    deploy-npm:\n")
        workflow.write_text(f"{before.replace(CHECKOUT_PIN, RAISED_PIN)}    deploy-npm:\n{npm}")
        _sync(DeploysToPypiTestPypiAndNpm, tmp_path)

        text = _sync(DeploysToTestPypiWithOtherSteps, tmp_path)[CD]

        shipped = CHECKOUT_PIN.split(" ")[0]
        assert _pins_of(text, "check-deploy-pypi", "actions/checkout") == [RAISED_SHA]
        assert _pins_of(text, "check-deploy-test-pypi", "actions/checkout") == [RAISED_SHA]
        assert _pins_of(text, "deploy-npm", "actions/checkout") == [shipped]

    @pytest.mark.parametrize("without", [DeploysToPypiAndTestPypi, DeploysToPypiAndNpm])
    @pytest.mark.parametrize(
        "edits",
        [
            [(CHECKOUT_PIN, RAISED_PIN)],
            [("timeout-minutes: 15\n", "timeout-minutes: 20\n")],
            [(CHECKOUT_PIN, RAISED_PIN), (BEFORE_TEST_PYPI, f"{NOTIFY_STEP}{BEFORE_TEST_PYPI}")],
        ],
        ids=["raised_pins", "timeouts", "raised_pins_and_a_step"],
    )
    def test_a_registry_removed_beside_an_unlocked_edit_stops_sync_until_the_edit_is_locked(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        without: type[BaseSpace],
        edits: list[tuple[str, str]],
    ) -> None:
        edited = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD]
        for old, new in edits:
            assert old in edited
            edited = edited.replace(old, new)
        (tmp_path / CD).write_text(edited)

        err = sync_error(without, tmp_path, capsys)

        removed = "npm" if without is DeploysToPypiAndTestPypi else "test-pypi"
        assert f"deploy_{removed.replace('-', '_')}_runs_on" in err
        assert "put back what you removed in bakefile.py, run `bake mc lock`" in err

        with in_project(tmp_path):
            DeploysToPypiTestPypiAndNpm().managed_content_lock()
        assert _sync(without, tmp_path)[CD] == _without_jobs(edited, removed)

    def test_force_removes_a_registry_and_keeps_only_the_locked_edits(self, tmp_path: Path) -> None:
        text = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD]
        locked = text.replace(CHECKOUT_PIN, RAISED_PIN)
        (tmp_path / CD).write_text(locked)
        _sync(DeploysToPypiTestPypiAndNpm, tmp_path)
        (tmp_path / CD).write_text(locked.replace("timeout-minutes: 15\n", "timeout-minutes: 20\n"))

        with in_project(tmp_path):
            DeploysToPypiAndTestPypi().managed_content_sync(force=True)

        assert (tmp_path / CD).read_text() == _without_jobs(locked, "npm")

    def test_a_removed_registry_takes_its_locked_raised_pin_with_a_note(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        text = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD]
        before, npm = text.split("    deploy-npm:\n")
        raised = f"{before}    deploy-npm:\n{npm.replace(CHECKOUT_PIN, RAISED_PIN)}"
        (tmp_path / CD).write_text(raised)
        _sync(DeploysToPypiTestPypiAndNpm, tmp_path)
        capsys.readouterr()

        assert _sync(DeploysToPypiAndTestPypi, tmp_path)[CD] == _without_jobs(text, "npm")

        err = " ".join(capsys.readouterr().err.split())
        assert (
            "editable block 'pin_deploy_npm_actions_checkout' is no longer in the template, its "
            f"content is dropped; move it if you need it: {RAISED_PIN}"
        ) in err

    @pytest.mark.parametrize(
        "own",
        [
            NOTIFY_STEP,
            "            # the release notes follow by hand\n",
            "    # a comment at the depth of a job\n",
        ],
        ids=["step", "comment", "shallow_comment"],
    )
    def test_own_text_in_a_steps_block_syncs_beside_a_raised_pin(
        self, tmp_path: Path, own: str
    ) -> None:
        text = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD]
        edited = text.replace(CHECKOUT_PIN, RAISED_PIN).replace(
            BEFORE_TEST_PYPI, f"{own}{BEFORE_TEST_PYPI}"
        )
        assert own in edited
        (tmp_path / CD).write_text(edited)

        assert _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD] == edited
        assert _lock(tmp_path, CD)["editable"]["check_deploy_pypi_steps"] == own

        edited = edited.replace(own, f"{own}{own}")
        (tmp_path / CD).write_text(edited)
        assert _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD] == edited

    def test_an_upgrade_from_shared_steps_keeps_every_raised_pin_and_own_step(
        self, tmp_path: Path
    ) -> None:
        _write_shared_steps(tmp_path, SHARED_STEPS_CD.read_text())

        text = _sync(UpgradesFromSharedSteps, tmp_path)[CD]

        _assert_shared_edits_arrived(text)
        assert _sync(UpgradesFromSharedSteps, tmp_path)[CD] == text

    @pytest.mark.parametrize(
        ("section", "name", "body"),
        [
            ("Versioning", "deploy-docs", OWN_DEPLOY_CHECK.format(registry="docs")),
            ("Checks", "smoke-pypi", OWN_DEPLOY_CHECK.format(registry="pypi")),
            ("Checks", "smoke-ghcr", OWN_CHECK_WITH_CHECKOUT.format(registry="ghcr.io")),
        ],
    )
    def test_an_own_job_that_checks_a_deploy_moves_no_edit_of_a_generated_one(
        self, tmp_path: Path, section: str, name: str, body: str
    ) -> None:
        job = _own_job(name, body)
        _write_shared_steps_with(tmp_path, section, job)

        text = _sync(UpgradesFromSharedSteps, tmp_path)[CD]

        assert job in text
        _assert_shared_edits_arrived(text)

    def test_a_forced_sync_drops_an_own_job_added_since_the_lock_and_moves_no_other_edit(
        self, tmp_path: Path
    ) -> None:
        locked = _own_job("smoke", "runs-on: ubuntu-26.04\nsteps:\n    - run: echo smoke\n")
        _write_shared_steps_with(tmp_path, "Checks", locked)
        added = _own_job("smoke-pypi", OWN_DEPLOY_CHECK.format(registry="pypi"))
        workflow = tmp_path / CD
        workflow.write_text(workflow.read_text().replace(locked, locked + added))

        with in_project(tmp_path):
            UpgradesFromSharedSteps().managed_content_sync(force=True)

        text = workflow.read_text()
        assert locked in text
        assert added not in text
        _assert_shared_edits_arrived(text)

    @pytest.mark.parametrize("name", ["deploy-docs", "check-deploy-docs"])
    def test_a_forced_sync_moves_no_edit_past_a_new_own_job_named_like_a_generated_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
    ) -> None:
        _write_shared_steps(tmp_path, SHARED_STEPS_CD.read_text())
        added = _own_job(name, OWN_DEPLOY_CHECK.format(registry="docs"))
        workflow = tmp_path / CD
        workflow.write_text(workflow.read_text().replace("    build:\n", f"{added}\n    build:\n"))

        with in_project(tmp_path):
            UpgradesFromSharedSteps().managed_content_sync(force=True)

        jobs = yaml.safe_load(workflow.read_text())["jobs"]
        steps = {job: [step["name"] for step in jobs[job].get("steps", [])] for job in jobs}
        assert [job for job in steps if "notify" in steps[job]] in ([], ["deploy-npm"])
        err = " ".join(capsys.readouterr().err.split())
        for block in ("deploy_steps", "deploy_steps_2", "pin_deploy_actions_checkout"):
            assert f"editable block '{block}' is no longer in the template, its content" in err

    def test_a_forced_sync_says_which_job_a_misplaced_step_was_in(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        text = _without_jobs(SHARED_STEPS_CD.read_text(), "test-pypi")
        _write_shared_steps(tmp_path, text)
        added = _own_job("check-deploy-test-pypi", OWN_DEPLOY_CHECK.format(registry="test-pypi"))
        (tmp_path / CD).write_text(text.replace("    build:\n", f"{added}\n    build:\n"))

        with in_project(tmp_path):
            UpgradesFromSharedSteps().managed_content_sync(force=True)

        err = " ".join(capsys.readouterr().err.split())
        assert (
            "editable block 'deploy_steps' moved to 'check_deploy_test_pypi_steps', its content "
            "kept there "
            "(the file had it in jobs.check-deploy-pypi.steps)"
        ) in err

    def test_a_forced_sync_says_which_job_lost_an_edit_when_a_registry_was_removed(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        text = SHARED_STEPS_CD.read_text()
        _write_shared_steps(tmp_path, text)
        (tmp_path / CD).write_text(text.replace("e" * 40, "f" * 40))

        with in_project(tmp_path):
            UpgradesWithoutTestPypi().managed_content_sync(force=True)

        err = " ".join(capsys.readouterr().err.split())
        assert (
            "editable block 'deploy_steps' is no longer in the template, its content "
            "is dropped (the file had it in jobs.check-deploy-pypi.steps); move it if you need it"
        ) in err

    def test_an_own_deploy_job_with_no_check_is_kept_without_a_lock(self, tmp_path: Path) -> None:
        text = _sync(UpgradesFromSharedSteps, tmp_path)[CD]
        body = "runs-on: ubuntu-26.04\nenv:\n    REGISTRY: docs\nsteps:\n    - run: make docs\n"
        job = _own_job("deploy-docs", body)
        edited = text.rstrip("\n") + f"\n{job}"
        (tmp_path / CD).write_text(edited)
        (tmp_path / "bake.lock").unlink()

        assert _sync(UpgradesFromSharedSteps, tmp_path)[CD] == edited

    def test_an_own_job_pasted_under_a_deploy_job_s_steps_moves_no_edit_of_another(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        job = _own_job("deploy-docs", OWN_DEPLOY_CHECK.format(registry="docs"))
        own_step = "actions/checkout@cccccccccccccccccccccccccccccccccccccccc # v7.0.4\n"
        text = SHARED_STEPS_CD.read_text().replace(own_step, own_step + job)
        _write_shared_steps(tmp_path, text)
        lock = tmp_path / "bake.lock"
        stored = json.dumps(own_step)[1:-1]
        lock.write_text(lock.read_text().replace(stored, stored + json.dumps(job)[1:-1]))

        err = sync_error(UpgradesFromSharedSteps, tmp_path, capsys, records_edits=True)
        assert "job 'deploy-docs' is written under the steps of two deploy jobs" in err
        assert "move it to a section's block" in err
        assert "with the previous bakefile and run `bake mc lock`, then sync with this one" in err
        assert "remove one of the two" not in err

        text = _sync(UpgradesWithoutTestPypi, tmp_path)[CD]

        assert _pins_of(text, "deploy-npm", "actions/checkout") == ["b" * 40]
        assert yaml.safe_load(text)["jobs"]["deploy-npm"]["steps"][-1]["name"] == "notify"

    def test_an_own_job_declared_before_the_generated_ones_moves_none_of_their_edits(
        self, tmp_path: Path
    ) -> None:
        job = _own_job("deploy-docs", OWN_DEPLOY_CHECK.format(registry="docs"))
        text = SHARED_STEPS_CD.read_text().replace("    build:\n", f"{job}\n    build:\n")
        _write_shared_steps(tmp_path, text)

        text = _sync(DeclaresAnOwnDeployJobFirst, tmp_path)[CD]

        assert job in text
        _assert_shared_edits_arrived(text)

    @pytest.mark.parametrize("anchor", ["deploy-steps-mine", "deploy-steps-env"])
    def test_an_own_anchor_or_text_that_looks_like_the_shared_one_is_kept(
        self, tmp_path: Path, anchor: str
    ) -> None:
        script = "echo 'note: *deploy-steps is gone'"
        first = f"runs-on: macos-latest\nsteps: &{anchor}\n    - run: |\n          {script}\n"
        again = f"runs-on: macos-latest\nsteps: *{anchor}\n"
        jobs = _own_job("smoke", first) + _own_job("smoke-again", again)
        _write_shared_steps_with(tmp_path, "Checks", jobs)

        text = _sync(UpgradesFromSharedSteps, tmp_path)[CD]

        assert jobs in text
        assert yaml.safe_load(text)["jobs"]["smoke-again"]["steps"] == [{"run": f"{script}\n"}]

    @pytest.mark.parametrize(
        "body",
        [
            "steps: *deploy-steps\n",
            "steps:\n    *deploy-steps\n",
            "strategy:\n    matrix:\n        step: *deploy-steps\n",
        ],
    )
    def test_an_own_job_that_aliases_the_shared_steps_stops_sync_and_is_named(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str
    ) -> None:
        job = _own_job("check-pypi-again", f"runs-on: macos-latest\n{body}")
        _write_shared_steps_with(tmp_path, "Deployment without environment", job)

        err = sync_error(UpgradesFromSharedSteps, tmp_path, capsys, records_edits=True)

        assert "zerv flow cd: job 'check-pypi-again' has the alias `*deploy-steps`" in err
        assert "with the previous bakefile, copy the steps under `&deploy-steps` of cd.yml" in err
        assert "in place of the alias and run `bake mc lock`, then sync with this one" in err

    def test_an_own_job_that_is_no_yaml_stops_the_look_for_shared_steps(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        job = _own_job("later", "runs-on: @later # was *deploy-steps\n")
        _write_shared_steps_with(tmp_path, "Checks", job)

        err = sync_error(UpgradesFromSharedSteps, tmp_path, capsys, records_edits=True)

        assert "zerv flow cd: no valid YAML, so look at its editable blocks" in err

    def test_the_blocks_of_a_deploy_job_s_steps_are_named_by_its_registry(
        self, tmp_path: Path
    ) -> None:
        workflow = tmp_path / CD
        own_step = "            - name: notify\n              run: echo done\n"
        npm_run = (
            '              run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"\n'
        )
        first, npm = _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD].split("    deploy-npm:\n")
        npm = npm.replace(npm_run, f"{npm_run}{own_step}")
        raised = f"{first}    deploy-npm:\n{npm}".replace(CHECKOUT_PIN, RAISED_PIN)
        workflow.write_text(raised)

        assert _sync(DeploysToPypiTestPypiAndNpm, tmp_path)[CD] == raised
        assert _lock(tmp_path, CD)["editable"] == {
            "deploy_npm_steps": own_step,
            "pin_check_deploy_pypi_actions_checkout": RAISED_PIN,
            "pin_check_deploy_test_pypi_actions_checkout": RAISED_PIN,
            "pin_deploy_npm_actions_checkout": RAISED_PIN,
        }

    def test_an_inline_dry_run_checks_the_deploy_with_no_write_grant(self, tmp_path: Path) -> None:
        text = _sync(DryRunsPypiOnLabel, tmp_path)[CI]

        # the dry run reads no version: no zerv-versioning need, no VERSION env
        assert (
            "    deploy-pypi:\n"
            "        name: deploy-pypi\n"
            "        needs: [check-trust, build, check-pre-release]\n"
            f"        if: {DRY_RUN_LABEL}\n"
            "        runs-on: ubuntu-26.04\n"
            "        timeout-minutes: 15\n"
            "        permissions:\n"
            "            contents: read\n"
            "        env:\n"
            "            REGISTRY: pypi\n"
        ) in text
        assert '              run: bake deploy --registry "$REGISTRY" --dry-run\n' in text
        assert "id-token" not in text.split("    deploy-pypi:\n")[1]
        assert "check-deploy" not in text

    def test_a_crates_dry_run_packs_the_crate_itself_so_needs_no_build(
        self, tmp_path: Path
    ) -> None:
        files = _sync(DryRunsCratesOnLabel, tmp_path)

        job = yaml.safe_load(files[CI])["jobs"]["deploy-crates"]
        assert job["needs"] == ["check-trust", "zerv-versioning", "check-pre-release"]
        assert job["permissions"] == {"contents": "read"}
        assert [step["name"] for step in job["steps"]][-1] == "deploy"
        assert "download-dist" not in [step["name"] for step in job["steps"]]
        assert _step(job, "deploy") == {
            "name": "deploy",
            "run": 'bake deploy --registry "$REGISTRY" --version "$VERSION" --dry-run',
        }
        assert BUILD_WORKFLOW not in files

    def test_a_crates_dry_run_in_ci_leaves_the_build_of_the_upload_in_cd(
        self, tmp_path: Path
    ) -> None:
        files = _sync(DeploysToCratesAndDryRunsInCi, tmp_path)

        cd = yaml.safe_load(files[CD])["jobs"]
        assert cd["deploy-crates"]["needs"] == ["check-trust", "build"]
        dry_run = yaml.safe_load(files[CI])["jobs"]["deploy-crates"]
        assert "build" not in dry_run["needs"]
        assert _step(dry_run, "deploy")["run"].endswith("--dry-run")
        (build,) = yaml.safe_load(files[BUILD_WORKFLOW])["jobs"].values()
        assert _step(build, "pre-deploy-crates")

    def test_a_registry_that_is_not_a_lowercase_name_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysToAnUppercaseRegistry, tmp_path, capsys)

        assert "registry 'PyPI' is not a lowercase name with dashes" in err

    def test_deploy_jobs_in_a_workflow_with_no_versioning_job_fail(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysWithoutVersioning, tmp_path, capsys)

        assert "DeployJob(workflow='cd', registry='pypi'" in err
        assert "cd builds or passes a version but declares no job 'zerv-versioning'" in err

    def test_a_deploy_that_passes_a_version_names_itself_when_versioning_is_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysCratesWithoutVersioning, tmp_path, capsys)

        assert "DeployJob(workflow='cd', registry='crates'" in err
        assert "cd builds or passes a version but declares no job 'zerv-versioning'" in err

    def test_a_deploy_that_neither_builds_nor_passes_a_version_needs_no_versioning_job(
        self, tmp_path: Path
    ) -> None:
        text = _sync(DeploysPlainWithoutVersioning, tmp_path)[CD]

        assert "    deploy-plain:\n" in text
        assert '              run: bake check-deploy --registry "$REGISTRY"\n' in text
        assert "zerv-versioning" not in text

    def test_a_publisher_without_needs_version_still_checks_its_version(
        self, tmp_path: Path
    ) -> None:
        text = _sync(DeploysToChecked, tmp_path)[CD]

        assert (
            "    deploy-checked:\n        name: deploy-checked\n"
            "        needs: [check-trust, zerv-versioning]\n"
        ) in text
        assert f"            VERSION: {PEP440_VERSION}\n" in text
        assert (
            '              run: bake deploy --registry "$REGISTRY"\n'
            "\n"
            "            - name: check-deploy\n"
            '              run: bake check-deploy --registry "$REGISTRY" --version "$VERSION"\n'
        ) in text

    def test_a_deploy_with_a_publisher_names_itself_when_versioning_is_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(DeploysCheckedWithoutVersioning, tmp_path, capsys)

        assert "DeployJob(workflow='cd', registry='checked'" in err
        assert "cd builds or passes a version but declares no job 'zerv-versioning'" in err

    def test_an_unknown_workflow_fails(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        err = sync_error(UnknownWorkflow, tmp_path, capsys)

        assert "workflow 'release' is not ci or cd" in err

    @staticmethod
    def _with_old_publish_workflow(project: Path, text: str) -> None:
        # what a sync before the deploy jobs left: the file and its bake.lock entry
        _sync(PicksShippedPythonLib, project)
        (project / PUBLISH_WORKFLOW).write_text(text)
        digest = hashlib.sha256(OLD_PUBLISH_TEXT.encode()).hexdigest()
        with (project / "bake.lock").open("a") as lock:
            lock.write(
                f'\n[managed-content."{PUBLISH_WORKFLOW}"]\n'
                'template = "bakelib.spaces.github_actions:publish.yml"\n'
                f'hash = "sha256:{digest}"\n'
            )

    def test_sync_deletes_the_old_publish_workflow(self, tmp_path: Path) -> None:
        self._with_old_publish_workflow(tmp_path, OLD_PUBLISH_TEXT)

        files = _sync(PicksShippedPythonLib, tmp_path)

        assert PUBLISH_WORKFLOW not in files
        assert PUBLISH_WORKFLOW not in files["bake.lock"]

    def test_sync_keeps_an_edited_old_publish_workflow_with_a_note(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        edited = OLD_PUBLISH_TEXT + "# my own step\n"
        self._with_old_publish_workflow(tmp_path, edited)
        capsys.readouterr()

        files = _sync(PicksShippedPythonLib, tmp_path)

        assert files[PUBLISH_WORKFLOW] == edited
        assert PUBLISH_WORKFLOW not in files["bake.lock"]
        assert f"{PUBLISH_WORKFLOW}: kept, changed since bake wrote it" in strip_ansi(
            capsys.readouterr().err
        )


def _job_scripts(job: dict) -> list[str]:
    return [step["run"] for step in job["steps"] if "run" in step]


NPM_PUBLISH = (
    'npm publish "$tarball" --tag "$tag" --registry https://registry.npmjs.org/ '
    "--access public --ignore-scripts"
)
# it stores what it is sent in $FAKE_NPM, and holds a version back for $LAG lookups
FAKE_NPM = """\
#!/bin/bash
if [ "$1" = --version ]; then echo "${NPM_CLI-11.5.1}"; exit 0; fi
if [ "$1" = exec ]; then exec "$REAL_NPM" "$@"; fi
echo "$*" >> "$FAKE_NPM/calls"
case "$1" in
    view)
        known="$FAKE_NPM/${2//\\//_}"
        echo x >> "$known.lookups"
        lookups=$(($(wc -l < "$known.lookups")))
        if [ -n "${EARLY_ANSWER:-}" ]; then echo "${2##*@}"; fi
        if [ "${SLOW:-0}" -gt "${TIME_LIMIT:-9999}" ]; then
            echo "$TIME_LIMIT" >> "$FAKE_NPM/clock"
            exit 124
        fi
        echo "${SLOW:-0}" >> "$FAKE_NPM/clock"
        if [ -n "${VIEW_ERROR:-}" ] && [ "$lookups" -le "${VIEW_ERRORS:-1}" ]; then
            if [ "$lookups" -gt 3 ]; then echo "$LATER_ERROR" >&2; else echo "$VIEW_ERROR" >&2; fi
            if [[ "$*" != *--logs-max=0* ]]; then
                echo "npm error A complete log of this run can be found in: $lookups.log" >&2
            fi
            exit 1
        fi
        if [ ! -e "$known" ] || [ "$lookups" -le "${LAG:-0}" ]; then
            echo "npm error code E404" >&2
            echo "npm error 404 No match found for version ${2##*@}" >&2
            exit 1
        fi
        echo "${2##*@}"
        ;;
    publish)
        spec=$(tar -xzOf "$2" package/package.json | jq -r '.name + "@" + .version')
        if [ "$spec" = "${REFUSED:-}" ]; then
            echo "${REFUSAL:-npm error code ENEEDAUTH}" >&2
            exit 1
        fi
        known="$FAKE_NPM/${spec//\\//_}"
        touch "$known.lookups"
        if [ -e "$known" ] && [ "$(wc -l < "$known.lookups")" -lt "${LAG:-0}" ]; then
            echo "npm error code E409" >&2
            echo "npm error 409 Conflict - PUT https://registry.npmjs.org/${spec%@*} -" \
                "Cannot publish over previously staged version \\"${spec##*@}\\"." >&2
            exit 1
        fi
        if [ -e "$known" ]; then
            echo "npm error You cannot publish over the previously published versions: 1." >&2
            exit 1
        fi
        touch "$known"
        ;;
esac
"""
# each sleep passes on a clock of its own, so no test waits
FAKE_SLEEP = '#!/bin/sh\necho "$1" >> "$FAKE_NPM/clock"\n'
FAKE_DATE = """\
#!/bin/bash
if [ "$*" != +%s ]; then exec /bin/date "$@"; fi
awk '{ now += $1 } END { print 1000 + now }' "$FAKE_NPM/clock"
"""
# the fake npm reads the limit, so a lookup that hangs takes no time here
FAKE_TIMEOUT = '#!/bin/bash\n[ "$1" = -k ] || exit 125\nTIME_LIMIT=$3 exec "${@:4}"\n'
REAL_NPM = shutil.which("npm")
LINUX, MAC, MAIN = "@demo/cli-linux", "@demo/cli-mac", "demo-cli"


class NpmUpload:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.script = _step(
            yaml.safe_load(_sync(SplitsNpm, tmp_path / "repo")[CD])["jobs"]["deploy-npm"], "publish"
        )["run"]
        self.served = tmp_path / "served"
        self.served.mkdir()
        fakes = tmp_path / "bin"
        fakes.mkdir()
        (self.served / "clock").touch()
        for name, text in {
            "npm": FAKE_NPM,
            "sleep": FAKE_SLEEP,
            "date": FAKE_DATE,
            "timeout": FAKE_TIMEOUT,
        }.items():
            (fakes / name).write_text(text)
            (fakes / name).chmod(0o755)
        self.path = f"{fakes}:{os.environ['PATH']}"

    def pack(
        self,
        phase: str,
        name: str,
        version: str = "1.2.3",
        *,
        config: Mapping[str, object] | None = None,
        config_in: str = "package/package.json",
        manifests: Mapping[str, Mapping[str, object]] | None = None,
    ) -> Path:
        folder = self.tmp_path / "job" / "dist" / "npm" / phase
        folder.mkdir(parents=True, exist_ok=True)
        plain = {"name": name, "version": version}
        packed = {"package/package.json": plain, **(manifests or {})}
        if config is not None:
            packed[config_in] = {**plain, "publishConfig": config}
        tarball = folder / f"{name.lstrip('@').replace('/', '-')}-{version}.tgz"
        with tarfile.open(tarball, "w:gz") as tar:
            for path, manifest in packed.items():
                text = json.dumps(manifest).encode()
                info = tarfile.TarInfo(path)
                info.size = len(text)
                tar.addfile(info, io.BytesIO(text))
        return tarball

    def env(self) -> dict[str, str]:
        return {"PATH": self.path, "FAKE_NPM": str(self.served), "REAL_NPM": str(REAL_NPM)}

    def run(self, **env: str) -> subprocess.CompletedProcess[str]:
        job = self.tmp_path / "job"
        job.mkdir(exist_ok=True)
        (self.served / "calls").unlink(missing_ok=True)
        # GitHub runs `shell: bash` with these options
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", self.script],
            cwd=job,
            env={**self.env(), "RUNNER_TEMP": str(self.tmp_path), **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self, command: str) -> list[list[str]]:
        calls = self.served / "calls"
        lines = calls.read_text().splitlines() if calls.exists() else []
        return [line.split() for line in lines if line.startswith(f"{command} ")]

    def clock(self) -> int:
        return sum(map(int, (self.served / "clock").read_text().split()))

    def published(self) -> list[str]:
        return [Path(call[1]).name for call in self.calls("publish")]


# a package it lacks is a 404, and None a 403, since npm retries a 5xx for too long
@pytest.fixture
def npm_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, dict[str, object] | None]]:
    packages: dict[str, dict[str, object] | None] = {}

    class Registry(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            name = unquote(self.path[1:])
            found = packages.get(name)
            busy = found is not None and found.pop("busy", False)
            missing_or_refused = 404 if name not in packages else 403
            self.send_response(503 if busy else missing_or_refused if found is None else 200)
            self.end_headers()
            self.wfile.write(json.dumps(found or {}).encode())

        def log_message(self, format: str, *args: object) -> None:
            _ = format, args

    with ThreadingHTTPServer(("127.0.0.1", 0), Registry) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(npm_module, "NPM_REGISTRY", f"http://127.0.0.1:{server.server_port}/")
        yield packages
        server.shutdown()


def _on_npm(latest: str, *versions: str) -> dict[str, object]:
    return {"dist-tags": {"latest": latest}, "versions": {version: {} for version in versions}}


@posix_only
@pytest.mark.skipif(REAL_NPM is None, reason="reads each tarball through npm's own reader")
@pytest.mark.usefixtures("npm_registry")
class TestNpmUploadScript:
    @pytest.fixture
    def upload(self, tmp_path: Path) -> NpmUpload:
        upload = NpmUpload(tmp_path)
        upload.pack("01", LINUX)
        upload.pack("01", MAC)
        upload.pack("02", MAIN)
        return upload

    def test_the_main_package_waits_until_npm_serves_its_platform_packages(
        self, upload: NpmUpload
    ) -> None:
        result = upload.run(LAG="2")

        assert result.returncode == 0, result.stderr
        calls = [line.split()[:2] for line in (upload.served / "calls").read_text().splitlines()]
        assert calls == [
            ["publish", "./dist/npm/01/demo-cli-linux-1.2.3.tgz"],
            ["publish", "./dist/npm/01/demo-cli-mac-1.2.3.tgz"],
            *[["view", f"{LINUX}@1.2.3"]] * 3,
            *[["view", f"{MAC}@1.2.3"]] * 3,
            ["publish", "./dist/npm/02/demo-cli-1.2.3.tgz"],
        ]

    def test_a_rerun_publishes_only_what_the_first_run_left_out(self, upload: NpmUpload) -> None:
        first = upload.run(REFUSED=f"{MAC}@1.2.3")

        assert first.returncode != 0
        assert "ENEEDAUTH" in first.stdout
        assert upload.published() == ["demo-cli-linux-1.2.3.tgz", "demo-cli-mac-1.2.3.tgz"]

        rerun = upload.run()

        assert rerun.returncode == 0, rerun.stderr
        served = {path.name for path in upload.served.iterdir() if path.name.endswith("@1.2.3")}
        assert served == {"@demo_cli-linux@1.2.3", "@demo_cli-mac@1.2.3", "demo-cli@1.2.3"}

    def test_a_rerun_while_npm_still_holds_a_version_waits_for_it_and_goes_on(
        self, upload: NpmUpload
    ) -> None:
        stopped = upload.run(LAG="1000", REFUSED=f"{MAC}@1.2.3")
        assert stopped.returncode != 0
        assert upload.published() == ["demo-cli-linux-1.2.3.tgz", "demo-cli-mac-1.2.3.tgz"]

        rerun = upload.run(LAG="3")

        assert rerun.returncode == 0, rerun.stdout + rerun.stderr
        assert "Cannot publish over previously staged version" in rerun.stdout
        assert len([call for call in upload.calls("view") if call[1] == f"{LINUX}@1.2.3"]) == 4
        assert upload.published()[-1] == "demo-cli-1.2.3.tgz"
        assert (upload.served / "demo-cli@1.2.3").exists()

    def test_a_rerun_while_npm_holds_the_last_package_passes(self, upload: NpmUpload) -> None:
        assert upload.run(LAG="2").returncode == 0

        rerun = upload.run(LAG="2")

        assert rerun.returncode == 0, rerun.stdout + rerun.stderr
        assert 'previously staged version "1.2.3"' in rerun.stdout

    @pytest.mark.parametrize(
        "refusal",
        [
            "npm error code E409\nnpm error 409 Conflict - PUT https://registry.npmjs.org/x - Busy",
            "npm error code E500\nnpm error 500 Internal Server Error",
        ],
        ids=["another-conflict", "unknown"],
    )
    def test_any_other_refusal_fails_the_job(self, upload: NpmUpload, refusal: str) -> None:
        result = upload.run(REFUSED=f"{LINUX}@1.2.3", REFUSAL=refusal)

        assert result.returncode != 0
        assert refusal in result.stdout
        assert upload.published() == ["demo-cli-linux-1.2.3.tgz"]

    def test_a_wait_says_once_which_package_it_is_for_and_hides_its_404(
        self, upload: NpmUpload
    ) -> None:
        result = upload.run(LAG="3")

        assert result.returncode == 0, result.stderr
        waits = [line for line in result.stdout.splitlines() if line.startswith("waiting")]
        assert waits == [f"waiting for npm to serve {name}@1.2.3" for name in [LINUX, MAC]]
        assert "404" not in result.stdout + result.stderr

    def test_a_package_npm_serves_at_once_is_not_waited_for(self, upload: NpmUpload) -> None:
        result = upload.run()

        assert result.returncode == 0, result.stderr
        assert "waiting for" not in result.stdout

    def test_any_other_error_of_a_lookup_shows(self, upload: NpmUpload) -> None:
        error = "npm error code E503\nnpm error 503 Service Unavailable"

        result = upload.run(VIEW_ERROR=error)

        assert result.returncode == 0, result.stderr
        assert error in result.stderr

    def test_an_error_that_stays_shows_when_it_first_comes_and_when_it_changes(
        self, upload: NpmUpload
    ) -> None:
        forbidden, busy = "npm error code E403", "npm error code E503"

        result = upload.run(VIEW_ERROR=forbidden, LATER_ERROR=busy, VIEW_ERRORS="6")

        assert result.returncode == 0, result.stderr
        # once for each of the two platform packages
        assert result.stderr.splitlines() == [forbidden, busy] * 2

    def test_a_lookup_that_hangs_is_cut_off_so_the_error_line_comes_in_time(
        self, upload: NpmUpload
    ) -> None:
        result = upload.run(SLOW="971")

        assert result.returncode == 1
        assert f"::error::could not confirm in 30 minutes that npm serves {LINUX}" in result.stdout
        assert result.stderr.splitlines() == [f"npm view {LINUX}@1.2.3 gave no answer in 60s"]
        assert 1800 <= upload.clock() <= 1870

    @pytest.mark.parametrize(
        "failure",
        [
            {"VIEW_ERROR": "npm error", "LATER_ERROR": "npm error", "VIEW_ERRORS": "1000"},
            {"SLOW": "971"},
        ],
        ids=["exits-1", "cut-off"],
    )
    def test_a_lookup_that_prints_the_version_and_then_fails_is_no_answer(
        self, upload: NpmUpload, failure: dict[str, str]
    ) -> None:
        result = upload.run(EARLY_ANSWER="1", **failure)

        assert result.returncode == 1
        assert f"::error::could not confirm in 30 minutes that npm serves {LINUX}" in result.stdout
        assert "demo-cli-1.2.3.tgz" not in upload.published()

    def test_slow_lookups_that_succeed_meet_the_limit_too(self, upload: NpmUpload) -> None:
        for index in range(32):
            upload.pack("01", f"@demo/cli-{index}")

        result = upload.run(SLOW="59")

        assert result.returncode == 1
        assert "::error::could not confirm in 30 minutes that npm serves " in result.stdout
        assert "demo-cli-1.2.3.tgz" not in upload.published()
        assert 1800 <= upload.clock() <= 1870

    def test_a_platform_package_npm_never_serves_keeps_the_main_one_back_after_thirty_minutes(
        self, upload: NpmUpload
    ) -> None:
        result = upload.run(LAG="1000")

        assert result.returncode == 1
        assert (
            f"::error::could not confirm in 30 minutes that npm serves {LINUX}@1.2.3. "
            "Rerun this job once npm serves it. "
            "While npm reviews a version, its Versions page on npmjs.com shows "
            '"Validating" when you are signed in. After an hour, contact npm Support or release '
            "a new version.\n"
        ) in result.stdout
        assert "demo-cli-1.2.3.tgz" not in upload.published()
        assert upload.clock() == 1800

    def test_the_packages_share_the_thirty_minutes_with_slow_lookups_counted(
        self, upload: NpmUpload
    ) -> None:
        result = upload.run(LAG="40", SLOW="20")

        assert result.returncode == 1
        assert f"::error::could not confirm in 30 minutes that npm serves {MAC}@1.2.3" in (
            result.stdout
        )
        assert 1800 <= upload.clock() <= 1830

    @pytest.mark.parametrize(
        ("version", "tag"), [("1.2.3", "latest"), ("1.2.3-rc.1", "pre-release")]
    )
    def test_the_version_in_the_tarball_picks_the_dist_tag(
        self, tmp_path: Path, version: str, tag: str
    ) -> None:
        upload = NpmUpload(tmp_path)
        upload.pack("01", MAIN, version)

        assert upload.run().returncode == 0
        (publish,) = upload.calls("publish")
        assert publish[2:4] == ["--tag", tag]

    def test_a_rerun_of_a_release_older_than_latest_uploads_nothing(
        self, upload: NpmUpload, npm_registry: dict[str, dict[str, object] | None]
    ) -> None:
        npm_registry[MAIN] = _on_npm("1.2.4", "1.2.2", "1.2.4")

        result = upload.run()

        assert result.returncode == 1
        assert f"{MAIN}@1.2.3 is older than {MAIN}@1.2.4, the latest on npm" in result.stderr
        assert upload.published() == []

    @pytest.mark.parametrize(
        ("version", "on_npm"),
        [
            pytest.param("1.2.3", _on_npm("1.2.2", "1.2.2"), id="next-version"),
            pytest.param("1.2.3", _on_npm("1.2.3", "1.2.3"), id="rerun-of-the-newest"),
            pytest.param("1.2.3", _on_npm("1.2.4", "1.2.3", "1.2.4"), id="rerun-of-a-whole-older"),
            pytest.param("1.2.3", _on_npm("2.0.0-rc.1", "2.0.0-rc.1"), id="only-pre-releases"),
            pytest.param("1.2.3-rc.1", _on_npm("1.2.4", "1.2.4"), id="older-pre-release"),
        ],
    )
    def test_a_version_that_moves_no_latest_back_uploads(
        self,
        tmp_path: Path,
        npm_registry: dict[str, dict[str, object] | None],
        version: str,
        on_npm: dict[str, object],
    ) -> None:
        upload = NpmUpload(tmp_path)
        upload.pack("01", MAIN, version)
        npm_registry[MAIN] = on_npm

        result = upload.run()

        assert result.returncode == 0, result.stderr
        assert len(upload.published()) == 1

    def test_a_failed_lookup_of_latest_uploads_nothing(
        self, upload: NpmUpload, npm_registry: dict[str, dict[str, object] | None]
    ) -> None:
        npm_registry[MAIN] = None

        assert upload.run().returncode != 0
        assert upload.published() == []

    def test_a_lookup_that_fails_once_is_tried_again(
        self, upload: NpmUpload, npm_registry: dict[str, dict[str, object] | None]
    ) -> None:
        npm_registry[MAIN] = {"busy": True, **_on_npm("1.2.2", "1.2.2")}

        result = upload.run()

        assert result.returncode == 0, result.stderr
        assert len(upload.published()) == 3

    @pytest.mark.parametrize(("dry_run", "refused"), [(False, True), (True, False)])
    def test_bake_deploy_refuses_to_upload_a_release_older_than_latest_too(
        self,
        upload: NpmUpload,
        npm_registry: dict[str, dict[str, object] | None],
        real_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
        dry_run: bool,
        refused: bool,
    ) -> None:
        for name, value in upload.env().items():
            monkeypatch.setenv(name, value)
        npm_registry[MAIN] = _on_npm("1.2.4", "1.2.4")

        with pytest.raises(typer.Exit) if refused else nullcontext():
            NpmPublisher("npm").publish_phases(
                real_ctx, [[upload.pack("02", MAIN)]], "1.2.3", NPM_ARGS, dry_run=dry_run
            )

        assert upload.published() == []

    @pytest.mark.parametrize("version", ["11.5.0", "10.9.2", "9.99.99", ""])
    def test_an_npm_too_old_for_trusted_publishing_uploads_nothing(
        self, upload: NpmUpload, version: str
    ) -> None:
        result = upload.run(NPM_CLI=version)

        assert result.returncode == 1
        assert f"::error::npm {version} is older than 11.5.1" in result.stdout
        assert not (upload.served / "calls").exists()

    @pytest.mark.parametrize("version", ["11.21.3", "12.0.0"])
    def test_an_npm_newer_than_the_minimum_uploads(self, upload: NpmUpload, version: str) -> None:
        assert upload.run(NPM_CLI=version).returncode == 0
        assert len(upload.published()) == 3

    # each way a tarball can hold the package.json that npm reads; npm applies its publishConfig
    @pytest.mark.parametrize(
        "config_in", ["package/package.json", "other/package.json", "package/./package.json"]
    )
    @pytest.mark.parametrize(
        "config",
        [{"https-proxy": "http://127.0.0.1:9/"}, {"@demo:registry": "http://127.0.0.1:9/"}],
    )
    def test_a_tarball_that_configures_npm_uploads_nothing(
        self, upload: NpmUpload, config: Mapping[str, object], config_in: str
    ) -> None:
        upload.pack("02", MAIN, config={"access": "public", **config}, config_in=config_in)

        result = upload.run()

        assert result.returncode == 1
        assert f'publishConfig has "{next(iter(config))}"' in result.stderr
        assert upload.published() == []

    # npm runs the scripts of a git repo that a name or version names
    @pytest.mark.parametrize(
        ("name", "version", "npm_reads"),
        [
            pytest.param(LINUX, "github:demo/evil#1", {}, id="git-version"),
            pytest.param("github:demo/evil#", "1.2.3", {}, id="git-name"),
            pytest.param(LINUX, "latest", {}, id="tag-version"),
            pytest.param(
                LINUX, "github:demo/evil#1", {"name": LINUX, "version": "1.2.3"}, id="two"
            ),
            pytest.param(LINUX, "1.2.3-rc.1", {"name": LINUX, "version": "1.2.3"}, id="two-tags"),
        ],
    )
    def test_a_tarball_with_no_plain_name_and_version_reaches_no_npm_command(
        self, tmp_path: Path, name: str, version: str, npm_reads: dict[str, object]
    ) -> None:
        upload = NpmUpload(tmp_path)
        manifests = {"package/package.json": {"name": name, "version": version}}
        if npm_reads:
            manifests["other/package.json"] = npm_reads
        upload.pack("01", LINUX, manifests=manifests)
        upload.pack("02", MAIN)

        result = upload.run()

        assert result.returncode == 1
        assert "demo-cli-linux-1.2.3.tgz" in result.stderr
        assert not (upload.served / "calls").exists()

    @pytest.mark.parametrize(("version", "uploads"), [("1.2.3", 0), ("1.2.3-rc.1", 1)])
    def test_a_pull_request_uploads_nothing_under_latest(
        self, tmp_path: Path, version: str, uploads: int
    ) -> None:
        upload = NpmUpload(tmp_path)
        upload.pack("01", MAIN, version)

        result = upload.run(GITHUB_EVENT_NAME="pull_request")

        assert (result.returncode == 0) == (uploads == 1)
        assert ("under latest from a pull_request run" in result.stdout) == (uploads == 0)
        assert len(upload.published()) == uploads

    def test_a_tarball_may_set_access_tag_provenance_and_registry(self, upload: NpmUpload) -> None:
        config = {"access": "public", "tag": "next", "provenance": True, "registry": "https://a.b/"}
        upload.pack("02", MAIN, config=config)

        result = upload.run()

        assert result.returncode == 0, result.stderr
        assert len(upload.published()) == 3

    @pytest.mark.parametrize("dry_run", [False, True])
    def test_bake_deploy_refuses_a_tarball_that_configures_npm_too(
        self,
        upload: NpmUpload,
        real_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
        capfd: pytest.CaptureFixture,
        dry_run: bool,
    ) -> None:
        for name, value in upload.env().items():
            monkeypatch.setenv(name, value)
        first = upload.pack("01", LINUX)
        last = upload.pack("02", MAIN, config={"https-proxy": "http://127.0.0.1:9/"})

        with pytest.raises(typer.Exit):
            NpmPublisher("npm").publish_phases(
                real_ctx, [[first], [last]], "1.2.3", NPM_ARGS, dry_run=dry_run
            )

        assert 'publishConfig has "https-proxy"' in capfd.readouterr().err
        assert upload.published() == []

    def test_an_upload_with_no_tarball_fails(self, tmp_path: Path) -> None:
        result = NpmUpload(tmp_path).run()

        assert result.returncode == 1
        assert "::error::" in result.stdout


MAY_FAIL = DeployJob("cd", "test-pypi", allow_fail=True)


# which deploy jobs GitHub runs: one is skipped when any job before it did not succeed, unless its
# `if` has a status function
def _ran(
    deploys: list[DeployJob],
    project: Path,
    *,
    failed: str = "",
    cancelled: bool = False,
    trusted: bool = True,
    labelled: bool = True,
) -> set[str]:
    space = type("Chain", (DeploysInAChain,), {"deploys": deploys})
    workflow = f".github/workflows/{deploys[0].workflow}.yml"
    jobs = yaml.safe_load(_sync(space, project)[workflow])["jobs"]
    passed = {name: True for name in jobs if not re.match(r"(check-)?deploy-|build$", name)}
    ancestors: dict[str, set[str]] = {}
    ran = set()

    def value(name: str, key: str) -> str:
        assert name in needs, f"{name} is not in the needs of the job"
        if key == "outputs.trusted":
            return str(trusted).lower()
        if key == "outputs.uploaded":
            return str(passed[name]).lower()
        if key == "outputs.has_label":
            return str(labelled).lower()
        assert key == "result"
        if re.match(r"(check-)?deploy-|build$", name) and name not in ran:
            return "skipped"
        if "continue-on-error" in jobs[name]:
            return "a result GitHub does not document"
        return "success" if passed[name] else "failure"

    for name, job in jobs.items():
        if name in passed:
            continue
        needs = [job["needs"]] if isinstance(job["needs"], str) else job["needs"]
        ancestors[name] = {*needs, *(far for near in needs for far in ancestors.get(near, ()))}
        condition = job.get("if", "true").removeprefix("${{").removesuffix("}}").strip()
        runs = "cancelled()" in condition or (
            not cancelled and all(passed[before] for before in ancestors[name])
        )
        for term in condition.split(" && "):
            if match := re.fullmatch(r"needs\.([\w-]+)\.([\w.]+) ([!=]=) '(\w+)'", term):
                is_equal = value(match[1], match[2]) == match[4]
                runs = runs and is_equal == (match[3] == "==")
            else:
                assert term in ("true", "!cancelled()", "github.event_name != 'workflow_dispatch'")
                runs = runs and not (term == "!cancelled()" and cancelled)
        passed[name] = runs and name != failed
        if runs:
            ran.add(name)
    return ran


class TestAfterARegistryThatMayFail:
    PYPI = DeployJob("cd", "pypi", after=("test-pypi",))

    @pytest.mark.parametrize("failed", ["", "deploy-test-pypi", "check-deploy-test-pypi"])
    @pytest.mark.parametrize(
        "last",
        [
            DeployJob("cd", "crates", after=("pypi",)),
            DeployJob("cd", "crates", after=("test-pypi", "pypi")),
            DeployJob("cd", "crates", after=("pypi",), dry_run=True),
            DeployJob("cd", "plain", after=("pypi",)),
            DeployJob("cd", "plain", after=("test-pypi",)),
        ],
    )
    def test_the_rest_of_the_chain_runs_whether_it_passed_or_failed(
        self, tmp_path: Path, last: DeployJob, failed: str
    ) -> None:
        ran = _ran([MAY_FAIL, self.PYPI, last], tmp_path, failed=failed)

        assert {"deploy-pypi", "check-deploy-pypi", f"deploy-{last.registry}"} <= ran

    @pytest.mark.parametrize("registry", ["crates", "plain"])
    @pytest.mark.parametrize("failed", ["deploy-pypi", "check-deploy-pypi"])
    def test_a_registry_that_may_not_fail_still_stops_the_chain(
        self, tmp_path: Path, failed: str, registry: str
    ) -> None:
        last = DeployJob("cd", registry, after=("test-pypi", "pypi"))

        assert f"deploy-{registry}" not in _ran(
            [MAY_FAIL, self.PYPI, last], tmp_path, failed=failed
        )

    def test_a_one_job_registry_that_may_fail_holds_nothing_back(self, tmp_path: Path) -> None:
        deploys = [
            DeployJob("cd", "plain", allow_fail=True),
            DeployJob("cd", "pypi", after=("plain",)),
        ]

        ran = _ran(deploys, tmp_path, failed="deploy-plain")

        assert {"deploy-pypi", "check-deploy-pypi"} <= ran

    @pytest.mark.parametrize("first", ["test-pypi", "plain"])
    @pytest.mark.parametrize("labelled", [True, False])
    def test_a_registry_skipped_for_its_missing_label_skips_the_chain(
        self, tmp_path: Path, first: str, labelled: bool
    ) -> None:
        deploys = [
            DeployJob("ci", first, when="pre-release-label", allow_fail=True),
            DeployJob("ci", "pypi", after=(first,), allow_fail=True),
            DeployJob("ci", "crates", after=("pypi",)),
        ]

        ran = _ran(deploys, tmp_path, labelled=labelled)

        chain = {f"deploy-{first}", "deploy-pypi", "deploy-crates"}
        assert ran & chain == (chain if labelled else set())

    @pytest.mark.parametrize("registry", ["pypi", "crates", "plain"])
    def test_a_cancelled_an_untrusted_or_an_unbuilt_run_deploys_nothing(
        self, tmp_path: Path, registry: str
    ) -> None:
        deploys = [MAY_FAIL, DeployJob("cd", registry, after=("test-pypi",))]

        assert _ran(deploys, tmp_path / "a", failed="build") == {"build"}
        assert _ran(deploys, tmp_path / "b", trusted=False) == {"build"}
        assert _ran(deploys, tmp_path / "c", cancelled=True) == set()


class TestSplitDeployJobs:
    @pytest.mark.parametrize("space", [SplitsNpm, SplitsPypiCratesAndNpm])
    def test_the_npm_upload_job_runs_the_runner_s_npm_alone(
        self, tmp_path: Path, space: type[BaseSpace]
    ) -> None:
        files = _sync(space, tmp_path)
        jobs = yaml.safe_load(files[CD])["jobs"]

        job = jobs["deploy-npm"]
        assert job["permissions"] == {"id-token": "write"}
        assert job["environment"] == "npm"
        assert [step["name"] for step in job["steps"]] == [
            "download-dist",
            "check-dist",
            "publish",
            "set-uploaded",
        ]
        assert f"{NPM_PUBLISH} 2>&1" in _step(job, "publish")["run"]
        assert not [run for run in _job_scripts(job) if re.search(r"\b(bake|mise|uv|cd)\b", run)]
        assert "id-token" not in jobs["check-deploy-npm"]["permissions"]
        assert DEPLOY_NPM_WORKFLOW not in files

    def test_each_build_leg_packs_its_own_npm_tarballs(self, tmp_path: Path) -> None:
        (build,) = yaml.safe_load(_sync(SplitsPypiCratesAndNpm, tmp_path)[BUILD_WORKFLOW])[
            "jobs"
        ].values()

        assert _step(build, "pre-deploy-npm") == {
            "name": "pre-deploy-npm",
            "env": {"VERSION": "${{ inputs.version }}"},
            "run": 'bake deploy --registry npm --version "$VERSION" --tier pre-deploy',
        }

    def test_an_npm_dry_run_in_ci_leaves_the_split_upload_in_cd(self, tmp_path: Path) -> None:
        files = _sync(DeploysToNpmAndDryRunsInCi, tmp_path)

        cd = yaml.safe_load(files[CD])["jobs"]
        assert cd["deploy-npm"]["needs"] == ["check-trust", "build"]
        assert "check-deploy-npm" in cd
        ci = yaml.safe_load(files[CI])["jobs"]
        assert _step(ci["deploy-npm"], "deploy")["run"].endswith("--dry-run")
        assert "check-deploy-npm" not in ci
        (build,) = yaml.safe_load(files[BUILD_WORKFLOW])["jobs"].values()
        assert _step(build, "pre-deploy-npm")

    @posix_only
    def test_every_leg_uploads_its_tarballs_beside_a_crate_only_the_first_leg_packs(
        self, tmp_path: Path
    ) -> None:
        files = _sync(TwoLegsToCratesAndNpm, tmp_path)
        (build,) = yaml.safe_load(files[BUILD_WORKFLOW])["jobs"].values()
        job = yaml.safe_load(files[CD])["jobs"]["deploy-npm"]

        assert "if" not in _step(build, "upload-dist")
        assert "if" not in _step(build, "pre-deploy-npm")
        assert list(build["outputs"]) == ["dist_0", "dist_1"]
        result = _run_check_dist(job, tmp_path, ids="1,2", downloaded=["linux", "mac"])
        assert result.returncode == 0, result.stdout

    def test_an_npm_dry_run_is_one_job_with_no_write_grant(self, tmp_path: Path) -> None:
        jobs = yaml.safe_load(_sync(DryRunsSplitNpm, tmp_path)[CI])["jobs"]

        assert jobs["deploy-npm"]["permissions"] == {"contents": "read"}
        assert _step(jobs["deploy-npm"], "deploy")["run"] == (
            'bake deploy --registry "$REGISTRY" --version "$VERSION" --dry-run'
        )
        assert "check-deploy-npm" not in jobs

    @pytest.mark.parametrize("path", [CI, CD])
    @pytest.mark.parametrize("registry", ["pypi", "test-pypi"])
    def test_the_job_that_may_upload_runs_no_project_code_and_restores_no_cache(
        self, tmp_path: Path, registry: str, path: str
    ) -> None:
        job = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path)[path])["jobs"][
            f"deploy-{registry}"
        ]

        assert job["permissions"] == {"id-token": "write"}
        assert job["environment"] == registry
        actions = [step["uses"].split("@")[0] for step in job["steps"] if "uses" in step]
        assert actions == ["actions/download-artifact", "astral-sh/setup-uv"]
        assert _step(job, "setup-uv")["with"]["enable-cache"] is False
        assert _step(job, "publish")["run"].splitlines() == [PUBLISH_COMMANDS[registry]]
        assert not [run for run in _job_scripts(job) if re.search(r"\b(bake|mise|uv sync)\b", run)]

    @pytest.mark.parametrize("path", [CI, CD])
    def test_only_the_upload_and_report_jobs_hold_the_id_token(
        self, tmp_path: Path, path: str
    ) -> None:
        jobs = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path)[path])["jobs"]

        coverage_upload_job = "test"
        holders = {name for name, job in jobs.items() if "id-token" in job.get("permissions", {})}
        assert holders == {coverage_upload_job, "deploy-pypi", "deploy-test-pypi"}

    @pytest.mark.parametrize("registry", ["pypi", "test-pypi"])
    def test_only_a_finished_upload_lets_the_check_job_record_the_deploy(
        self, tmp_path: Path, registry: str
    ) -> None:
        jobs = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path)[CD])["jobs"]

        upload, check = jobs[f"deploy-{registry}"], jobs[f"check-deploy-{registry}"]
        last = upload["steps"][-1]
        assert last["run"] == 'echo "uploaded=true" >> "$GITHUB_OUTPUT"'
        assert upload["outputs"] == {"uploaded": f"${{{{ steps.{last['id']}.outputs.uploaded }}}}"}
        assert not [step for step in upload["steps"] if "if" in step or "continue-on-error" in step]
        assert check["if"] == (
            f"${{{{ !cancelled() && needs.deploy-{registry}.outputs.uploaded == 'true' "
            f"&& {TRUSTED} }}}}"
        )

    @pytest.mark.parametrize("space", [DeploysToCrates, DeploysToPypiAndCrates])
    def test_the_crate_upload_job_runs_cargo_alone_outside_the_crate_s_folder(
        self, tmp_path: Path, space: type[BaseSpace]
    ) -> None:
        jobs = yaml.safe_load(_sync(space, tmp_path)[CD])["jobs"]

        job = jobs["deploy-crates"]
        assert job["permissions"] == {"id-token": "write"}
        assert job["environment"] == "crates"
        actions = [step["uses"].split("@")[0] for step in job["steps"] if "uses" in step]
        assert actions == ["actions/download-artifact", "rust-lang/crates-io-auth-action"]
        assert not [step for step in job["steps"] if "working-directory" in step]
        assert not [run for run in _job_scripts(job) if re.search(r"\b(bake|mise|uv|cd)\b", run)]
        assert "crates-io-auth" not in str(jobs["check-deploy-crates"])

    @pytest.mark.skipif(sys.platform == "win32", reason="the job runs on Linux")
    @pytest.mark.parametrize(
        ("stderr", "exit_code", "passes"),
        [
            ("Uploaded demo v1.2.3", 0, True),
            ("error: crate demo@1.2.3 already exists on crates.io index", 101, True),
            ("error: status 403 Forbidden", 101, False),
        ],
    )
    def test_a_rerun_passes_only_when_the_version_is_there_already(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        stderr: str,
        exit_code: int,
        passes: bool,
    ) -> None:
        job = yaml.safe_load(_sync(DeploysToCrates, tmp_path)[CD])["jobs"]["deploy-crates"]
        monkeypatch.chdir(tmp_path)
        Path("Cargo.toml").touch()
        write_packed_crate()
        Path(CRATE_TAR).parent.mkdir(parents=True)
        next(Path("target/package").glob("*.crate")).rename(CRATE_TAR)
        cargo = tmp_path / "bin" / "cargo"
        cargo.parent.mkdir()
        cargo.write_text(
            f'#!/bin/sh\n[ "$1" = publish ] || exit 0\necho "{stderr}" >&2\nexit {exit_code}\n'
        )
        cargo.chmod(0o755)

        # GitHub runs `shell: bash` with these options
        result = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-eo",
                "pipefail",
                "-c",
                _step(job, "publish")["run"],
            ],
            env={"PATH": f"{cargo.parent}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path)},
            capture_output=True,
            text=True,
            check=False,
        )

        assert (result.returncode == 0) is passes
        assert stderr in result.stdout

    def test_one_build_leg_packs_the_crate_and_each_checks_its_own_wheels(
        self, tmp_path: Path
    ) -> None:
        (build,) = yaml.safe_load(_sync(DeploysToPypiAndCrates, tmp_path)[BUILD_WORKFLOW])[
            "jobs"
        ].values()

        assert _step(build, "pre-deploy-crates") == {
            "name": "pre-deploy-crates",
            "if": "${{ strategy.job-index == 0 }}",
            "env": {"VERSION": "${{ inputs.version }}"},
            "run": 'bake deploy --registry crates --version "$VERSION" --tier pre-deploy',
        }
        assert "if" not in _step(build, "pre-deploy-pypi")

    @posix_only
    def test_only_the_leg_that_packs_the_crate_uploads_a_dist_when_nothing_else_fills_one(
        self, tmp_path: Path
    ) -> None:
        files = _sync(TwoLegsToCrates, tmp_path)
        workflow = yaml.safe_load(files[BUILD_WORKFLOW])
        (build,) = workflow["jobs"].values()
        job = yaml.safe_load(files[CD])["jobs"]["deploy-crates"]

        assert '"target": "mac"' in files[BUILD_WORKFLOW]
        assert _step(build, "upload-dist")["if"] == "${{ strategy.job-index == 0 }}"
        assert list(build["outputs"]) == ["dist_0"]
        result = _run_check_dist(job, tmp_path, ids="1", downloaded=["linux"])
        assert result.returncode == 0, result.stdout

    def test_the_upload_job_hands_the_registry_s_token_to_the_publish_command(
        self, tmp_path: Path
    ) -> None:
        job = yaml.safe_load(_sync(DeploysPypiWithToken, tmp_path)[CD])["jobs"]["deploy-pypi"]

        assert _step(job, "publish")["env"] == {"UV_PUBLISH_TOKEN": "${{ secrets.PYPI_TOKEN }}"}

    def test_the_build_of_what_gets_published_restores_no_cache(self, tmp_path: Path) -> None:
        text = _sync(DeploysToPypiAndCrates, tmp_path)[BUILD_WORKFLOW]

        assert "actions/cache" not in text
        assert "cache: false" in text

    def test_each_tier_of_a_deploy_runs_in_one_job(self, tmp_path: Path) -> None:
        files = _sync(RecordsBakefileDeploys, tmp_path)
        jobs = yaml.safe_load(files[CD])["jobs"]
        (build,) = yaml.safe_load(files[BUILD_WORKFLOW])["jobs"].values()

        deploys = {
            name: [run for run in _job_scripts(job) if run.startswith("bake deploy")]
            for name, job in {**jobs, "build": build}.items()
            if "steps" in job
        }
        post_deploy = 'bake deploy --registry "$REGISTRY" --version "$VERSION" --tier post-deploy'
        assert {name: runs for name, runs in deploys.items() if runs} == {
            "build": [
                'bake deploy --registry pypi --version "$VERSION" --tier pre-deploy',
                'bake deploy --registry test-pypi --version "$VERSION" --tier pre-deploy',
            ],
            "check-deploy-pypi": [post_deploy],
            "check-deploy-test-pypi": [post_deploy],
        }

    def test_build_checks_the_files_before_it_hands_them_over(self, tmp_path: Path) -> None:
        (build,) = yaml.safe_load(_sync(PicksShippedPythonLib, tmp_path)[BUILD_WORKFLOW])[
            "jobs"
        ].values()

        names = [step["name"] for step in build["steps"]]
        start = names.index("build")
        assert names[start : start + 3] == ["build", "pre-deploy-pypi", "upload-dist"]
        assert _step(build, "pre-deploy-pypi")["env"] == {"VERSION": "${{ inputs.version }}"}

    @pytest.mark.parametrize(
        "space", [NoDeploys, DeploysToNpm, DryRunsPypiOnLabel, DeploysPypiFromOneJob]
    )
    def test_build_runs_no_pre_deploy_for_a_registry_one_job_deploys(
        self, tmp_path: Path, space: type[BaseSpace]
    ) -> None:
        assert "pre-deploy" not in _sync(space, tmp_path)[BUILD_WORKFLOW]

    def test_publish_step_none_deploys_from_one_job(self, tmp_path: Path) -> None:
        jobs = yaml.safe_load(_sync(DeploysPypiFromOneJob, tmp_path)[CD])["jobs"]

        job = jobs["deploy-pypi"]
        assert "check-deploy-pypi" not in jobs
        assert "environment" not in job
        assert _step(job, "deploy")["run"] == 'bake deploy --registry "$REGISTRY"'

    def test_the_upload_job_runs_the_publish_command_a_repo_overrides(self, tmp_path: Path) -> None:
        text = _sync(DeploysWithOwnPublishCommand, tmp_path)[CD]

        assert (
            "            - name: publish\n"
            "              run: |\n"
            "                  uv publish --dry-run\n"
            "                  uv publish\n"
            "\n"
        ) in text

    def test_the_upload_job_takes_the_auth_step_and_env_of_its_registry(
        self, tmp_path: Path
    ) -> None:
        files = _sync(DeploysPypiWithAuthAndEnv, tmp_path)
        jobs = yaml.safe_load(files[CD])["jobs"]
        (build,) = yaml.safe_load(files[BUILD_WORKFLOW])["jobs"].values()

        upload, check = jobs["deploy-pypi"], jobs["check-deploy-pypi"]
        names = [step["name"] for step in upload["steps"]]
        assert names[-3:] == ["npm-auth", "publish", "set-uploaded"]
        assert "npm-auth" not in [step["name"] for step in check["steps"]]
        env = {"UV_HTTP_TIMEOUT": "60"}
        assert _step(upload, "publish")["env"] == env
        assert _step(check, "post-deploy")["env"] == env
        assert _step(check, "check-deploy")["env"] == env
        assert _step(build, "pre-deploy-pypi")["env"] == {**env, "VERSION": "${{ inputs.version }}"}

    def test_a_deploy_step_no_job_would_run_fails_naming_it_and_the_ways_out(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        error = " ".join(sync_error(DeploysWithOwnStep, tmp_path, capsys).split())

        assert "registry 'pypi': no job would run deploy step announce" in error
        assert "deploy-pypi runs only the publish command of 'uv-publish'" in error
        assert 'give it at="pre-deploy" or at="post-deploy", or set publish_step=None' in error

    @pytest.mark.parametrize(
        "space",
        [
            DeploysWithOwnPreStep,
            DeploysWithOwnPostStep,
            DeploysWithOwnStepInTwoTiers,
            DeploysWithOwnStepFromOneJob,
            AddsPreDeployContext,
            RenamesPublishHelp,
        ],
    )
    def test_an_own_deploy_step_some_job_runs_syncs(
        self, tmp_path: Path, space: type[BaseSpace]
    ) -> None:
        assert "    deploy-pypi:\n" in _sync(space, tmp_path)[CD]

    @pytest.mark.parametrize(
        ("space", "override"),
        [
            (ReplacesPublishStep, "own step 'uv-publish'"),
            (RemovesPublishStep, "own step 'uv-publish'"),
            (OverridesUploadCommand, "own _upload_command"),
            (AddsDeployContext, "context 'signing'"),
        ],
    )
    def test_an_override_the_upload_job_would_miss_fails_naming_publish_command(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space: type[BaseSpace],
        override: str,
    ) -> None:
        error = " ".join(sync_error(space, tmp_path, capsys).split())

        assert f"registry 'pypi': deploy-pypi would skip this repo's {override}" in error
        assert "override publish_command on its Publisher instead" in error

    @pytest.mark.parametrize(
        ("space", "override"),
        [
            (OverridesPublishPhases, "own publish_phases"),
            (OverridesTheNpmWait, "own wait_until_served"),
        ],
    )
    def test_an_npm_override_the_upload_job_would_miss_fails(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space: type[BaseSpace],
        override: str,
    ) -> None:
        error = " ".join(sync_error(space, tmp_path, capsys).split())

        assert f"registry 'npm': deploy-npm would skip this repo's {override}" in error

    @pytest.mark.parametrize("space", [SplitsWithoutDist, SplitsWithoutPublisher])
    def test_a_registry_job_that_cannot_split_fails_naming_the_way_out(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, space: type[BaseSpace]
    ) -> None:
        error = " ".join(sync_error(space, tmp_path, capsys).split())

        assert "registry='pypi'" in error
        assert "a RegistryJob with publish_step='uv-publish'" in error
        assert "set publish_step=None to deploy from one job" in error

    @pytest.mark.parametrize(
        ("space", "registry"),
        [(DeploysWithoutPublishCommand, "pypi"), (SplitsWithoutALibrary, "checked")],
    )
    def test_a_split_registry_with_no_publish_command_fails_naming_it(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space: type[BaseSpace],
        registry: str,
    ) -> None:
        error = " ".join(sync_error(space, tmp_path, capsys).split())

        assert f"get_publisher('{registry}') must return a Publisher with a publish_command" in (
            error
        )


BARE_TEST = f"\n{CHECKS_BANNER}    test:\n        uses: $/.github/workflows/test.yml\n\n"
LINT_DOCS = """\
- name: lint-docs
  uses: company/docs-action@0123456789abcdef0123456789abcdef01234567 # v1.0.0
  env:
      DOCS_TOKEN: ${{ secrets.DOCS_TOKEN }}
"""


class BunOnFlow(ManagedFlow, BunSpace):
    zerv_flow = ZERV_FLOW


class PythonOnFlow(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonSpace):
    zerv_flow = ZERV_FLOW


class PythonWithoutSonar(ManagedFlow, CodecovSpace, PythonSpace):
    zerv_flow = ZERV_FLOW


class RustOnFlow(ManagedFlow, RustSpace):
    zerv_flow = ZERV_FLOW


class RustWithOwnNightlyStep(RustOnFlow):
    step_name: ClassVar[str] = "install-nightly-toolchain"

    def _get_ci_steps(self) -> dict[str, CiStep]:
        text = (
            f"- name: {self.step_name}\n"
            "  run: rustup toolchain install nightly --component rustfmt --component clippy\n"
        )
        step = CiStep("after_install", text, frozenset({"lint"}))
        return {**super()._get_ci_steps(), self.step_name: step}


class RustWithOwnNightlyStepOfAnotherName(RustWithOwnNightlyStep):
    step_name: ClassVar[str] = "nightly"


class PythonAndBunOnFlow(ManagedFlow, SonarQubeSpace, CodecovSpace, PythonSpace, BunSpace):
    zerv_flow = ZERV_FLOW


class LibWithOwnInstall(PicksShippedPythonLib):
    def _get_install_commands(self) -> list[str]:
        return ["uv sync --frozen"]


class LibWithTwoDefaultLegs(PicksShippedPythonLib):
    def _get_build_targets(self) -> list[BuildTarget]:
        return [BuildTarget("ubuntu-latest"), BuildTarget("windows-latest")]


class LibWithAndWithoutTarget(PicksShippedPythonLib):
    def _get_build_targets(self) -> list[BuildTarget]:
        return [BuildTarget("ubuntu-latest"), BuildTarget("macos-latest", "aarch64-apple-darwin")]


class LibWithNoLeg(PicksShippedPythonLib):
    def _get_build_targets(self) -> list[BuildTarget]:
        return []


class LibWithBuildStepAfterInstall(PicksShippedPythonLib):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        step = CiStep("after_install", "- name: warm\n  run: echo\n", frozenset({"build"}))
        return {**super()._get_ci_steps(), "warm": step}


class LibWithInstallStep(PicksShippedPythonLib):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        step = CiStep("install", "- name: warm\n  run: echo\n", frozenset({"test", "build"}))
        return {**super()._get_ci_steps(), "warm": step}


class PreCommitStepWithSecret(BunOnFlow):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        return {
            **super()._get_ci_steps(),
            "lint-docs": CiStep(
                "after_install", LINT_DOCS, frozenset({"lint"}), frozenset({"DOCS_TOKEN"})
            ),
        }


class StepEndingOnItsPin(BunOnFlow):
    hook: ClassVar[CiHook] = "after_test"

    def _get_ci_steps(self) -> dict[str, CiStep]:
        text = "- name: report\n  uses: company/report-action@v1\n"
        return {**super()._get_ci_steps(), "report": CiStep(self.hook, text, frozenset({"test"}))}


class StepEndingOnItsPinAfterInstall(StepEndingOnItsPin):
    hook: ClassVar[CiHook] = "after_install"


class RecordsBakefileDeploys(RootDeployEventsSpace, BakefileDeploys): ...


class RecordsOneJobPypi(RootDeployEventsSpace, DeploysPypiFromOneJob): ...


class RecordsCratesDeploys(RootDeployEventsSpace, DeploysToCrates): ...


class RecordsBakefileDeploysAsUnit(
    RootDeployEventsSpace, UnitDeployEventsSpace, BakefileDeploys
): ...


class UnitOfBakefileDeploys(UnitDeployEventsSpace, BakefileDeploys): ...


class RecordsNpmDeploys(RootDeployEventsSpace, DeploysToNpmRegistries): ...


class RecordsNoCratesDeploys(RecordsCratesDeploys):
    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        jobs = super()._get_registry_jobs()
        return {**jobs, "crates": replace(jobs["crates"], records_events=False)}


class RecordsCratesDryRun(RootDeployEventsSpace, DryRunsCratesOnLabel): ...


class RecordsFromDevelop(RecordsBakefileDeploys):
    release_branch = "develop"


class RecordsNoDeploys(RootDeployEventsSpace, NoDeploys): ...


class RecordsWithSecurity(RootDeployEventsSpace, SecurityGitHubActionsSpace, BakefileDeploys): ...


class SecurityWithDeploys(SecurityGitHubActionsSpace, BakefileDeploys): ...


class RecordsServiceDeploys(RecordsBakefileDeploys):
    service_name: str | None = "api"


class RecordsFolderDeploys(RecordsBakefileDeploys):
    def _get_deploy_unit(self) -> str:
        return "services/api"


class RecordsInvalidServiceDeploys(RecordsBakefileDeploys):
    service_name: str | None = "my api"


class RecordsEverywhere(RootDeployEventsSpace, DeploysEverywhere): ...


class RecordsServiceEverywhere(RecordsEverywhere):
    service_name: str | None = "api"


class RecordsShownCiDeploy(RootDeployEventsSpace, ShowsCiDeploy): ...


class FlowRecordsWithoutDeploying(FlowOnly):
    def _records_deploy_events(self) -> bool:
        return True


REGRESSED_IN_WORKFLOW = ".github/workflows/regressed-in.yml"
DEPLOY_REPORT_WORKFLOW = ".github/workflows/deploy-report.yml"
EVENTS_WHY = "deploy and check-deploy push their deploy events to the storage branch"


def _check_deploy_jobs_of(workflow: dict) -> dict[str, dict]:
    jobs = workflow["jobs"].items()
    return {name: job for name, job in jobs if name.startswith("check-deploy-")}


def _step(job: dict, name: str) -> dict:
    (step,) = [step for step in job["steps"] if step.get("name") == name]
    return step


class TestMergeWithNothingToRelease:
    def test_cd_queues_the_run_of_every_merge(self, tmp_path: Path) -> None:
        cd = yaml.safe_load(_sync(FlowOnly, tmp_path)[CD])

        assert cd["concurrency"] == {
            "group": "cd-caller-${{ github.ref }}",
            "cancel-in-progress": False,
            "queue": "max",
        }

    def test_cd_computes_a_version_only_for_a_released_commit(self, tmp_path: Path) -> None:
        cd = yaml.safe_load(_sync(FlowOnly, tmp_path)[CD])

        assert cd["jobs"]["zerv-versioning"]["if"] == (
            "${{ needs.semantic-release.outputs.new_release_version != '' }}"
        )

    def test_a_cd_deploy_with_no_build_and_no_version_skips_with_versioning(
        self, tmp_path: Path
    ) -> None:
        files = _sync(DeploysPlainWithVersioning, tmp_path)

        assert yaml.safe_load(files[CD])["jobs"]["deploy-plain"]["needs"] == [
            "check-trust",
            "zerv-versioning",
        ]
        assert yaml.safe_load(files[CI])["jobs"]["deploy-plain"]["needs"] == "check-trust"


class TestDeployEvents:
    @pytest.mark.parametrize("path", [CI, CD])
    def test_each_deploy_job_may_push_its_events_and_uploads_none(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(RecordsBakefileDeploys, tmp_path)[path]
        workflow = yaml.safe_load(text)

        jobs = _check_deploy_jobs_of(workflow)
        assert len(jobs) == 2
        for job in jobs.values():
            assert job["permissions"]["contents"] == "write"
            assert [step["name"] for step in job["steps"]][-1] != "upload-deploy-event"
        assert f"contents: write # {EVENTS_WHY}" in text
        assert "deploy-event" not in text

    @pytest.mark.parametrize("path", [CI, CD])
    def test_each_deploy_step_may_look_up_pull_requests_through_gh(
        self, tmp_path: Path, path: str
    ) -> None:
        workflow = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path)[path])

        for job in _check_deploy_jobs_of(workflow).values():
            assert job["permissions"]["pull-requests"] == "read"
            assert _step(job, "post-deploy")["env"]["GH_TOKEN"] == "${{ github.token }}"
            assert "GH_TOKEN" not in _step(job, "check-deploy").get("env", {})

    def test_an_invalid_unit_fails_the_sync_naming_the_fix(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        error = " ".join(sync_error(RecordsInvalidServiceDeploys, tmp_path, capsys).split())

        assert "'my api' is not a valid Deploy unit" in error
        assert "Set service_name on the bakebook, or deploy_units= on its SubBakebook" in error

    @pytest.mark.parametrize(
        ("space", "unit"),
        [
            (BakefileDeploys, None),
            (RecordsBakefileDeploys, "default"),
            (FlowRecordsWithoutDeploying, "default"),
        ],
    )
    def test_deploy_jobs_upload_under_the_root_bakebook_s_unit(
        self, space: type[ZervFlowGitHubActionsSpace], unit: str | None
    ) -> None:
        assert space()._deploy_job_unit() == unit

    @pytest.mark.parametrize(
        ("space", "units"),
        [
            (RecordsEverywhere, {"default", "env"}),
            (RecordsServiceEverywhere, {"api"}),
            (RecordsShownCiDeploy, {"default"}),
            (RecordsNoDeploys, {"default"}),
        ],
    )
    def test_the_units_are_the_deploy_sections_the_flow_shows(
        self, space: type[RootDeployEventsSpace], units: set[str]
    ) -> None:
        assert space()._get_deploy_units() == units

    def test_a_flow_with_no_deploy_section_adds_no_unit(self) -> None:
        assert FlowOnly()._get_flow_deploy_units() == set()

    @pytest.mark.parametrize("path", [CI, CD])
    def test_deploy_jobs_check_out_the_full_history_without_blobs(
        self, tmp_path: Path, path: str
    ) -> None:
        workflow = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path)[path])

        for job in _check_deploy_jobs_of(workflow).values():
            assert _step(job, "checkout")["with"] == FULL_HISTORY_CHECKOUT

    def test_a_deploy_job_passes_the_version_so_its_event_names_it(self, tmp_path: Path) -> None:
        cd = yaml.safe_load(_sync(RecordsOneJobPypi, tmp_path)[CD])

        deploy = _step(cd["jobs"]["deploy-pypi"], "deploy")
        assert deploy["run"] == 'bake deploy --registry "$REGISTRY" --version "$VERSION"'

    @pytest.mark.parametrize("path", [CI, CD])
    def test_ci_and_cd_hold_no_record_job(self, tmp_path: Path, path: str) -> None:
        recorded = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path / "in")[path])
        plain = yaml.safe_load(_sync(BakefileDeploys, tmp_path / "out")[path])

        assert set(recorded["jobs"]) == set(plain["jobs"])

    def test_the_report_runs_a_manual_run_only_from_the_release_branch(
        self, tmp_path: Path
    ) -> None:
        report = yaml.safe_load(_sync(RecordsFromDevelop, tmp_path)[DEPLOY_REPORT_WORKFLOW])

        assert report["jobs"]["deploy-report"]["if"] == (
            f"${{{{ ({NOT_BY_HAND} || github.ref == 'refs/heads/develop') && {OWN_REPO} }}}}"
        )

    def test_the_report_runs_monthly_and_a_manual_run_takes_its_month_from_env(
        self, tmp_path: Path
    ) -> None:
        report = yaml.safe_load(_sync(RecordsFromDevelop, tmp_path)[DEPLOY_REPORT_WORKFLOW])

        month = report[True]["workflow_dispatch"]["inputs"]["month"]
        assert (month["type"], month["required"], month["default"]) == ("string", False, "")
        assert report[True]["schedule"] == [{"cron": "0 6 1,15 * *"}]
        assert _step(report["jobs"]["deploy-report"], "deploy-report") == {
            "name": "deploy-report",
            "env": {"MONTH": "${{ inputs.month }}"},
            "run": 'bake deploy-report --prune ${MONTH:+--month "$MONTH"}',
        }

    def test_a_dry_run_deploy_job_records_nothing_so_holds_no_write(self, tmp_path: Path) -> None:
        ci = yaml.safe_load(_sync(RecordsCratesDryRun, tmp_path)[CI])

        job = ci["jobs"]["deploy-crates"]
        assert job["permissions"].get("contents", "read") == "read"
        assert "pull-requests" not in job["permissions"]

    @pytest.mark.parametrize("path", [CI, CD])
    def test_a_rehearsal_job_records_nothing_so_holds_no_write_and_no_token(
        self, tmp_path: Path, path: str
    ) -> None:
        jobs = yaml.safe_load(_sync(RecordsNpmDeploys, tmp_path)[path])["jobs"]

        rehearsal = jobs["deploy-local-npm"]
        assert rehearsal["permissions"] == {"contents": "read"}
        assert "github.token" not in str(rehearsal)
        assert _step(rehearsal, "deploy")["run"] == (
            'bake deploy --registry "$REGISTRY" --version "$VERSION"'
        )
        assert jobs["check-deploy-npm"]["permissions"]["contents"] == "write"

    def test_a_repo_turns_recording_off_for_one_registry(self, tmp_path: Path) -> None:
        files = _sync(RecordsNoCratesDeploys, tmp_path)

        job = yaml.safe_load(files[CD])["jobs"]["check-deploy-crates"]
        assert job["permissions"] == {"contents": "read"}
        assert "env" not in _step(job, "post-deploy")
        assert DEPLOY_REPORT_WORKFLOW in files

    @pytest.mark.parametrize("path", [REGRESSED_IN_WORKFLOW, DEPLOY_REPORT_WORKFLOW])
    @pytest.mark.parametrize(("standalone", "installs"), [(False, True), (True, False)])
    def test_only_a_project_level_bakebook_installs_the_project_before_bake_runs(
        self, tmp_path: Path, path: str, standalone: bool, installs: bool
    ) -> None:
        header = '# /// script\n# dependencies = ["bakefile"]\n# ///\n' if standalone else ""
        bakefile = tmp_path / "bakefile.py"
        bakefile.write_text(f"{header}from bakelib import PythonSpace\n")
        with in_project(tmp_path):
            get_current_context().obj.bakefile_path = bakefile
            RecordsBakefileDeploys().managed_content_sync()
        files = files_of(tmp_path)

        (job,) = yaml.safe_load(files[path])["jobs"].values()
        steps = [step["name"] for step in job["steps"]]
        assert ("install-dependencies" in steps) is installs
        assert "setup-mise" in steps
        assert "uv sync --all-extras --all-groups --frozen" in files[LEG_WORKFLOW]

    def test_the_regressed_in_check_reads_the_pull_request_from_env(self, tmp_path: Path) -> None:
        workflow = yaml.safe_load(_sync(RecordsBakefileDeploys, tmp_path)[REGRESSED_IN_WORKFLOW])

        assert workflow[True]["pull_request"]["types"] == [
            "opened",
            "edited",
            "synchronize",
            "reopened",
        ]
        assert workflow["permissions"] == {"contents": "read"}
        check = _step(workflow["jobs"]["regressed-in"], "check-regressed-in")
        assert check == {
            "name": "check-regressed-in",
            "env": {
                "PR_TITLE": "${{ github.event.pull_request.title }}",
                "PR_NUMBER": "${{ github.event.pull_request.number }}",
                "PR_BODY": "${{ github.event.pull_request.body }}",
            },
            "run": "bake check-regressed-in",
        }

    @pytest.mark.parametrize(
        ("opted_in", "not_opted_in"),
        [
            (RecordsBakefileDeploys, BakefileDeploys),
            (RecordsCratesDeploys, DeploysToCrates),
            (RecordsBakefileDeploys, UnitOfBakefileDeploys),
        ],
    )
    def test_not_opted_in_renders_no_event_wiring(
        self, tmp_path: Path, opted_in: type[BaseSpace], not_opted_in: type[BaseSpace]
    ) -> None:
        recorded = _sync(opted_in, tmp_path / "in")
        files = _sync(not_opted_in, tmp_path / "out")

        assert set(recorded) - set(files) == {REGRESSED_IN_WORKFLOW, DEPLOY_REPORT_WORKFLOW}
        for path in _workflows(files):
            assert EVENTS_WHY not in files[path]
            assert "blob:none" not in files[path]

    # the flow reads its opt-in from the repo side, so listing the unit side too changes nothing
    def test_a_bakebook_listing_both_spaces_renders_as_the_root_space_alone(
        self, tmp_path: Path
    ) -> None:
        both = _sync(RecordsBakefileDeploysAsUnit, tmp_path / "both")

        assert both == _sync(RecordsBakefileDeploys, tmp_path / "root")

    # the orphan storage branch holds no workflow file, so a push to it starts no workflow
    def test_security_scans_every_branch_the_storage_branch_included(self, tmp_path: Path) -> None:
        recorded = _sync(RecordsWithSecurity, tmp_path / "in")[SECURITY_WORKFLOW]

        assert recorded == _sync(SecurityWithDeploys, tmp_path / "out")[SECURITY_WORKFLOW]
        assert yaml.safe_load(recorded)[True]["push"] is None


def _runs(workflow: str) -> dict[str, str]:
    (job,) = yaml.safe_load(workflow)["jobs"].values()
    return {step["name"]: step.get("run", "") for step in job["steps"]}


class TestNightlyRust:
    def test_the_lint_job_installs_nightly_with_rustfmt_and_clippy_before_lint(
        self, tmp_path: Path
    ) -> None:
        runs = _runs(_sync(RustOnFlow, tmp_path)[LINT_WORKFLOW])

        assert runs["install-nightly-toolchain"] == (
            "rustup toolchain install nightly --profile minimal "
            "--component rustfmt --component clippy --no-self-update"
        )
        names = list(runs)
        assert (
            names.index("setup-mise")
            < names.index("install-nightly-toolchain")
            < names.index("run-lint")
        )

    def test_no_job_but_lint_installs_nightly(self, tmp_path: Path) -> None:
        files = _sync(DeploysToPypiAndCrates, tmp_path)

        assert [path for path in sorted(_workflows(files)) if "nightly" in files[path]] == [
            LINT_WORKFLOW
        ]

    def test_a_repo_without_rust_installs_no_nightly(self, tmp_path: Path) -> None:
        files = _sync(PythonAndBunOnFlow, tmp_path)

        assert not [path for path in _workflows(files) if "nightly" in files[path]]

    @pytest.mark.parametrize(
        ("space_cls", "nightly_steps"),
        [
            (RustWithOwnNightlyStep, ["install-nightly-toolchain"]),
            (RustWithOwnNightlyStepOfAnotherName, ["install-nightly-toolchain", "nightly"]),
        ],
    )
    def test_a_repo_that_already_adds_the_step_keeps_its_own(
        self, tmp_path: Path, space_cls: type[BaseSpace], nightly_steps: list[str]
    ) -> None:
        runs = _runs(_sync(space_cls, tmp_path)[LINT_WORKFLOW])

        assert [name for name, run in runs.items() if "nightly" in run] == nightly_steps
        assert runs[nightly_steps[-1]] == (
            "rustup toolchain install nightly --component rustfmt --component clippy"
        )


class TestSharedWorkflows:
    def test_an_after_test_step_goes_under_the_last_check_with_a_blank_line_above(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        assert (
            "              run: bake test --tier unit\n\n            - name: upload-coverage\n"
            in files[LEG_WORKFLOW]
        )
        assert (
            "                      -Dsonar.rust.clippy.enabled=false\n\n    # additional jobs\n"
        ) in files[LEG_WORKFLOW]

    def test_an_after_test_step_that_ends_on_its_pin_is_refused_naming_the_steps_block(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(StepEndingOnItsPin, tmp_path, capsys)

        assert "editable block 'test_steps' needs fixed text that is not blank" in err
        assert "'pin_test_company_report_action'" in err

    def test_a_step_that_ends_on_its_pin_at_an_earlier_hook_renders(self, tmp_path: Path) -> None:
        text = _sync(StepEndingOnItsPinAfterInstall, tmp_path)[TEST_WORKFLOW]

        assert (
            "              uses: company/report-action@v1\n\n            - name: run-tests" in text
        )

    def test_a_bun_project_gets_test_and_lint_that_install_with_bun(self, tmp_path: Path) -> None:
        files = _sync(BunOnFlow, tmp_path)

        for path in (TEST_WORKFLOW, LINT_WORKFLOW):
            assert "run: bun install --frozen-lockfile --ignore-scripts\n" in files[path]
            assert "uv sync" not in files[path]
        assert "~/.bun/install/cache\n" in files[TEST_WORKFLOW]
        assert "hashFiles('bun.lock', 'package.json')" in files[TEST_WORKFLOW]

    def test_a_bun_project_passes_and_declares_no_secrets(self, tmp_path: Path) -> None:
        files = _sync(BunOnFlow, tmp_path)

        assert BARE_TEST in files[CI]
        assert BARE_TEST in files[CD]
        assert "secrets" not in files[TEST_WORKFLOW]

    def test_a_python_project_passes_and_declares_no_secrets(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        assert files[CI].endswith(SHIPPED_TEST_AND_LINT)
        assert "secrets" not in files[TEST_WORKFLOW] + files[LEG_WORKFLOW]

    def test_a_python_project_scans_with_sonar_by_oidc_with_no_stored_token(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        assert "SONAR_TOKEN" not in files[CI] + files[CD] + files[LEG_WORKFLOW]
        assert (
            "              uses: SonarSource/sonarqube-auth-action@"
            "b372e2c2930aadfcc4f4399446da1e12772709ad # v1.2.0\n"
            "\n"
            "            - name: sonarqube-scan\n"
            f"              if: ${{{{ {ON_TARGET_LEG} }}}}\n"
        ) in files[LEG_WORKFLOW]
        for path in (LEG_WORKFLOW, TEST_WORKFLOW, CI, CD):
            grants = [line for line in files[path].splitlines() if "id-token: write #" in line]
            assert len(grants) == 1
            assert SONAR_OIDC in grants[0]

    def test_without_sonarqube_space_no_file_names_its_step_or_permission(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PythonWithoutSonar, tmp_path)

        assert SONAR_OIDC not in "".join(files.values())
        assert "sonarqube" not in files[LEG_WORKFLOW]
        assert "upload-coverage-reports-to-codecov" in files[LEG_WORKFLOW]

    def test_codecov_uploads_by_oidc_with_id_token_granted_to_the_report_job_and_its_callers(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PythonWithoutSonar, tmp_path)
        grant = "            id-token: write # upload coverage to Codecov by OIDC\n"

        caller = f"    test:\n        permissions:\n            contents: read\n{grant}"

        assert "use_oidc: true\n" in files[LEG_WORKFLOW]
        assert "CODECOV_TOKEN" not in files[CI] + files[CD] + files[LEG_WORKFLOW]
        assert files[LEG_WORKFLOW].count(grant) == 1
        assert files[TEST_WORKFLOW].count(grant) == 1
        assert caller in files[CI]
        assert caller in files[CD]

    def test_the_test_cache_key_has_the_matrix_axes_of_the_stack(self, tmp_path: Path) -> None:
        python = _sync(PythonOnFlow, tmp_path / "python")[LEG_WORKFLOW]
        bun = _sync(BunOnFlow, tmp_path / "bun")[TEST_WORKFLOW]

        assert "${{ runner.os }}-${{ matrix.python-version }}\n" in python
        assert "${{ runner.os }}\n" in bun

    def test_two_stacks_install_both_in_one_step(self, tmp_path: Path) -> None:
        files = _sync(PythonAndBunOnFlow, tmp_path)

        for path in (LEG_WORKFLOW, LINT_WORKFLOW):
            assert (
                "              run: |\n"
                "                  bun install --frozen-lockfile --ignore-scripts\n"
                "                  uv sync --all-extras --all-groups --frozen\n"
            ) in files[path]

    def test_the_deploy_job_build_and_the_checks_install_through_the_install_commands(
        self, tmp_path: Path
    ) -> None:
        files = _sync(LibWithOwnInstall, tmp_path)

        for path in (LEG_WORKFLOW, LINT_WORKFLOW, BUILD_WORKFLOW, CD):
            assert "run: uv sync --frozen\n" in files[path]
            assert "--all-extras" not in files[path]

    def test_build_gives_the_artifact_id_of_each_leg_in_one_output(self, tmp_path: Path) -> None:
        build = yaml.safe_load(_sync(TwoLegsToPypi, tmp_path)[BUILD_WORKFLOW])

        # a later leg overwrites an output that an earlier one set, so each leg fills its own
        assert build["jobs"]["build"]["outputs"] == {
            f"dist_{leg}": f"${{{{ strategy.job-index == {leg} "
            "&& steps.upload-dist.outputs.artifact-id || '' }}"
            for leg in (0, 1)
        }
        assert build[True]["workflow_call"]["outputs"]["dist_artifact_ids"]["value"] == (
            "${{ jobs.build.outputs.dist_0 }},${{ jobs.build.outputs.dist_1 }}"
        )

    def test_build_sets_up_mise_with_its_cache_off(self, tmp_path: Path) -> None:
        build = yaml.safe_load(_sync(TwoLegsToPypi, tmp_path)[BUILD_WORKFLOW])

        steps = {step["name"]: step for step in build["jobs"]["build"]["steps"]}
        assert steps["setup-mise"]["with"] == {"cache": False}

    def test_two_legs_with_no_target_fail_naming_the_artifact_clash(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(LibWithTwoDefaultLegs, tmp_path, capsys)

        assert "_get_build_targets() lists target 'none' twice" in err

    def test_legs_with_and_without_a_target_fail_since_every_leg_passes_target(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(LibWithAndWithoutTarget, tmp_path, capsys)

        assert "_get_build_targets() mixes legs with and without a target" in err

    def test_no_build_leg_fails(self, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
        err = sync_error(LibWithNoLeg, tmp_path, capsys)

        assert "_get_build_targets() returns no build leg" in err

    def test_a_build_step_at_another_hook_fails_naming_the_step(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(LibWithBuildStepAfterInstall, tmp_path, capsys)

        assert "CI step 'warm': build.yml takes a step only at the install hook" in err

    @pytest.mark.parametrize("path", [LEG_WORKFLOW, BUILD_WORKFLOW])
    def test_a_step_at_the_install_hook_runs_before_the_install(
        self, tmp_path: Path, path: str
    ) -> None:
        files = _sync(LibWithInstallStep, tmp_path)

        assert (
            "            - name: warm\n"
            "              run: echo\n\n"
            "            - name: install-dependencies\n"
        ) in files[path]

    def test_a_step_pinned_and_with_a_secret_reaches_only_its_workflow(
        self, tmp_path: Path
    ) -> None:
        files = _sync(PreCommitStepWithSecret, tmp_path)

        assert "lint-docs" not in files[TEST_WORKFLOW]
        assert "            - name: lint-docs\n              uses: " in files[LINT_WORKFLOW]
        assert "    secrets:\n            DOCS_TOKEN:\n" in files[LINT_WORKFLOW]
        assert "            DOCS_TOKEN: ${{ secrets.DOCS_TOKEN }}\n" in files[CI]
        assert BARE_TEST in files[CI]

    def test_a_step_pin_is_an_editable_block_named_after_the_job(self, tmp_path: Path) -> None:
        _sync(PreCommitStepWithSecret, tmp_path)
        text = (tmp_path / LINT_WORKFLOW).read_text()
        bumped = text.replace("01234567 # v1.0.0", "fedcba98 # v1.1.0")
        (tmp_path / LINT_WORKFLOW).write_text(bumped)

        _sync(PreCommitStepWithSecret, tmp_path)

        assert "fedcba98 # v1.1.0" in (tmp_path / LINT_WORKFLOW).read_text()
        editable = _lock(tmp_path, LINT_WORKFLOW)["editable"]
        assert list(editable) == ["pin_lint_company_docs_action"]


READ_REPO = {"contents": "read"}
READ_ONLY_KEYS = "permissions:\n    contents: read\n"
REPORT_ONLY: frozenset[CiWorkflow] = frozenset({"report"})
PUBLISH_RESULTS = "- name: publish-results\n  run: echo\n"


class PythonWithoutReports(ManagedFlow, PythonSpace):
    zerv_flow = ZERV_FLOW


class PythonInFolder(PythonOnFlow):
    python_project_dir = "python"


class BunWithReport(BunOnFlow):
    hook: ClassVar[CiHook] = "after_test"
    workflows: ClassVar[frozenset[CiWorkflow]] = REPORT_ONLY
    access: ClassVar[TokenAccess] = "write"
    report_files: ClassVar[frozenset[str]] = frozenset()

    def _get_ci_steps(self) -> dict[str, CiStep]:
        step = CiStep(
            self.hook,
            PUBLISH_RESULTS,
            self.workflows,
            permissions={"checks": TokenPermission(self.access, "publish the results")},
        )
        return {**super()._get_ci_steps(), "publish-results": step}

    def _get_ci_report_files(self) -> set[str]:
        return {*super()._get_ci_report_files(), *self.report_files}


class BunWithTwoReportFiles(BunWithReport):
    report_files = frozenset({"web/lcov.info", "web/junit/unit.xml"})


class BunReportsAfterInstall(BunWithReport):
    hook = "after_install"


class BunWritesInTest(BunWithReport):
    workflows = frozenset({"test"})


class BunWritesInLint(BunWithReport):
    hook = "after_install"
    workflows = frozenset({"lint"})


class BunReadsInTest(BunWithReport):
    workflows = frozenset({"test"})
    access = "read"


class PythonWithOwnTestLeg(PythonOnFlow):
    zerv_flow = ZervFlowJobs(
        ci=ZERV_FLOW.ci,
        cd=ZERV_FLOW.cd,
        workflows={**ZERV_WORKFLOWS, LEG_WORKFLOW: ManagedFile.from_text("name: own-leg\n")},
    )


def _flow_with_test_job(job: ZervFlowJob) -> ZervFlowJobs:
    return ZervFlowJobs(
        ci=replace(ZERV_FLOW.ci, checks=[job, ZERV_LINT]),
        cd=replace(ZERV_FLOW.cd, checks=[job, ZERV_LINT]),
        workflows=ZERV_WORKFLOWS,
    )


OWN_CALL = 'uses: $/.github/workflows/test.yml\nwith:\n    python_versions: "[]"\n'


class PythonWithOwnTestCaller(PythonOnFlow):
    zerv_flow = _flow_with_test_job(ZervFlowJob("test", OWN_CALL))


class PythonWithOwnTestCallerThatReports(PythonOnFlow):
    call: ClassVar[str] = (
        "permissions:\n    contents: read\n    id-token: write\n"
        f"needs: check-trust\n{OWN_CALL}    report: ${{{{ {TRUSTED} }}}}\n"
    )
    zerv_flow = _flow_with_test_job(ZervFlowJob("test", call))


class PythonGatesTest(PythonOnFlow):
    gate: ClassVar[str] = ""
    added: ClassVar[str] = ""

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        checks = jobs.ci.checks
        test = checks.jobs[checks.index("test")]
        checks.jobs[checks.index("test")] = replace(test, text=self.gate + test.text + self.added)
        return jobs


class PythonWithRenamedTestCaller(PythonOnFlow):
    zerv_flow = _flow_with_test_job(ZervFlowJob("unit", ZERV_TEST.text))


class PythonWithOwnTestJob(PythonOnFlow):
    zerv_flow = _flow_with_test_job(
        ZervFlowJob(
            "test", "runs-on: ubuntu-26.04\nsteps:\n    - name: test\n      run: make test\n"
        )
    )


class PythonWithInputs(PythonOnFlow):
    inputs: ClassVar[dict[str, str]] = {"shard": "type: number\ndefault: 1\n"}

    def _get_ci_test_inputs(self) -> dict[str, str]:
        return {**super()._get_ci_test_inputs(), **self.inputs}

    def _get_ci_steps(self) -> dict[str, CiStep]:
        reads = CiStep(
            "after_install",
            "- name: shard\n  env:\n      SHARD: ${{ inputs.shard }}\n  run: echo\n",
            frozenset({"test"}),
        )
        return {**super()._get_ci_steps(), "shard": reads}


class PythonWithReservedInput(PythonWithInputs):
    inputs: ClassVar[dict[str, str]] = {"artifact": "type: string\n"}


class PythonWithUntypedInput(PythonWithInputs):
    inputs: ClassVar[dict[str, str]] = {"shard": "default: 1\n"}


class PythonWithReportSecret(PythonOnFlow):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        step = CiStep("after_test", PUBLISH_RESULTS, REPORT_ONLY, frozenset({"CHAT_TOKEN"}))
        return {**super()._get_ci_steps(), "publish-results": step}


def _steps(files: dict[str, str], path: str, job: str) -> dict[str, dict]:
    return {step["name"]: step for step in yaml.safe_load(files[path])["jobs"][job]["steps"]}


def _place_coverage(
    files: dict[str, str], tmp_path: Path, saved: dict[str, str], *, target: str = "true"
) -> tuple[subprocess.CompletedProcess[str], Path]:
    step = _steps(files, LEG_WORKFLOW, "report")["place-coverage"]
    assert step["env"]["TARGET"] == "${{ needs.test.outputs.target }}"
    downloaded = tmp_path / "downloaded"
    downloaded.mkdir(exist_ok=True)
    for name, text in saved.items():
        (downloaded / name).parent.mkdir(parents=True, exist_ok=True)
        (downloaded / name).write_text(text)
    checkout = tmp_path / "checkout"
    checkout.mkdir(exist_ok=True)
    subprocess.run(["git", "init", "--quiet"], cwd=checkout, check=True)
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        cwd=checkout,
        env={
            "PATH": os.environ["PATH"],
            **step["env"],
            "DOWNLOADED": str(downloaded),
            "TARGET": target,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return result, checkout


class TestReport:
    @pytest.mark.parametrize("space_cls", [PythonOnFlow, PythonAndBunOnFlow, BunWithReport])
    def test_no_job_that_runs_the_project_s_code_holds_a_write_right(
        self, tmp_path: Path, space_cls: type[BaseSpace]
    ) -> None:
        files = _sync(space_cls, tmp_path)

        for path in (TEST_WORKFLOW, LEG_WORKFLOW, LINT_WORKFLOW):
            workflow = yaml.safe_load(files[path])
            assert workflow["permissions"] == READ_REPO
            runs_code = {
                name: job.get("permissions", READ_REPO)
                for name, job in workflow["jobs"].items()
                if "uses" not in job and name != "report"
            }
            assert all(rights == READ_REPO for rights in runs_code.values())
        # the caller grants the report's rights, so the job that runs the tests gives them up itself
        assert yaml.safe_load(files[LEG_WORKFLOW])["jobs"]["test"]["permissions"] == READ_REPO
        for path in (CI, CD):
            assert "permissions" not in yaml.safe_load(files[path])["jobs"]["lint"]

    def test_each_matrix_entry_calls_the_leg_with_its_own_values(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        jobs = yaml.safe_load(files[TEST_WORKFLOW])["jobs"]
        assert list(jobs) == ["test"]
        assert jobs["test"]["strategy"]["fail-fast"] is False
        assert jobs["test"]["uses"] == "$/.github/workflows/test-leg.yml"
        assert jobs["test"]["with"] == {
            "matrix": "${{ toJson(matrix) }}",
            "artifact": "coverage-${{ strategy.job-index }}",
            "target": "${{ matrix.python-version == inputs.target_python_version }}",
            "report": "${{ inputs.report }}",
            "upload_coverage": "${{ inputs.upload_coverage }}",
        }

    def test_each_report_waits_for_its_own_test_alone_on_linux(self, tmp_path: Path) -> None:
        jobs = yaml.safe_load(_sync(PythonOnFlow, tmp_path)[LEG_WORKFLOW])["jobs"]

        assert list(jobs) == ["test", "report"]
        assert jobs["test"]["runs-on"] == "${{ matrix.os }}"
        assert jobs["test"]["strategy"]["matrix"] == {
            "include": "${{ fromJson(format('[{0}]', inputs.matrix)) }}"
        }
        assert jobs["test"]["name"] == "test (${{ matrix.os }}, ${{ matrix.python-version }})"
        assert jobs["report"]["name"] == (
            "report (${{ fromJson(inputs.matrix).os }}, "
            "${{ fromJson(inputs.matrix).python-version }})"
        )
        assert jobs["report"]["needs"] == "test"
        assert jobs["report"]["if"] == "${{ inputs.report }}"
        assert jobs["report"]["runs-on"].startswith("ubuntu-")

    def test_a_kind_s_caller_under_another_name_gets_the_same_lines(self, tmp_path: Path) -> None:
        files = _sync(PythonWithRenamedTestCaller, tmp_path)

        renamed = SHIPPED_TEST.replace("    test:\n", "    unit:\n")
        assert renamed in files[CI]
        assert renamed in files[CD]

    def test_a_kind_s_own_caller_that_grants_the_rights_is_kept(self, tmp_path: Path) -> None:
        files = _sync(PythonWithOwnTestCallerThatReports, tmp_path)

        call = f"    test:\n{indent(PythonWithOwnTestCallerThatReports.call, ' ' * 8)}"
        assert call in files[CI]
        assert call in files[CD]

    @pytest.mark.parametrize(
        ("gate", "added", "key"),
        [
            ("needs: gate # the label\nif: ${{ needs.gate.outputs.run }}\n", "", "needs"),
            ("'needs' :\n    # why\n    - gate\n", "", "needs"),
            ("permissions:\n    packages: read\n", "", "permissions"),
            ("", "with:\n    upload_coverage: false\n", "with"),
        ],
        ids=["needs", "quoted-needs", "permissions", "with"],
    )
    def test_an_override_that_writes_a_key_a_second_time_fails_naming_the_key(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, gate: str, added: str, key: str
    ) -> None:
        space_cls = type("Gated", (PythonGatesTest,), {"gate": gate, "added": added})

        err = sync_error(space_cls, tmp_path, capsys)

        assert f"zerv flow ci: job 'test' has the key '{key}' more than once" in err
        assert "`_get_zerv_flow_jobs()`" in err

    def test_a_kind_s_own_caller_without_them_fails_naming_the_lines_to_add(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(PythonWithOwnTestCaller, tmp_path, capsys)

        assert "zerv flow ci: job 'test' calls .github/workflows/test.yml with its own text" in err
        assert (
            "permissions: contents: read id-token: write needs: check-trust "
            f"with: report: ${{{{ {TRUSTED} }}}}"
        ) in err

    def test_a_test_job_that_calls_no_test_yml_is_left_as_it_is(self, tmp_path: Path) -> None:
        files = _sync(PythonWithOwnTestJob, tmp_path)

        assert yaml.safe_load(files[CI])["jobs"]["test"]["steps"] == [
            {"name": "test", "run": "make test"}
        ]

    def test_a_repo_keeps_its_own_codecov_cli_version(self, tmp_path: Path) -> None:
        _sync(PythonOnFlow, tmp_path)
        workflow = tmp_path / LEG_WORKFLOW
        text, edits = re.subn(r"(?<= version: )v[\d.]+", "v99.0.0", workflow.read_text())
        workflow.write_text(text)

        steps = _steps(_sync(PythonOnFlow, tmp_path), LEG_WORKFLOW, "report")

        assert edits == 1
        assert steps["upload-coverage-reports-to-codecov"]["with"]["version"] == "v99.0.0"

    def test_a_repo_keeps_its_own_check_trust_runner_and_timeout(self, tmp_path: Path) -> None:
        _sync(PythonOnFlow, tmp_path)
        workflow = tmp_path / CI
        own = CHECK_TRUST.replace("ubuntu-26.04", "own-runner").replace("minutes: 5", "minutes: 9")
        workflow.write_text(workflow.read_text().replace(CHECK_TRUST, own))

        assert own in _sync(PythonOnFlow, tmp_path)[CI]

    def test_report_runs_no_code_of_the_project(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path)
        steps = _steps(files, LEG_WORKFLOW, "report")

        assert list(steps) == [
            "checkout",
            "download-coverage",
            "place-coverage",
            "upload-coverage-reports-to-codecov",
            "sonarqube-auth",
            "sonarqube-scan",
        ]
        assert [name for name, step in steps.items() if "run" in step] == ["place-coverage"]
        assert steps["checkout"]["with"] == {"fetch-depth": 0, "persist-credentials": False}

    def test_each_report_takes_the_artifact_of_its_own_test_by_id(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        save = _steps(files, LEG_WORKFLOW, "test")["upload-coverage"]
        assert save["with"] == {
            "name": "${{ inputs.artifact }}",
            "path": "coverage.xml\n",
            "if-no-files-found": "error",
        }
        outputs = yaml.safe_load(files[LEG_WORKFLOW])["jobs"]["test"]["outputs"]
        assert outputs["coverage_artifact_id"] == (
            f"${{{{ steps.{save['id']}.outputs.artifact-id }}}}"
        )
        take = _steps(files, LEG_WORKFLOW, "report")["download-coverage"]
        assert take["with"]["artifact-ids"] == ("${{ needs.test.outputs.coverage_artifact_id }}")

    def test_sonar_scans_only_on_the_linux_leg_of_the_target_version(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        outputs = yaml.safe_load(files[LEG_WORKFLOW])["jobs"]["test"]["outputs"]
        assert outputs["target"] == "${{ inputs.target && runner.os == 'Linux' }}"
        steps = _steps(files, LEG_WORKFLOW, "report")
        gated = [name for name, step in steps.items() if ON_TARGET_LEG in step.get("if", "")]
        assert gated == ["sonarqube-auth", "sonarqube-scan"]

    def test_a_stack_with_no_target_axis_takes_the_linux_run_as_target(
        self, tmp_path: Path
    ) -> None:
        files = _sync(BunWithTwoReportFiles, tmp_path)

        call = yaml.safe_load(files[TEST_WORKFLOW])["jobs"]["test"]
        assert call["strategy"]["matrix"].keys() == {"os"}
        assert call["with"]["target"] is True
        legs = yaml.safe_load(files[LEG_WORKFLOW])["jobs"]
        assert legs["test"]["name"] == "test (${{ matrix.os }})"
        assert legs["report"]["name"] == "report (${{ fromJson(inputs.matrix).os }})"
        save = _steps(files, LEG_WORKFLOW, "test")["upload-coverage"]["with"]
        assert save["path"] == "web/junit/unit.xml\nweb/lcov.info\n"

    def test_the_scan_compiles_no_rust_beside_the_id_token(self, tmp_path: Path) -> None:
        steps = _steps(_sync(PythonOnFlow, tmp_path), LEG_WORKFLOW, "report")

        args = steps["sonarqube-scan"]["with"]["args"].split()
        assert "-Dsonar.rust.clippy.enabled=false" in args

    def test_codecov_runs_no_plugin_over_the_downloads(self, tmp_path: Path) -> None:
        steps = _steps(_sync(PythonOnFlow, tmp_path), LEG_WORKFLOW, "report")

        assert steps["upload-coverage-reports-to-codecov"]["with"]["plugins"] == "noop"

    def test_codecov_reads_every_run_s_coverage_with_a_fixed_cli(self, tmp_path: Path) -> None:
        steps = _steps(_sync(PythonOnFlow, tmp_path), LEG_WORKFLOW, "report")
        codecov = steps["upload-coverage-reports-to-codecov"]

        assert codecov["if"] == "${{ inputs.upload_coverage }}"
        assert codecov["with"]["directory"] == steps["download-coverage"]["with"]["path"]
        assert re.fullmatch(r"v\d+\.\d+\.\d+", codecov["with"]["version"])

    def test_each_input_is_declared_only_where_a_step_reads_it(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path)

        def inputs(path: str) -> set[str]:
            return set(yaml.safe_load(files[path])[True]["workflow_call"]["inputs"])

        assert inputs(TEST_WORKFLOW) == {
            "report",
            "python_versions",
            "target_python_version",
            "upload_coverage",
        }
        assert inputs(LEG_WORKFLOW) == {
            "matrix",
            "artifact",
            "target",
            "report",
            "upload_coverage",
        }

    def test_an_input_a_step_reads_reaches_the_leg_with_its_type(self, tmp_path: Path) -> None:
        files = _sync(PythonWithInputs, tmp_path)

        leg = yaml.safe_load(files[LEG_WORKFLOW])[True]["workflow_call"]["inputs"]
        assert leg["shard"] == {"type": "number", "required": True}
        call = yaml.safe_load(files[TEST_WORKFLOW])["jobs"]["test"]
        assert call["with"]["shard"] == "${{ inputs.shard }}"

    @pytest.mark.parametrize(
        ("space_cls", "message"),
        [
            (PythonWithReservedInput, "returns ['artifact'], which .github/workflows/test-leg.yml"),
            (PythonWithUntypedInput, "gives the input 'shard' no `type:` line"),
            (PythonWithOwnTestLeg, "declares '.github/workflows/test-leg.yml', which bakelib's"),
        ],
    )
    def test_a_kind_that_clashes_with_the_leg_fails_naming_the_way_out(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space_cls: type[BaseSpace],
        message: str,
    ) -> None:
        assert message in sync_error(space_cls, tmp_path, capsys)

    def test_a_secret_of_a_report_step_is_passed_down_to_the_leg(self, tmp_path: Path) -> None:
        files = _sync(PythonWithReportSecret, tmp_path)

        passed = {"CHAT_TOKEN": "${{ secrets.CHAT_TOKEN }}"}
        for path in (CI, CD, TEST_WORKFLOW):
            assert yaml.safe_load(files[path])["jobs"]["test"]["secrets"] == passed
        for path in (TEST_WORKFLOW, LEG_WORKFLOW):
            declared = yaml.safe_load(files[path])[True]["workflow_call"]["secrets"]
            assert declared == {"CHAT_TOKEN": {"required": False}}

    def test_a_repo_with_no_report_step_gets_no_leg_and_no_artifact(self, tmp_path: Path) -> None:
        files = _sync(PythonWithoutReports, tmp_path)

        assert not {LEG_WORKFLOW, CODECOV_YML} & files.keys()
        assert "upload-artifact" not in files[TEST_WORKFLOW]
        assert "target_python_version" not in files[TEST_WORKFLOW]
        assert SHIPPED_TEST not in files[CI]
        assert BARE_TEST in files[CI]
        assert BARE_TEST in files[CD]

    def test_a_report_step_with_no_files_downloads_nothing(self, tmp_path: Path) -> None:
        files = _sync(BunWithReport, tmp_path)

        assert list(_steps(files, LEG_WORKFLOW, "report")) == ["checkout", "publish-results"]
        assert "upload-artifact" not in files[LEG_WORKFLOW]
        assert CODECOV_YML not in files
        leg = yaml.safe_load(files[LEG_WORKFLOW])
        assert leg[True]["workflow_call"]["inputs"].keys() == {"matrix", "report"}
        assert "outputs" not in leg["jobs"]["test"]

    @pytest.mark.parametrize("path", [TEST_WORKFLOW, LEG_WORKFLOW])
    @pytest.mark.parametrize(
        ("keys", "rights"),
        [
            (READ_ONLY_KEYS, "        permissions:\n            id-token: write\n"),
            (READ_ONLY_KEYS, "        permissions: write-all\n"),
            ("permissions:\n    contents: write\n", ""),
            ("", ""),
        ],
        ids=["own-key", "write-all", "workflow-key", "no-key"],
    )
    def test_an_added_job_with_a_write_right_fails_naming_the_way_out(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        path: str,
        keys: str,
        rights: str,
    ) -> None:
        text = _sync(PythonOnFlow, tmp_path)[path]
        job = f"{MORE_JOBS}    mine:\n{rights}        runs-on: ubuntu-26.04\n"
        edited = text.replace(f"{READ_ONLY_KEYS}\ndefaults", f"{keys}\ndefaults")
        (tmp_path / path).write_text(edited.replace(MORE_JOBS, job))

        err = sync_error(PythonOnFlow, tmp_path, capsys, records_edits=True)

        assert "job 'mine' holds a write right, and only" in err
        assert "move the job to a workflow of its own" in err

    def test_an_added_job_with_read_rights_is_kept(self, tmp_path: Path) -> None:
        own = f"{MORE_JOBS}    mine:\n        runs-on: ubuntu-26.04\n"
        workflow = tmp_path / TEST_WORKFLOW
        workflow.write_text(_sync(PythonOnFlow, tmp_path)[TEST_WORKFLOW].replace(MORE_JOBS, own))

        assert own in _sync(PythonOnFlow, tmp_path)[TEST_WORKFLOW]

    def test_a_block_that_breaks_the_yaml_fails_naming_the_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        workflow = tmp_path / LEG_WORKFLOW
        text = _sync(PythonOnFlow, tmp_path)[LEG_WORKFLOW]
        workflow.write_text(text.replace(MORE_JOBS, f"{MORE_JOBS}    mine: [\n"))

        err = sync_error(PythonOnFlow, tmp_path, capsys, records_edits=True)

        assert ".github/workflows/test-leg.yml is no valid YAML" in err

    @pytest.mark.parametrize(
        ("space_cls", "workflow"), [(BunWritesInTest, "test"), (BunWritesInLint, "lint")]
    )
    def test_a_write_right_beside_the_project_s_code_fails_naming_the_step_and_the_way_out(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        space_cls: type[BaseSpace],
        workflow: str,
    ) -> None:
        err = sync_error(space_cls, tmp_path, capsys)

        assert f"CI step 'publish-results': asks for checks: write in {workflow}.yml" in err
        assert "frozenset({'report'})" in err
        assert "_get_ci_report_files()" in err

    def test_a_read_right_in_test_is_granted(self, tmp_path: Path) -> None:
        files = _sync(BunReadsInTest, tmp_path)

        assert yaml.safe_load(files[TEST_WORKFLOW])["jobs"]["test"]["permissions"] == {
            "contents": "read",
            "checks": "read",
        }

    def test_a_report_step_at_another_hook_fails_naming_the_step(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(BunReportsAfterInstall, tmp_path, capsys)

        assert (
            "CI step 'publish-results': the report job takes a step only at the after_test" in err
        )

    @pytest.mark.parametrize(
        "name",
        [
            "../lcov.info",
            "/etc/passwd",
            "web/*.info",
            "a b.xml",
            "a\nb.xml",
            ".cov.xml",
            "web/",
            "",
        ],
    )
    def test_a_report_file_that_is_not_a_plain_path_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture, name: str
    ) -> None:
        space_cls = type("OddReportFile", (BunWithReport,), {"report_files": frozenset({name})})

        err = sync_error(space_cls, tmp_path, capsys)

        assert "_get_ci_report_files() returns" in err


@posix_only
class TestPlaceCoverage:
    def test_the_target_s_file_goes_to_its_declared_path(self, tmp_path: Path) -> None:
        write_pyproject(tmp_path / "project/python")
        files = _sync(PythonInFolder, tmp_path / "project")

        result, checkout = _place_coverage(files, tmp_path, {"coverage.xml": "target"})

        assert result.returncode == 0, result.stdout + result.stderr
        assert files_of(checkout / "python") == {"coverage.xml": "target"}

    def test_another_leg_s_file_stays_out_of_the_checkout(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path / "project")

        result, checkout = _place_coverage(
            files, tmp_path, {"coverage.xml": "other"}, target="false"
        )

        assert result.returncode == 0, result.stdout + result.stderr
        assert not (checkout / "coverage.xml").exists()

    def test_files_in_several_folders_go_to_their_declared_paths(self, tmp_path: Path) -> None:
        files = _sync(BunWithTwoReportFiles, tmp_path / "project")
        # upload-artifact keeps the paths below the folder the files share
        saved = {"lcov.info": "lcov", "junit/unit.xml": "junit"}

        result, checkout = _place_coverage(files, tmp_path, saved)

        assert result.returncode == 0, result.stdout + result.stderr
        assert files_of(checkout / "web") == saved

    @pytest.mark.parametrize(
        ("saved", "target"),
        [
            ({}, "true"),
            ({"coverage.xml": "x", "sonar-project.properties": "x"}, "true"),
            ({"coverage.xml": "x", "run.gcno": "x"}, "false"),
            ({"deeper/coverage.xml": "x"}, "false"),
        ],
        ids=["none", "undeclared", "undeclared-on-another-leg", "deeper"],
    )
    def test_a_missing_or_an_undeclared_file_stops_the_job(
        self, tmp_path: Path, saved: dict[str, str], target: str
    ) -> None:
        files = _sync(PythonOnFlow, tmp_path / "project")

        result, checkout = _place_coverage(files, tmp_path, saved, target=target)

        assert result.returncode == 1
        assert "::error::" in result.stdout
        assert not (checkout / "coverage.xml").exists()
        assert not (checkout / "sonar-project.properties").exists()

    def test_an_artifact_s_own_names_never_reach_the_log(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path / "project")
        saved = {"coverage.xml": "x", "x\n::set-env name=A::b": "x"}

        result, _ = _place_coverage(files, tmp_path, saved)

        assert result.returncode == 1
        assert "set-env" not in result.stdout + result.stderr

    def test_a_symlink_in_an_artifact_stops_the_job(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path / "project")
        secret = tmp_path / "secret"
        secret.write_text("secret")
        (tmp_path / "downloaded").mkdir()
        (tmp_path / "downloaded/coverage.xml").symlink_to(secret)

        result, checkout = _place_coverage(files, tmp_path, {})

        assert result.returncode == 1
        assert not (checkout / "coverage.xml").exists()

    def test_a_tracked_file_is_never_replaced(self, tmp_path: Path) -> None:
        files = _sync(PythonOnFlow, tmp_path / "project")
        checkout = tmp_path / "checkout"
        checkout.mkdir()
        (checkout / "coverage.xml").write_text("tracked")
        subprocess.run(["git", "init", "--quiet"], cwd=checkout, check=True)
        subprocess.run(["git", "add", "coverage.xml"], cwd=checkout, check=True)

        result, _ = _place_coverage(files, tmp_path, {"coverage.xml": "x"})

        assert result.returncode == 1
        assert "coverage.xml is tracked" in result.stdout
        assert (checkout / "coverage.xml").read_text() == "tracked"


VERSIONS = "${{ fromJson(inputs.python_versions) }}"
TWO_AXES = {"python-version": VERSIONS, "extra": "[all, none, some]"}


class PythonWithMatrix(PythonOnFlow):
    matrix: ClassVar[dict[str, str]] = {}
    target: ClassVar[str] = ""

    def _get_ci_test_matrix(self) -> dict[str, str]:
        return self.matrix

    def _get_ci_test_inputs(self) -> dict[str, str]:
        target = {"target_extra": f"type: string\ndefault: {self.target}\n"}
        return super()._get_ci_test_inputs() | (target if self.target else {})


class TestTargetRun:
    def test_an_axis_with_no_target_fails_when_a_step_runs_on_the_target_run_alone(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        space_cls = type("TwoScans", (PythonWithMatrix,), {"matrix": TWO_AXES})

        err = sync_error(space_cls, tmp_path, capsys)

        assert "CI step 'sonarqube-scan' runs on the target test run alone" in err
        assert "axis 'extra'" in err
        assert "add the input 'target_extra' in `_get_ci_test_inputs()`" in err
        assert "`type:`" in err

    def test_the_target_run_is_the_one_whose_every_axis_has_its_target(
        self, tmp_path: Path
    ) -> None:
        space_cls = type("OneScan", (PythonWithMatrix,), {"matrix": TWO_AXES, "target": "all"})

        job = yaml.safe_load(_sync(space_cls, tmp_path)[TEST_WORKFLOW])["jobs"]["test"]

        assert job["with"]["target"] == (
            "${{ matrix.python-version == inputs.target_python_version "
            "&& matrix.extra == inputs.target_extra }}"
        )


CI_EVENTS = (
    "    pull_request:\n        types: [opened, synchronize, reopened]\n    workflow_dispatch:\n"
)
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
CI_CONCURRENCY = """\
concurrency:
    group: ci-caller-${{ github.event.pull_request.number || github.ref }}
    cancel-in-progress: true
"""
CD_CONCURRENCY = """\
concurrency:
    group: cd-caller-${{ github.ref }}
    cancel-in-progress: false
    queue: max # every merge's run waits its turn, so none drops its checks
"""
REPO_CONCURRENCY = """\
concurrency:
    group: ci-caller-${{ github.event.pull_request.number || github.ref }}
    # cancelling a run mid-flight strands the lock harness's seeded sandbox locks
    cancel-in-progress: false
"""
DEFAULT_PERMISSIONS = "permissions:\n    contents: read\n"
REPO_PERMISSIONS = "permissions:\n    contents: read\n    id-token: write # trusted publishing\n"
SEMANTIC_PR_KEYS = """\
on:
    pull_request:
        types: [opened, edited, synchronize, reopened]

permissions:
    pull-requests: read # read the pull request title

concurrency:
    group: semantic-pull-request-${{ github.event.pull_request.number || github.ref }}
    cancel-in-progress: true
"""
SECURITY_KEYS = """\
on:
    push:
    workflow_dispatch:
    schedule:
        - cron: "0 4 * * *"

permissions:
    contents: read

concurrency:
    group: ${{ github.workflow }}-${{ github.ref }}
    cancel-in-progress: true
"""
SECURITY_WORKFLOW = ".github/workflows/security.yml"
CALLED_TRIGGER = "on:\n    workflow_call:\n"
REPO_KEY = "env:\n    FORCE_COLOR: 1\n"
EVERY_PREVIOUS_BLOCK = ["events", "permissions", "concurrency"]


def _keys(events: str, permissions: str, concurrency: str) -> str:
    return f"on:\n{events}\n{permissions}\n{concurrency}"


CI_KEYS = _keys(CI_EVENTS, DEFAULT_PERMISSIONS, CI_CONCURRENCY)
CD_KEYS = _keys(CD_EVENTS, DEFAULT_PERMISSIONS, CD_CONCURRENCY)


class CompanyTriggers(PythonJobs):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        keys = _keys(CD_EVENTS_WITH_INPUTS, DEFAULT_PERMISSIONS, CD_CONCURRENCY)
        files[CD] = files[CD].set_default("workflow_keys", keys)
        return files


class EveryWorkflow(DocsJobs, SecurityGitHubActionsSpace): ...


# the text right above the block, the block's default, and the text right below it
WORKFLOW_KEYS = [
    pytest.param(CI, "name: ci\n\n", CI_KEYS, "\njobs:\n", id="ci"),
    pytest.param(CD, "name: cd\n\n", CD_KEYS, "\njobs:\n", id="cd"),
    pytest.param(SECURITY_WORKFLOW, "name: security\n", SECURITY_KEYS, "\njobs:\n", id="security"),
    pytest.param(
        SEMANTIC_PR_WORKFLOW,
        "name: semantic-pull-request\n\n",
        SEMANTIC_PR_KEYS,
        "\njobs:\n",
        id="semantic-pull-request",
    ),
    pytest.param(
        LINT_WORKFLOW, f"{CALLED_TRIGGER}\n", DEFAULT_PERMISSIONS, "\ndefaults:\n", id="lint"
    ),
    pytest.param(
        TEST_WORKFLOW, f"{CALLED_TRIGGER}\n", DEFAULT_PERMISSIONS, "\ndefaults:\n", id="test"
    ),
]
PREVIOUS_BLOCKS = [
    pytest.param(CI, EVERY_PREVIOUS_BLOCK, id="ci"),
    pytest.param(CD, EVERY_PREVIOUS_BLOCK, id="cd"),
    pytest.param(SECURITY_WORKFLOW, EVERY_PREVIOUS_BLOCK, id="security"),
    pytest.param(SEMANTIC_PR_WORKFLOW, EVERY_PREVIOUS_BLOCK, id="semantic-pull-request"),
    pytest.param(LINT_WORKFLOW, ["permissions", "concurrency"], id="lint"),
    pytest.param(TEST_WORKFLOW, ["permissions", "concurrency"], id="test"),
]
ONE_KEY_EDITS = [
    pytest.param(CI, CI_KEYS, CI_EVENTS, REPO_EVENTS, id="ci-triggers"),
    pytest.param(CI, CI_KEYS, DEFAULT_PERMISSIONS, REPO_PERMISSIONS, id="ci-permissions"),
    pytest.param(CI, CI_KEYS, CI_CONCURRENCY, REPO_CONCURRENCY, id="ci-concurrency"),
    pytest.param(CD, CD_KEYS, CD_EVENTS, REPO_EVENTS, id="cd-triggers"),
    pytest.param(CD, CD_KEYS, DEFAULT_PERMISSIONS, REPO_PERMISSIONS, id="cd-permissions"),
    pytest.param(CD, CD_KEYS, CD_CONCURRENCY, REPO_CONCURRENCY, id="cd-concurrency"),
]


class TestWorkflowKeys:
    @pytest.mark.parametrize(("path", "above", "keys", "below"), WORKFLOW_KEYS)
    def test_the_default_keys_sit_together_with_no_comment_above_them(
        self, tmp_path: Path, path: str, above: str, keys: str, below: str
    ) -> None:
        text = _sync(EveryWorkflow, tmp_path)[path]

        assert f"{above}{keys}{below}" in text
        assert "editable" not in _lock(tmp_path, path)

    @pytest.mark.parametrize(("path", "above", "keys", "below"), WORKFLOW_KEYS)
    def test_a_repo_s_edit_to_the_keys_is_kept_across_syncs_as_one_block(
        self, tmp_path: Path, path: str, above: str, keys: str, below: str
    ) -> None:
        workflow = tmp_path / path
        text = _sync(EveryWorkflow, tmp_path)[path]
        workflow.write_text(text.replace(f"{above}{keys}", f"{above}{keys}\n{REPO_KEY}"))
        _sync(EveryWorkflow, tmp_path)

        text = _sync(EveryWorkflow, tmp_path)[path]

        assert f"{above}{keys}\n{REPO_KEY}{below}" in text
        assert _lock(tmp_path, path)["editable"] == {"workflow_keys": f"{keys}\n{REPO_KEY}"}

    @pytest.mark.parametrize(("path", "keys", "default", "edit"), ONE_KEY_EDITS)
    def test_a_repo_s_edit_to_one_key_is_stored_with_the_whole_block(
        self, tmp_path: Path, path: str, keys: str, default: str, edit: str
    ) -> None:
        edited = keys.replace(default, edit)
        workflow = tmp_path / path
        text = _sync(FlowOnly, tmp_path)[path]
        workflow.write_text(text.replace(default, edit))
        _sync(FlowOnly, tmp_path)

        text = _sync(FlowOnly, tmp_path)[path]

        assert f"name: {Path(path).stem}\n\n{edited}\njobs:\n{VERSIONING_BANNER}" in text
        assert _lock(tmp_path, path)["editable"] == {"workflow_keys": edited}

    def test_a_space_changes_the_default_keys_of_cd(self, tmp_path: Path) -> None:
        files = _sync(CompanyTriggers, tmp_path)

        keys = _keys(CD_EVENTS_WITH_INPUTS, DEFAULT_PERMISSIONS, CD_CONCURRENCY)
        assert f"name: cd\n\n{keys}\njobs:\n" in files[CD]
        assert files[CD].endswith(TEST_AND_LINT)
        assert f"name: ci\n\n{CI_KEYS}\njobs:\n" in files[CI]
        assert "editable" not in _lock(tmp_path, CD)

    def test_a_repo_s_keys_win_over_a_space_s_default(self, tmp_path: Path) -> None:
        _sync(CompanyTriggers, tmp_path)
        workflow = tmp_path / CD
        workflow.write_text(workflow.read_text().replace(CD_EVENTS_WITH_INPUTS, REPO_EVENTS))
        _sync(CompanyTriggers, tmp_path)

        text = _sync(CompanyTriggers, tmp_path)[CD]

        keys = _keys(REPO_EVENTS, DEFAULT_PERMISSIONS, CD_CONCURRENCY)
        assert f"name: cd\n\n{keys}\njobs:\n" in text
        assert text.endswith(TEST_AND_LINT)
        assert _lock(tmp_path, CD)["editable"] == {"workflow_keys": keys}

    def test_stored_keys_carry_over_into_the_file(self, tmp_path: Path) -> None:
        keys = _keys(CI_EVENTS, DEFAULT_PERMISSIONS, REPO_CONCURRENCY)
        _sync(FlowOnly, tmp_path)
        lock = tmp_path / "bake.lock"
        hash_line = f'hash = "{_lock(tmp_path, CI)["hash"]}"\n'
        stored = f"editable.workflow_keys = {json.dumps(keys)}\n"
        lock.write_text(lock.read_text().replace(hash_line, hash_line + stored))

        text = _sync(FlowOnly, tmp_path)[CI]

        assert f"name: ci\n\n{keys}\njobs:\n" in text
        assert _lock(tmp_path, CI)["editable"] == {"workflow_keys": keys}

    @pytest.mark.parametrize(("path", "blocks"), PREVIOUS_BLOCKS)
    def test_stored_edits_of_the_previous_blocks_drop_with_a_note_each(
        self, tmp_path: Path, path: str, blocks: list[str], capsys: pytest.CaptureFixture
    ) -> None:
        before = _sync(EveryWorkflow, tmp_path)[path]
        lock = tmp_path / "bake.lock"
        hash_line = f'hash = "{_lock(tmp_path, path)["hash"]}"\n'
        stored = "".join(f"editable.{block} = {json.dumps(REPO_KEY)}\n" for block in blocks)
        lock.write_text(lock.read_text().replace(hash_line, hash_line + stored))
        capsys.readouterr()

        text = _sync(EveryWorkflow, tmp_path)[path]

        err = strip_ansi(capsys.readouterr().err)
        for block in blocks:
            assert (
                f"{path}: editable block {block!r} is no longer in the template, its content is "
                "dropped; move it if you need it:\n"
            ) in err
        assert text == before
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
        self, tmp_path: Path
    ) -> None:
        def bump(path: Path) -> None:
            path.write_text(path.read_text().replace(OLD_CHECKOUT, NEW_CHECKOUT))

        def actions_up(cmd: str, **_kwargs: object) -> None:
            args = shlex.split(cmd)
            if args[0] != "actions-up":
                return
            if "--dir" not in args:
                bump(tmp_path / CI)
                return
            # the scratch copy of the pin sources
            for workflow in Path(args[args.index("--dir") + 1]).rglob("*.yml"):
                bump(workflow)

        source = tmp_path / "jobs" / "extra.yml"
        source.parent.mkdir()
        source.write_text(REPO_JOBS.format(checkout=OLD_CHECKOUT))
        old_ci = _sync(ListsJobSources, tmp_path)[CI]
        assert f"uses: {OLD_CHECKOUT}\n" in old_ci

        with (
            in_project(tmp_path),
            context(chdir=tmp_path, dry_run=False) as ctx,
            patch.object(ctx, "run", side_effect=PostUpdateProcess(also=actions_up).run),
        ):
            ListsJobSources().update(fast=2)
        files = _sync(ListsJobSources, tmp_path)

        assert files["jobs/extra.yml"] == REPO_JOBS.format(checkout=NEW_CHECKOUT)
        assert files[CI] == old_ci.replace(OLD_CHECKOUT, NEW_CHECKOUT)
        assert "editable" not in _lock(tmp_path, CI)


SHIPPED_CI = (resources.files(github_actions.__name__) / "managed" / "ci.yml").read_text()
SHIPPED_CD = (resources.files(github_actions.__name__) / "managed" / "cd.yml").read_text()
STAGED_FIX = "# staged: a fix to the fixed text, ahead of the release that ships it\n"


def _staged(shipped: str) -> str:
    # a repo stages a template fix: its own copy of the shipped text with one change
    assert shipped.count("\njobs:\n") == 1
    return shipped.replace("\njobs:\n", f"\n{STAGED_FIX}jobs:\n")


class StagesFlowTemplates(FlowFirst):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[CI] = ManagedFile.from_text(_staged(SHIPPED_CI))
        files[CD] = ManagedFile.from_text(_staged(SHIPPED_CD))
        return files


class StagesLintedCi(DeclaresLintJob):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[CI] = ManagedFile.from_text(_staged(SHIPPED_CI))
        return files


class DetachesStagedCi(FlowOnly):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[CI] = ManagedFile.from_text("name: ci\n").detach()
        return files


class StagesCiWithoutHook(FlowOnly):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[CI] = ManagedFile.from_text(
            SHIPPED_CI.replace("    {% hook zerv_flow_sections %}\n", "")
        )
        return files


class StagesOxfmtConfig(FlowOnly):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files["oxfmt.config.ts"] = ManagedFile.from_text("export default { staged: true };\n")
        return files


class TestReplacingATemplate:
    @pytest.mark.parametrize("path", [CI, CD], ids=["ci", "cd"])
    def test_a_replaced_flow_template_renders_its_own_text_and_the_sections(
        self, tmp_path: Path, path: str
    ) -> None:
        text = _sync(StagesFlowTemplates, tmp_path)[path]

        assert f"{STAGED_FIX}jobs:\n" in text
        assert f"jobs:\n{VERSIONING_BANNER}" in text
        assert text.endswith(TEST_AND_LINT)
        assert _lock(tmp_path, path)["template"] == f"repo:{path}"

    def test_a_replaced_flow_template_keeps_its_pin_blocks_across_syncs(
        self, tmp_path: Path
    ) -> None:
        _sync(StagesLintedCi, tmp_path)
        _edit(tmp_path, StagesLintedCi, "lint.yml@v1\n", "lint.yml@v2\n")

        text = _sync(StagesLintedCi, tmp_path)[CI]

        assert "lint.yml@v2\n" in text
        assert f"{STAGED_FIX}jobs:\n" in text

    def test_a_repo_s_edits_carry_over_into_the_replacement_and_back(self, tmp_path: Path) -> None:
        _sync(FlowFirst, tmp_path)
        workflow = tmp_path / CI
        workflow.write_text(workflow.read_text().replace(CI_EVENTS, REPO_EVENTS))
        _sync(FlowFirst, tmp_path)

        staged = _sync(StagesFlowTemplates, tmp_path)[CI]
        shipped = _sync(FlowFirst, tmp_path)[CI]

        assert f"{STAGED_FIX}jobs:\n" in staged
        assert STAGED_FIX not in shipped
        for text in (staged, shipped):
            assert f"on:\n{REPO_EVENTS}\n{DEFAULT_PERMISSIONS}" in text
            assert text.endswith(TEST_AND_LINT)

    def test_a_detached_replaced_flow_template_gets_no_sections(self, tmp_path: Path) -> None:
        (tmp_path / ".github" / "workflows").mkdir(parents=True)
        (tmp_path / CI).write_text("name: mine\n")

        files = _sync(DetachesStagedCi, tmp_path)

        assert files[CI] == "name: mine\n"

    def test_a_replaced_flow_template_without_the_sections_hook_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(StagesCiWithoutHook, tmp_path, capsys)

        assert f"{CI} has no template hook 'zerv_flow_sections'" in err

    def test_a_replaced_base_space_template_is_written_as_given(self, tmp_path: Path) -> None:
        text = _sync(StagesOxfmtConfig, tmp_path)["oxfmt.config.ts"]

        assert "export default { staged: true };\n" in text
        assert _lock(tmp_path, "oxfmt.config.ts")["template"] == "repo:oxfmt.config.ts"


class ReleasesFromDevelop(FlowOnly):
    release_branch = "develop"


class TestReleaseBranch:
    def test_main_is_the_default_release_branch(self, tmp_path: Path) -> None:
        files = _sync(FlowOnly, tmp_path)

        assert "            - main\n" in files[CD]
        assert "allowed_workflow_dispatch_branches: '[\"main\"]'" in files[CD]
        assert 'branches: ["main"],' in files[".releaserc.mjs"]

    def test_a_non_main_release_branch_reaches_every_place_it_appears(self, tmp_path: Path) -> None:
        files = _sync(ReleasesFromDevelop, tmp_path)

        assert "        branches:\n            - develop\n" in files[CD]
        assert "allowed_workflow_dispatch_branches: '[\"develop\"]'" in files[CD]
        assert 'branches: ["develop"],' in files[".releaserc.mjs"]
        assert all("main" not in files[path] for path in (CD, ".releaserc.mjs"))


class TestReleasercHeaderPattern:
    @pytest.mark.parametrize(
        ("header", "parts"),
        [
            ("feat(bakelib)!: drop the old hooks", ("feat", "bakelib", "drop the old hooks")),
            ("feat!: drop the old hooks", ("feat", None, "drop the old hooks")),
            ("fix(ui): keep the live area", ("fix", "ui", "keep the live area")),
            ("fix: keep the live area", ("fix", None, "keep the live area")),
        ],
    )
    def test_a_breaking_header_parses_to_its_type_like_any_other(
        self, tmp_path: Path, header: str, parts: tuple[str | None, ...]
    ) -> None:
        text = _sync(FlowOnly, tmp_path)[".releaserc.mjs"]
        found = re.search(r"headerPattern: /([^\n]+)/", text)
        assert found is not None

        match = re.match(found.group(1), header)

        assert match is not None
        assert match.groups() == parts

    @pytest.mark.parametrize(
        ("header", "breaking"),
        [
            ("feat(bakelib)!: drop the old hooks", True),
            ("feat!: drop the old hooks", True),
            ("fix(ui): keep the live area", False),
        ],
    )
    def test_only_a_header_with_a_bang_lists_as_a_breaking_change(
        self, tmp_path: Path, header: str, breaking: bool
    ) -> None:
        text = _sync(FlowOnly, tmp_path)[".releaserc.mjs"]
        found = re.search(r"breakingHeaderPattern: /([^\n]+?)/,", text)
        assert found is not None

        assert bool(re.match(found.group(1), header)) is breaking

    @pytest.mark.parametrize(
        ("mention", "issue"),
        [
            ("#123", True),
            ("#123.", True),
            ("#123-", False),
            ("#12-foo", False),
            ("#N", False),
            ("#abc", False),
            ("#12abc", False),
            ("#12_3", False),
        ],
    )
    def test_only_a_numbered_mention_links_as_an_issue(
        self, tmp_path: Path, mention: str, issue: bool
    ) -> None:
        text = _sync(FlowOnly, tmp_path)[".releaserc.mjs"]
        found = re.search(r"issuePrefixes: \[/([^\n]+?)/\]", text)
        assert found is not None

        assert bool(re.match(found.group(1), mention)) is issue
