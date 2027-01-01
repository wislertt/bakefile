from dataclasses import replace
from itertools import permutations
from pathlib import Path
from typing import Any

import pytest
import yaml

from bakelib import (
    GitHubLabel,
    GitHubRepositorySetting,
    GitHubSettingsSpace,
    PythonLibSpace,
    ZervFlowGitHubSettingsSpace,
)
from bakelib.managed_content import ManagedContentError
from bakelib.spaces.base import BaseSpace, CiStep, TokenPermission
from bakelib.spaces.github_actions import (
    PRE_RELEASE_LABEL,
    SEMANTIC_RELEASE_LABEL,
    ZERV_CD_VERSIONING,
    ZERV_CHECK_DEPLOY_ENV_LABELS,
    ZERV_CHECK_DEPLOY_LABEL,
    ZERV_CI_VERSIONING,
    ZERV_CI_VERSIONING_MINIMAL,
    ZERV_FLOW,
    ZERV_LINT,
    ZERV_TEST,
    ZervFlowGitHubActionsSpace,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowWorkflow,
)
from bakelib.spaces.github_actions.zerv_flow import _with_labels
from tests.utils.sync import in_project, sync_error

SETTINGS = ".github/settings.yml"
CI = ".github/workflows/ci.yml"


class FlowWithSettings(GitHubSettingsSpace, ZervFlowGitHubActionsSpace):
    bake_manage_content = True


def _settings(space_cls: type[BaseSpace], project: Path) -> Any:
    with in_project(project):
        space_cls().managed_content_sync()
    return yaml.safe_load((project / SETTINGS).read_text())


DEPLOY_JOB = """\
needs: [zerv-versioning, check-deploy-env-labels]
if: ${{ contains(fromJson(needs.check-deploy-env-labels.outputs.labels), 'deploy-TARGET') }}
runs-on: ubuntu-latest
steps:
    - run: echo TARGET
"""


def deploy(target: str, *, labelled: bool) -> ZervFlowJob:
    label = GitHubLabel(f"deploy-{target}", "1d76db", f"Deploy this pull request to {target}")
    return ZervFlowJob(
        f"deploy-{target}", DEPLOY_JOB.replace("TARGET", target), (label,) if labelled else ()
    )


DOCS_JOB = """\
needs: [zerv-versioning, check-deploy-label]
if: ${{ needs.check-deploy-label.outputs.has_label == 'true' }}
runs-on: ubuntu-latest
steps:
    - run: echo docs
"""

COMPANY_SERVICE = ZervFlowJobs(
    ci=ZervFlowWorkflow(
        versioning=ZERV_CI_VERSIONING,
        deploy_with_env=[ZERV_CHECK_DEPLOY_ENV_LABELS, deploy("staging", labelled=True)],
        deploy_without_env=[ZERV_CHECK_DEPLOY_LABEL, ZervFlowJob("deploy-docs", DOCS_JOB)],
    ),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        deploy_with_env=[deploy("production", labelled=False)],
    ),
)


class CompanyService(FlowWithSettings):
    zerv_flow = COMPANY_SERVICE


class MinimalVersioning(CompanyService):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        jobs.ci.versioning.jobs = list(ZERV_CI_VERSIONING_MINIMAL)
        return jobs


class NoSemanticReleaseJob(CompanyService):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.cd.versioning
        section.jobs = [job for job in section.jobs if job.name != "semantic-release"]
        return jobs


class NewSemanticReleaseJob(FlowWithSettings):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.cd.versioning
        section.jobs[section.index("semantic-release")] = ZervFlowJob(
            "semantic-release", "uses: company/release.yml@v1\n"
        )
        return jobs


class EditedSemanticReleaseJob(FlowWithSettings):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.cd.versioning
        index = section.index("semantic-release")
        section.jobs[index] = replace(section.jobs[index], text="uses: company/release.yml@v1\n")
        return jobs


class KeepsItsOwnReleased(FlowWithSettings):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [label for label in super()._get_github_labels() if label.name != "released"]


class DeclaresSemanticRelease(FlowWithSettings):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [
            *super()._get_github_labels(),
            GitHubLabel("semantic-release", "ededed", SEMANTIC_RELEASE_LABEL.description),
        ]


class RecoloursSemanticRelease(FlowWithSettings):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [
            *super()._get_github_labels(),
            GitHubLabel("semantic-release", "d73a4a", SEMANTIC_RELEASE_LABEL.description),
        ]


RELEASE_LABEL = GitHubLabel("release", "5319e7", "Run the deploy jobs gated on this label")


