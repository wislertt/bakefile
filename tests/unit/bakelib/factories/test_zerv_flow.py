from collections.abc import Collection
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bakelib import (
    BaseFactory,
    BaseSpace,
    LocalMarkdownTrackerFactory,
    ZervFlowFactory,
    ZervFlowGitHubActionsSpace,
)
from bakelib.factories.steering import CHECKS_HOOK
from bakelib.managed_content import ManagedFile
from bakelib.spaces.github_actions import (
    ZERV_CD_VERSIONING,
    ZERV_CI_VERSIONING,
    ZERV_FLOW,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowWorkflow,
)
from tests.utils.markdown import section

CONTRIBUTING = "CONTRIBUTING.md"
OWN_WORKFLOW = "- Branch from `trunk` and open a pull request against it.\n"


class OwnWorkflowBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True

    def _get_contributing_workflow(self) -> str | None:
        return OWN_WORKFLOW


class ZervFlowBakebook(ZervFlowFactory, LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW


class DevelopBakebook(ZervFlowBakebook):
    release_branch = "develop"


class ForeachChecksBakebook(ZervFlowBakebook):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        foreach = ZervFlowJob("foreach", "uses: $/.github/workflows/foreach.yml\n")
        jobs.ci.checks.jobs.append(foreach)
        return jobs


class NoChecksBakebook(ZervFlowFactory, LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class OwnWorkflowOverFlowBakebook(ZervFlowBakebook):
    def _get_contributing_workflow(self) -> str | None:
        return OWN_WORKFLOW


class OwnChecksBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True

    def _get_contributing_workflow(self) -> str | None:
        return f"{OWN_WORKFLOW}{CHECKS_HOOK}"

    def _get_pull_request_checks(self, managed_paths: Collection[str]) -> list[str]:
        return ["my-check"] if CONTRIBUTING in managed_paths else []


class DetachedContributingBakebook(ZervFlowBakebook):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        return {**files, CONTRIBUTING: files[CONTRIBUTING].detach()}


class NoTitleCheckBakebook(ZervFlowBakebook):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        del files[".github/workflows/semantic-pull-request.yml"]
        return files


class NoCheckAtAllBakebook(NoTitleCheckBakebook):
    zerv_flow = ZervFlowJobs()


class NoCiVersionBakebook(ZervFlowBakebook):
    zerv_flow = ZervFlowJobs(cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING))


class NoReleaseJobBakebook(ZervFlowBakebook):
    zerv_flow = ZervFlowJobs(ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING))


class NoFlowBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class PlainFlowBakebook(ZervFlowGitHubActionsSpace, LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class FlowOnlyBakebook(ZervFlowGitHubActionsSpace):
    bake_manage_content = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _sync(project: Path, bakebook: type[BaseSpace]) -> Result:
    obj = context(chdir=project).obj
    return CliRunner().invoke(bakebook()._app, ["mc", "sync"], obj=obj)


def _section(project: Path, heading: str) -> str:
    return section((project / CONTRIBUTING).read_text(encoding="utf-8"), heading)


class TestWorkflowPart:
    def test_a_bakebook_override_is_written_between_setup_and_tickets(self, project: Path) -> None:
        result = _sync(project, OwnWorkflowBakebook)

        assert result.exit_code == 0, result.output
        text = (project / CONTRIBUTING).read_text(encoding="utf-8")
        assert f"`bake --help`.\n\n## Workflow\n\n{OWN_WORKFLOW}\n## Tickets\n\n" in text

    def test_zerv_flow_factory_writes_the_flow_its_settings_give(self, project: Path) -> None:
        result = _sync(project, ZervFlowBakebook)

        assert result.exit_code == 0, result.output
        assert _section(project, "Workflow") == (
            "- Releases are cut from the `main` branch.\n"
            "- CI runs these checks on a pull request: `test`, `lint`, `semantic-pull-request`.\n"
            "- CI gives each pull request a version with zerv.\n"
            "- On a pull request from a fork, CI skips the generated jobs that deploy or write, "
            "such as `tag-pre-release`. A skipped job there is not a failure.\n"
            "- A push to `main` runs CD: semantic-release cuts the next `vX.Y.Z` tag and a "
            "GitHub release when one is due.\n"
        )

    def test_a_bakebooks_own_workflow_text_replaces_the_flows(self, project: Path) -> None:
        result = _sync(project, OwnWorkflowOverFlowBakebook)

        assert result.exit_code == 0, result.output
        assert _section(project, "Workflow") == OWN_WORKFLOW

    def test_the_base_factory_writes_the_checks_any_class_declares(self, project: Path) -> None:
        result = _sync(project, OwnChecksBakebook)

        assert result.exit_code == 0, result.output
        assert _section(project, "Workflow") == (
            f"{OWN_WORKFLOW}- CI runs these checks on a pull request: `my-check`.\n"
        )

    def test_a_detached_contributing_file_is_left_to_the_repo(self, project: Path) -> None:
        result = _sync(project, DetachedContributingBakebook)

        assert result.exit_code == 0, result.output
        assert not (project / CONTRIBUTING).exists()

    def test_the_release_branch_setting_changes_the_text(self, project: Path) -> None:
        _sync(project, DevelopBakebook)

        workflow = _section(project, "Workflow")
        assert "- Releases are cut from the `develop` branch.\n" in workflow
        assert "- A push to `develop` runs CD: " in workflow
        assert "main" not in workflow

    def test_a_check_job_declared_in_the_flow_hook_joins_the_checks_line(
        self, project: Path
    ) -> None:
        _sync(project, ForeachChecksBakebook)

        assert (
            "- CI runs these checks on a pull request: "
            "`test`, `lint`, `foreach`, `semantic-pull-request`.\n"
        ) in _section(project, "Workflow")

    def test_a_flow_with_no_check_jobs_lists_the_title_check_alone(self, project: Path) -> None:
        _sync(project, NoChecksBakebook)

        assert "- CI runs these checks on a pull request: `semantic-pull-request`.\n" in _section(
            project, "Workflow"
        )

    def test_a_bakebook_without_the_title_check_does_not_list_it(self, project: Path) -> None:
        _sync(project, NoTitleCheckBakebook)

        assert "- CI runs these checks on a pull request: `test`, `lint`.\n" in _section(
            project, "Workflow"
        )

    def test_a_flow_with_no_check_at_all_writes_no_checks_line(self, project: Path) -> None:
        _sync(project, NoCheckAtAllBakebook)

        workflow = _section(project, "Workflow")
        assert "checks" not in workflow
        assert "{%" not in workflow

    def test_a_flow_with_no_zerv_versioning_job_in_ci_writes_no_version_line(
        self, project: Path
    ) -> None:
        _sync(project, NoCiVersionBakebook)

        assert _section(project, "Workflow") == (
            "- Releases are cut from the `main` branch.\n"
            "- CI runs these checks on a pull request: `semantic-pull-request`.\n"
            "- A push to `main` runs CD: semantic-release cuts the next `vX.Y.Z` tag and a "
            "GitHub release when one is due.\n"
        )

    def test_a_flow_with_no_semantic_release_job_in_cd_writes_no_release_line(
        self, project: Path
    ) -> None:
        _sync(project, NoReleaseJobBakebook)

        assert _section(project, "Workflow") == (
            "- Releases are cut from the `main` branch.\n"
            "- CI runs these checks on a pull request: `semantic-pull-request`.\n"
            "- CI gives each pull request a version with zerv.\n"
            "- On a pull request from a fork, CI skips the generated jobs that deploy or write, "
            "such as `tag-pre-release`. A skipped job there is not a failure.\n"
        )

    def test_the_text_leaves_the_commit_message_convention_out(self, project: Path) -> None:
        _sync(project, ZervFlowBakebook)

        assert "commit" not in _section(project, "Workflow")

    @pytest.mark.parametrize("bakebook", [NoFlowBakebook, PlainFlowBakebook])
    def test_no_class_filling_the_seam_gives_no_workflow_heading(
        self, project: Path, bakebook: type[BaseSpace]
    ) -> None:
        result = _sync(project, bakebook)

        assert result.exit_code == 0, result.output
        text = (project / CONTRIBUTING).read_text(encoding="utf-8")
        assert "Workflow" not in text
        assert "`bake --help`.\n\n## Tickets\n\n" in text

    def test_the_flow_without_a_factory_writes_its_files_and_no_steering_file(
        self, project: Path
    ) -> None:
        result = _sync(project, FlowOnlyBakebook)

        assert result.exit_code == 0, result.output
        assert (project / ".github/workflows/cd.yml").is_file()
        assert not (project / CONTRIBUTING).exists()
        assert not (project / "AGENTS.md").exists()
