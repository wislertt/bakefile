import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from bakelib.spaces.base.steps import OWN_REPO
from bakelib.spaces.python.space import CODECOV, SONARQUBE_SCAN

REPO_ROOT = Path(__file__).resolve().parents[5]
SNAPSHOTS = (
    REPO_ROOT / "tests/unit/bakelib/managed_content/expected/bakelib/spaces/github_actions/managed"
)
OWN_WORKFLOWS = REPO_ROOT / ".github/workflows"
# a workflow_run run's own pull_request is absent, so its gate reads the triggering run's repo
WORKFLOW_RUN_OWN_REPO = "github.event.workflow_run.head_repository.full_name == github.repository"
BAKE_DEPLOY = re.compile(r"\bbake deploy(?![\w-])")
LOCAL_WORKFLOW = re.compile(r"^[.$]/\.github/workflows/(?P<name>[^/@]+)$")
# minting an OIDC token writes nothing, and a fork's run gets none, so the test job keeps it
NOT_A_WRITE = frozenset({"id-token"})


def _workflow_name(path: Path) -> str:
    return path.name.removesuffix(".expected").split("@", 1)[0]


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
    return _runs_bake_deploy(job) or (called is not None and called["name"] in deploying_workflows)


def _triggers(workflow: dict) -> set[str]:
    # PyYAML reads the key `on` as True
    triggers = workflow.get("on", workflow.get(True)) or {}
    return {triggers} if isinstance(triggers, str) else set(triggers)


# the depth before each character, outside string literals; None inside one
def _depths(condition: str) -> list[int | None]:
    depths, depth, quoted = [], 0, False
    for char in condition:
        quoted ^= char == "'"
        depths.append(None if quoted or char == "'" else depth)
        depth += {"(": 1, ")": -1}.get(char, 0) if not quoted else 0
    return depths


def _top_level_split(condition: str, operator: str) -> list[str]:
    depths = _depths(condition)
    cuts = [
        index
        for index in range(len(condition))
        if depths[index] == 0 and condition.startswith(operator, index)
    ]
    starts = [0, *(cut + len(operator) for cut in cuts)]
    return [condition[a:b].strip() for a, b in zip(starts, [*cuts, len(condition)], strict=True)]


def _unwrap(condition: str) -> str:
    condition = condition.strip()
    # outer parentheses wrap the whole condition when the depth never drops back to 0 inside
    while condition.startswith("(") and condition.endswith(")") and 0 not in _depths(condition)[1:]:
        condition = condition[1:-1].strip()
    return condition


# a gate guards the job only as the whole condition or a top-level && conjunct
def _is_gated(job: dict, workflow: dict) -> bool:
    gates = {_unwrap(OWN_REPO)}
    gates |= {WORKFLOW_RUN_OWN_REPO} if "workflow_run" in _triggers(workflow) else set()
    condition = _unwrap(str(job.get("if", "")).strip().removeprefix("${{").removesuffix("}}"))
    if condition in gates:
        return True
    if len(_top_level_split(condition, "||")) > 1:
        return False
    return any(_unwrap(part) in gates for part in _top_level_split(condition, "&&"))


def fork_rule_problems(workflows: dict[str, dict]) -> list[str]:
    deploying = {
        _workflow_name(Path(key))
        for key, workflow in workflows.items()
        if any(_runs_bake_deploy(job) for job in workflow["jobs"].values())
    }
    problems = []
    for key, workflow in workflows.items():
        if "pull_request_target" in _triggers(workflow):
            problems.append(f"{key}: triggers on pull_request_target")
        for name, job in workflow["jobs"].items():
            reasons = [f"holds {grant}" for grant in _writes(job, workflow)]
            reasons += ["deploys"] if _deploys(job, deploying) else []
            if reasons and not _is_gated(job, workflow):
                problems.append(f"{key}: job {name} {', '.join(reasons)} with no own-repo gate")
    return problems


def _load(paths: list[Path]) -> dict[str, dict]:
    loaded = {str(path.relative_to(REPO_ROOT)): yaml.safe_load(path.read_text()) for path in paths}
    return {key: workflow for key, workflow in loaded.items() if "jobs" in workflow}


def _shipped_workflows() -> dict[str, dict]:
    snapshots = [
        path
        for path in SNAPSHOTS.glob("*.yml*.expected")
        if not path.name.endswith(".blocks.expected")
    ]
    return _load([*snapshots, *OWN_WORKFLOWS.glob("*.yml")])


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
        workflows = _shipped_workflows()

        assert any(key.startswith(".github/") for key in workflows)
        assert fork_rule_problems(workflows) == []

    def test_the_walk_sees_the_jobs_the_rule_covers(self) -> None:
        workflows = _shipped_workflows()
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
            "deploy-crates",
            "deploy-report",
            "record-deploy-events",
        } <= jobs
        assert "test" not in jobs

    @pytest.mark.parametrize(
        ("job", "reason"),
        [
            ({"steps": [{"run": "bake deploy --registry pypi"}]}, "deploys"),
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
        "triggers",
        ["pull_request_target", ["push", "pull_request_target"], {"pull_request_target": {}}],
    )
    def test_a_workflow_triggered_by_pull_request_target_fails(self, triggers: object) -> None:
        workflows = {"ci.yml": {"on": triggers, "jobs": {"test": {"steps": [{"run": "x"}]}}}}

        assert fork_rule_problems(workflows) == ["ci.yml: triggers on pull_request_target"]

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

    def test_the_coverage_and_sonar_steps_use_the_gate(self) -> None:
        assert f"&& {OWN_REPO} }}}}" in CODECOV
        assert SONARQUBE_SCAN.count(f"&& {OWN_REPO} }}}}") == 2