class ReplacesTheGate(CompanyService):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        section = jobs.ci.deploy_without_env
        gate = section.jobs[section.index("check-deploy-label")]
        section.jobs[section.index("check-deploy-label")] = ZervFlowJob(
            gate.name, gate.text.replace('"deploy"', '"release"'), (RELEASE_LABEL,)
        )
        return jobs


class TwoJobsOneLabel(CompanyService):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        other = GitHubLabel("deploy-staging", "000000", "Deploy to staging")
        jobs.ci.extra.jobs.append(
            ZervFlowJob("smoke-staging", "uses: company/smoke.yml@v1\n", (other,))
        )
        return jobs


class CdJobOtherLabel(CompanyService):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        other = GitHubLabel("Deploy", "0e8a16", "Deploy it")
        jobs.cd.extra.jobs.append(ZervFlowJob("notify", "uses: company/notify.yml@v1\n", (other,)))
        return jobs


PRE_RELEASE = {
    "name": "pre-release",
    "color": "fbca04",
    "description": "Version this pull request as a pre-release and run its pre-release deploy jobs",
}
RELEASED = {
    "name": "released",
    "color": "ededed",
    "description": "Added by semantic-release to each issue and pull request in a release",
}
SEMANTIC_RELEASE = {
    "name": "semantic-release",
    "color": "ededed",
    "description": "Added by semantic-release to its failed release issue",
}


def _write_own_released(project: Path) -> None:
    marker = "    # your own labels go below\n"
    ours = '    - name: "released"\n      color: "000000"\n      description: "Ours"\n'
    path = project / SETTINGS
    path.write_text(path.read_text().replace(marker, marker + ours))


class TestWithLabels:
    def test_a_job_name_not_in_the_set_fails_naming_the_job_and_the_set(self) -> None:
        with pytest.raises(
            ManagedContentError, match=r"no job 'release'.*'nightly'.*'semantic-release'"
        ):
            _with_labels(ZERV_CD_VERSIONING, "release", NIGHTLY)


