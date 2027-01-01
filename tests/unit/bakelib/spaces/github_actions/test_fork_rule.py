import re
from types import SimpleNamespace

import pytest

from bakelib.spaces.base.steps import OWN_REPO, TRUSTED
from tests.utils.shipped_workflows import (
    LOCAL_WORKFLOW,
    shipped_workflows,
    top_level_split,
    triggers_of,
    unwrap,
    workflow_name,
)

# a workflow_run run's own pull_request is absent, so its gate reads the triggering run's repo
WORKFLOW_RUN_OWN_REPO = "github.event.workflow_run.head_repository.full_name == github.repository"
# build's exact pre-deploy line only checks what build made, so it runs on a fork's pull request too
BAKE_DEPLOY = re.compile(
    r'^(?!bake deploy --registry [\w-]+ --version "\$VERSION" --tier pre-deploy$)'
    r".*\bbake deploy(?![\w-])",
    re.MULTILINE,
)
PRE_DEPLOY = 'bake deploy --registry pypi --version "$VERSION" --tier pre-deploy'
# minting an OIDC token writes nothing, and a fork's run gets none
NOT_A_WRITE = frozenset({"id-token"})


def _runs_bake_deploy(job: dict) -> bool:
    return any(BAKE_DEPLOY.search(str(step.get("run", ""))) for step in job.get("steps") or [])


def _writes(job: dict, workflow: dict) -> list[str]:
    permissions = job.get("permissions", workflow.get("permissions"))
    if isinstance(permissions, str):
        return [permissions] if permissions == "write-all" else []
    return [
        f"{scope}: write"
        for scope, access in (permissions or {}).items()
        if access == "write" and scope not in NOT_A_WRITE
    ]


def _deploys(job: dict, deploying_workflows: set[str]) -> bool:
    called = LOCAL_WORKFLOW.match(str(job.get("uses", "")))
    # the upload job of a split Registry runs no bake, so its environment marks it
    return (
        _runs_bake_deploy(job)
        or "environment" in job
        or (called is not None and called["name"] in deploying_workflows)
    )


# the output is worth a gate only while check-trust sets it from the own-repo condition alone
def _decides_trust(job: dict) -> bool:
    return job.get("outputs") == {"trusted": "${{ steps.check-trust.outputs.trusted }}"} and job[
        "steps"
    ] == [
        {
            "name": "check-trust",
            "id": "check-trust",
            "env": {"TRUSTED": f"${{{{ {OWN_REPO} }}}}"},
            "shell": "bash",
            "run": 'echo "trusted=$TRUSTED" >> "$GITHUB_OUTPUT"',
        }
    ]


def _reads_check_trust(job: dict, workflow: dict) -> bool:
    needs = job.get("needs") or []
    needed = [needs] if isinstance(needs, str) else needs
    return "check-trust" in needed and _decides_trust(workflow["jobs"].get("check-trust", {}))


# a gate guards the job only as the whole condition or a top-level && conjunct
def _is_gated(job: dict, workflow: dict) -> bool:
    gates = {unwrap(OWN_REPO)}
    gates |= {WORKFLOW_RUN_OWN_REPO} if "workflow_run" in triggers_of(workflow) else set()
    gates |= {TRUSTED} if _reads_check_trust(job, workflow) else set()
    condition = unwrap(str(job.get("if", "")).strip().removeprefix("${{").removesuffix("}}"))
    if condition in gates:
        return True
    if len(top_level_split(condition, "||")) > 1:
        return False
    return any(unwrap(part) in gates for part in top_level_split(condition, "&&"))


def fork_rule_problems(workflows: dict[str, dict]) -> list[str]:
    deploying = {
        workflow_name(key)
        for key, workflow in workflows.items()
        if any(_runs_bake_deploy(job) for job in workflow["jobs"].values())
    }
    problems = []
    for key, workflow in workflows.items():
        if "pull_request_target" in triggers_of(workflow):
            problems.append(f"{key}: triggers on pull_request_target")
        for name, job in workflow["jobs"].items():
            reasons = [f"holds {grant}" for grant in _writes(job, workflow)]
            reasons += ["deploys"] if _deploys(job, deploying) else []
            if reasons and not _is_gated(job, workflow):
                problems.append(f"{key}: job {name} {', '.join(reasons)} with no own-repo gate")
    return problems


# GitHub reads a missing property, or one of null, as null
class _Null:
    def __getattr__(self, _name: str) -> "_Null":
        return self

    def __bool__(self) -> bool:
        return False


NULL = _Null()


class _GitHub(SimpleNamespace):
    def __getattr__(self, _name: str) -> _Null:
        return NULL


def _context(value: object) -> object:
    if isinstance(value, dict):
        return _GitHub(**{key: _context(item) for key, item in value.items()})
    return value


# evaluates an if: of ==, !=, !, &&, || and string literals, the subset the gate uses
def _passes(condition: str, event_name: str, event: dict) -> bool:
    assert set(re.findall(r"[!=&|]+", condition)) <= {"==", "!=", "!", "&&", "||"}, condition
    python = condition.replace("&&", " and ").replace("||", " or ")
    python = re.sub(r"!(?!=)", " not ", python)
    github = _context({"repository": "octo/widgets", "event_name": event_name, "event": event})
    return bool(eval(python, {"__builtins__": {}}, {"github": github}))


def _pull_request(head_repo: str) -> dict:
    return {"pull_request": {"head": {"repo": {"full_name": head_repo}}}}


class TestForkRule:
    def test_every_shipped_workflow_gates_its_deploying_and_writing_jobs(self) -> None:
        workflows = shipped_workflows()

        assert any(key.startswith(".github/") for key in workflows)
        assert fork_rule_problems(workflows) == []

    def test_every_generated_writing_job_of_ci_and_cd_reads_check_trust(self) -> None:
        workflows = {
            key: workflow
            for key, workflow in shipped_workflows().items()
            if workflow_name(key) in {"ci.yml", "cd.yml"}
        }
        inline = [
            f"{key}: {name}"
            for key, workflow in workflows.items()
            for name, job in workflow["jobs"].items()
            if OWN_REPO in str(job.get("if", ""))
        ]

        assert workflows
        assert inline == []

    def test_the_walk_sees_the_jobs_the_rule_covers(self) -> None:
        workflows = shipped_workflows()
        ungated = {
            key: {**workflow, "jobs": {n: {**j, "if": ""} for n, j in workflow["jobs"].items()}}
            for key, workflow in workflows.items()
        }

        jobs = {problem.split(": job ")[1].split()[0] for problem in fork_rule_problems(ungated)}

        assert {
            "tag-pre-release",
            "semantic-release",
            "create-version-prefix-tags",
            "deploy-pypi",
            "deploy-test-pypi",
            "check-deploy-pypi",
            "check-deploy-test-pypi",
            "deploy-crates",
            "deploy-report",
        } <= jobs
        assert "test" not in jobs

    @pytest.mark.parametrize(
        ("job", "reason"),
        [
            ({"steps": [{"run": "bake deploy --registry pypi"}]}, "deploys"),
            ({"steps": [{"run": "bake deploy --tier post-deploy"}]}, "deploys"),
            ({"steps": [{"run": "bake deploy --tier deploy --tier pre-deploy"}]}, "deploys"),
            ({"steps": [{"run": "bake deploy --include uv-publish --tier pre-deploy"}]}, "deploys"),
            ({"steps": [{"run": f"bake deploy && {PRE_DEPLOY}"}]}, "deploys"),
            ({"environment": "pypi", "steps": [{"run": "uv publish"}]}, "deploys"),
            ({"permissions": {"contents": "write"}, "steps": []}, "holds contents: write"),
            ({"permissions": "write-all", "steps": []}, "holds write-all"),
            ({"uses": "./.github/workflows/deploy-crates.yml"}, "deploys"),
        ],
    )
    def test_a_job_without_the_gate_fails_naming_it(self, job: dict, reason: str) -> None:
        workflows = {
            "ci.yml": {"on": {"pull_request": {}}, "jobs": {"publish": job}},
            "deploy-crates.yml": {
                "jobs": {
                    "deploy-crates": {
                        "if": f"${{{{ {OWN_REPO} }}}}",
                        "steps": [{"run": "bake deploy"}],
                    }
                }
            },
        }

        assert fork_rule_problems(workflows) == [
            f"ci.yml: job publish {reason} with no own-repo gate"
        ]

    @pytest.mark.parametrize(
        "condition",
        [
            f"${{{{ github.event_name == 'push' || {OWN_REPO} }}}}",
            f"${{{{ (github.event_name == 'push' || {OWN_REPO}) }}}}",
            f"${{{{ github.event_name == 'push' && true || {OWN_REPO} }}}}",
            f"${{{{ !{OWN_REPO} }}}}",
        ],
    )
    def test_a_gate_that_does_not_bind_the_whole_condition_fails(self, condition: str) -> None:
        workflows = {
            "ci.yml": {"jobs": {"publish": {"if": condition, "steps": [{"run": "bake deploy"}]}}}
        }

        assert fork_rule_problems(workflows) == [
            "ci.yml: job publish deploys with no own-repo gate"
        ]

    @pytest.mark.parametrize(
        "condition",
        [
            f"${{{{ {OWN_REPO} }}}}",
            OWN_REPO,
            f"${{{{ (github.event_name != 'push' || github.ref == 'main') && {OWN_REPO} }}}}",
            f"${{{{ ({OWN_REPO} && github.ref_name == 'main') }}}}",
        ],
    )
    def test_a_gate_as_the_whole_condition_or_a_top_level_conjunct_passes(
        self, condition: str
    ) -> None:
        workflows = {
            "ci.yml": {"jobs": {"publish": {"if": condition, "steps": [{"run": "bake deploy"}]}}}
        }

        assert fork_rule_problems(workflows) == []

    @pytest.mark.parametrize(
        ("needs", "trusted", "problems"),
        [
            ("check-trust", OWN_REPO, []),
            (["build", "check-trust"], OWN_REPO, []),
            ("build", OWN_REPO, ["ci.yml: job publish deploys with no own-repo gate"]),
            ("check-trust", "true", ["ci.yml: job publish deploys with no own-repo gate"]),
        ],
    )
    def test_the_check_trust_output_gates_a_job_that_needs_the_real_check(
        self, needs: str | list[str], trusted: str, problems: list[str]
    ) -> None:
        check_trust = {
            "outputs": {"trusted": "${{ steps.check-trust.outputs.trusted }}"},
            "steps": [
                {
                    "name": "check-trust",
                    "id": "check-trust",
                    "env": {"TRUSTED": f"${{{{ {trusted} }}}}"},
                    "shell": "bash",
                    "run": 'echo "trusted=$TRUSTED" >> "$GITHUB_OUTPUT"',
                }
            ],
        }
        publish = {
            "needs": needs,
            "if": f"${{{{ github.ref_name == 'main' && {TRUSTED} }}}}",
            "steps": [{"run": "bake deploy"}],
        }

        workflows = {"ci.yml": {"jobs": {"check-trust": check_trust, "publish": publish}}}

        assert fork_rule_problems(workflows) == problems

    @pytest.mark.parametrize(
        "triggers",
        ["pull_request_target", ["push", "pull_request_target"], {"pull_request_target": {}}],
    )
    def test_a_workflow_triggered_by_pull_request_target_fails(self, triggers: object) -> None:
        workflows = {"ci.yml": {"on": triggers, "jobs": {"test": {"steps": [{"run": "x"}]}}}}

        assert fork_rule_problems(workflows) == ["ci.yml: triggers on pull_request_target"]

    def test_a_job_that_runs_only_the_pre_deploy_tier_needs_no_gate(self) -> None:
        workflows = {"build.yml": {"jobs": {"build": {"steps": [{"run": PRE_DEPLOY}]}}}}

        assert fork_rule_problems(workflows) == []

    def test_a_job_with_only_an_oidc_token_and_no_deploy_needs_no_gate(self) -> None:
        workflows = {
            "test.yml": {
                "jobs": {"test": {"permissions": {"id-token": "write"}, "steps": [{"run": "x"}]}}
            }
        }

        assert fork_rule_problems(workflows) == []


class TestOwnRepoGate:
    @pytest.mark.parametrize("event_name", ["push", "workflow_dispatch", "schedule"])
    def test_a_run_without_a_pull_request_passes(self, event_name: str) -> None:
        assert _passes(OWN_REPO, event_name, {})

    def test_a_pull_request_from_the_repo_passes(self) -> None:
        assert _passes(OWN_REPO, "pull_request", _pull_request("octo/widgets"))

    def test_a_pull_request_from_a_fork_does_not(self) -> None:
        assert not _passes(OWN_REPO, "pull_request", _pull_request("mallory/widgets"))