class TestFlowLabels:
    def test_the_default_flow_writes_pre_release_and_both_semantic_release_labels(
        self, tmp_path: Path
    ) -> None:
        assert _settings(FlowWithSettings, tmp_path) == {
            "repository": {"delete_branch_on_merge": True},
            "labels": [PRE_RELEASE, RELEASED, SEMANTIC_RELEASE],
            "rulesets": None,
        }

    def test_the_gate_and_a_ci_deploy_job_write_their_labels(self, tmp_path: Path) -> None:
        assert _settings(CompanyService, tmp_path) == {
            "repository": {"delete_branch_on_merge": True},
            "labels": [
                {
                    "name": "deploy",
                    "color": "0e8a16",
                    "description": "Run the deploy jobs gated on this label",
                },
                {
                    "name": "deploy-staging",
                    "color": "1d76db",
                    "description": "Deploy this pull request to staging",
                },
                PRE_RELEASE,
                RELEASED,
                SEMANTIC_RELEASE,
            ],
            "rulesets": None,
        }

    def test_minimal_versioning_drops_pre_release(self, tmp_path: Path) -> None:
        names = [label["name"] for label in _settings(MinimalVersioning, tmp_path)["labels"]]

        assert names == ["deploy", "deploy-staging", "released", "semantic-release"]

    def test_a_flow_without_the_semantic_release_job_drops_both_its_labels(
        self, tmp_path: Path
    ) -> None:
        names = [label["name"] for label in _settings(NoSemanticReleaseJob, tmp_path)["labels"]]

        assert names == ["deploy", "deploy-staging", "pre-release"]

    def test_a_new_job_in_place_of_semantic_release_drops_both_its_labels(
        self, tmp_path: Path
    ) -> None:
        assert _settings(NewSemanticReleaseJob, tmp_path)["labels"] == [PRE_RELEASE]

    def test_an_edited_copy_of_the_semantic_release_job_keeps_both_its_labels(
        self, tmp_path: Path
    ) -> None:
        labels = _settings(EditedSemanticReleaseJob, tmp_path)["labels"]

        assert labels == [PRE_RELEASE, RELEASED, SEMANTIC_RELEASE]

    def test_the_same_semantic_release_label_declared_by_hand_is_listed_once(
        self, tmp_path: Path
    ) -> None:
        labels = _settings(DeclaresSemanticRelease, tmp_path)["labels"]

        assert labels == [PRE_RELEASE, RELEASED, SEMANTIC_RELEASE]

    def test_semantic_release_declared_by_hand_in_another_colour_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(RecoloursSemanticRelease, tmp_path, capsys)

        assert "'semantic-release'" in err
        assert "'ededed'" in err
        assert "'d73a4a'" in err

    def test_released_written_by_hand_fails_naming_the_flow_space(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _settings(FlowWithSettings, tmp_path)
        _write_own_released(tmp_path)

        err = sync_error(FlowWithSettings, tmp_path, capsys, records_edits=True)

        assert "label 'released' is written in the editable block 'labels'" in err
        assert "declared by ZervFlowGitHubActionsSpace" in err

    def test_dropping_the_declared_released_after_the_error_keeps_the_one_written_by_hand(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _settings(FlowWithSettings, tmp_path)
        _write_own_released(tmp_path)
        sync_error(FlowWithSettings, tmp_path, capsys, records_edits=True)

        assert _settings(KeepsItsOwnReleased, tmp_path)["labels"] == [
            PRE_RELEASE,
            SEMANTIC_RELEASE,
            {"name": "released", "color": "000000", "description": "Ours"},
        ]

    def test_replacing_a_gate_at_its_index_replaces_its_label(self, tmp_path: Path) -> None:
        names = [label["name"] for label in _settings(ReplacesTheGate, tmp_path)["labels"]]

        assert names == [
            "deploy-staging",
            "pre-release",
            "release",
            "released",
            "semantic-release",
        ]


NIGHTLY = GitHubLabel("nightly", "5319e7", "Run the slow tests too")


class ShippedChecks(FlowWithSettings):
    zerv_flow = ZERV_FLOW

    def _get_ci_steps(self) -> dict[str, CiStep]:
        step = CiStep(
            "after_install",
            "- name: report\n  run: echo\n",
            secrets=frozenset({"REPORT_TOKEN"}),
            permissions={"pull-requests": TokenPermission("read", "read the pull request")},
        )
        return {**super()._get_ci_steps(), "report": step}


class LabelledChecks(ShippedChecks):
    zerv_flow = ZervFlowJobs(
        ci=ZervFlowWorkflow(
            versioning=ZERV_CI_VERSIONING,
            checks=[replace(job, labels=(NIGHTLY,)) for job in (ZERV_TEST, ZERV_LINT)],
        ),
        cd=ZERV_FLOW.cd,
        workflows=ZERV_FLOW.workflows,
    )


class TestLabelledCallers:
    def test_the_test_and_lint_jobs_render_the_same_with_labels_added(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        shipped, labelled = tmp_path_factory.mktemp("shipped"), tmp_path_factory.mktemp("labelled")
        _settings(ShippedChecks, shipped)
        names = [label["name"] for label in _settings(LabelledChecks, labelled)["labels"]]

        ci = (labelled / CI).read_text()
        assert names == ["nightly", "pre-release", "released", "semantic-release"]
        assert ci == (shipped / CI).read_text()
        for job in ("test", "lint"):
            rendered = yaml.safe_load(ci)["jobs"][job]
            assert rendered["permissions"] == {"contents": "read", "pull-requests": "read"}
            assert rendered["secrets"] == {"REPORT_TOKEN": "${{ secrets.REPORT_TOKEN }}"}


class TestLabelClash:
    def test_two_jobs_declaring_one_label_differently_fail_naming_both(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(TwoJobsOneLabel, tmp_path, capsys)

        assert "zerv flow ci" in err
        assert "'deploy-staging'" in err
        assert "'smoke-staging'" in err
        assert "000000" in err
        assert "1d76db" in err

    def test_a_clash_across_workflows_names_both_workflows(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(CdJobOtherLabel, tmp_path, capsys)

        assert "ci job 'check-deploy-label' and cd job 'notify'" in err
        assert "'Deploy'" in err


class ShipLabelSpace(GitHubSettingsSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), GitHubLabel("Deploy", "ffffff", "Ship it")]


class SpaceAndFlowClash(CompanyService, ShipLabelSpace): ...


class SpaceAndTwoJobsClash(TwoJobsOneLabel, ShipLabelSpace): ...


class TestSpaceAndFlowClash:
    def test_a_space_and_a_flow_job_declaring_one_label_differently_fail_naming_both_spaces(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(SpaceAndFlowClash, tmp_path, capsys)

        assert "declared by both ShipLabelSpace as 'Deploy'" in err
        assert "ZervFlowGitHubActionsSpace as 'deploy'" in err
        assert "_get_github_labels()" in err

    def test_two_clashing_jobs_are_named_before_a_clashing_space(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        err = sync_error(SpaceAndTwoJobsClash, tmp_path, capsys)

        assert "'deploy-staging' and 'smoke-staging'" in err
        assert "ShipLabelSpace" not in err


class TestExportedLabels:
    def test_a_repo_job_declares_the_exported_label_as_one_entry(self, tmp_path: Path) -> None:
        class ReadsPreRelease(FlowWithSettings):
            def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
                jobs = super()._get_zerv_flow_jobs()
                job = ZervFlowJob("mine", "uses: company/mine.yml@v1\n", (PRE_RELEASE_LABEL,))
                jobs.cd.extra.jobs.append(job)
                return jobs

        labels = _settings(ReadsPreRelease, tmp_path)["labels"]

        assert labels == [PRE_RELEASE, RELEASED, SEMANTIC_RELEASE]


BLOCKED = GitHubLabel("blocked", "b60205", "Waiting on another change")


class TriageSpace(GitHubSettingsSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return [*super()._get_github_labels(), BLOCKED]

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [
            *super()._get_github_repository_settings(),
            GitHubRepositorySetting("has_wiki", False),
        ]


SQUASH_SETTINGS = {
    "allow_merge_commit": False,
    "allow_rebase_merge": False,
    "allow_squash_merge": True,
    "squash_merge_commit_message": "COMMIT_MESSAGES",
    "squash_merge_commit_title": "PR_TITLE",
}
BASE_ORDERS = [
    *permutations((GitHubSettingsSpace, ZervFlowGitHubActionsSpace)),
    *permutations((ZervFlowGitHubSettingsSpace, ZervFlowGitHubActionsSpace)),
    *permutations((TriageSpace, ZervFlowGitHubActionsSpace, PythonLibSpace)),
    (TriageSpace, ZervFlowGitHubSettingsSpace, ZervFlowGitHubActionsSpace, PythonLibSpace),
    (ZervFlowGitHubActionsSpace, ZervFlowGitHubSettingsSpace, PythonLibSpace, TriageSpace),
    (PythonLibSpace, ZervFlowGitHubActionsSpace, TriageSpace, ZervFlowGitHubSettingsSpace),
    (ZervFlowGitHubSettingsSpace, PythonLibSpace, TriageSpace, ZervFlowGitHubActionsSpace),
]
SLOW_BASE_ORDERS = [
    bases
    for bases in permutations(
        (TriageSpace, ZervFlowGitHubSettingsSpace, ZervFlowGitHubActionsSpace, PythonLibSpace)
    )
    if bases not in BASE_ORDERS
]


class TestBaseOrder:
    @pytest.mark.parametrize(
        "bases",
        [*BASE_ORDERS, *(pytest.param(o, marks=pytest.mark.slow) for o in SLOW_BASE_ORDERS)],
        ids=lambda bases: "-".join(base.__name__ for base in bases),
    )
    def test_every_order_of_the_bases_collects_every_label_and_setting(
        self, bases: tuple[type[BaseSpace], ...], tmp_path: Path
    ) -> None:
        bakebook = type("MyBakebook", bases, {"bake_manage_content": True})

        settings = _settings(bakebook, tmp_path)

        triage = TriageSpace in bases
        squash = ZervFlowGitHubSettingsSpace in bases
        assert [label["name"] for label in settings["labels"]] == [
            *(["blocked"] if triage else []),
            "pre-release",
            "released",
            "semantic-release",
        ]
        assert settings["repository"] == {
            "delete_branch_on_merge": True,
            **(SQUASH_SETTINGS if squash else {}),
            **({"has_wiki": False} if triage else {}),
        }


class FlowOnly(ZervFlowGitHubActionsSpace):
    bake_manage_content = True
    zerv_flow = COMPANY_SERVICE


class FlowOnlyWithClash(FlowOnly):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        other = GitHubLabel("deploy-staging", "000000", "Deploy to staging")
        jobs.ci.extra.jobs.append(ZervFlowJob("smoke", "uses: company/smoke.yml@v1\n", (other,)))
        return jobs


class TestWithoutTheSettingsSpace:
    @pytest.mark.parametrize("bakebook", [FlowOnly, FlowOnlyWithClash])
    def test_a_flow_repo_writes_its_workflows_and_no_settings_file(
        self, bakebook: type[BaseSpace], tmp_path: Path
    ) -> None:
        with in_project(tmp_path):
            bakebook().managed_content_sync()

        assert (tmp_path / CI).exists()
        assert not (tmp_path / SETTINGS).exists()
