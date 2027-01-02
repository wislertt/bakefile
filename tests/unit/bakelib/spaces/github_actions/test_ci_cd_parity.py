import copy
import functools
import re
from collections.abc import Callable, Iterator
from pathlib import PurePosixPath

import pytest

from bakelib.spaces.base.steps import OWN_REPO
from tests.utils.shipped_workflows import (
    LOCAL_WORKFLOW,
    shipped_workflows,
    top_level_split,
    triggers_of,
    unwrap,
    workflow_name,
)

# jobs that gate, version, tag, release, deploy or read labels: ci and cd differ here by design
NOT_CHECKS = frozenset(
    {
        "check-trust",
        "check-pre-release",
        "zerv-versioning",
        "tag-pre-release",
        "semantic-release",
        "create-version-prefix-tags",
        "check-deploy-label",
        "check-deploy-env-labels",
        "deploy-pypi",
        "deploy-test-pypi",
        "check-deploy-pypi",
        "check-deploy-test-pypi",
        "deploy-crates",
        "check-deploy-crates",
        "deploy-npm",
        "check-deploy-npm",
        "deploy-local-npm",
    }
)
# Spaces of the template tests that change ci alone, so they have no cd snapshot
CI_ONLY_SNAPSHOTS = {"ZervFlowGatesSpace", "ZervFlowMinimalSpace", "ZervFlowStepsSpace"}
PULL_REQUEST_TYPES = {"opened", "synchronize", "reopened"}
# each workflow keeps its own caches (docs/reference/ci-caching.md), so its name is in the key
CACHE_KEY = "CACHE_KEY_PREFIX"
FILTERS = {"paths", "paths-ignore"}
RUN_KIND = re.compile(
    r"\bgithub\s*(\.\s*|\[\s*')(event|ref|head_ref|base_ref|workflow)"
    r"|\btoJSON\(\s*github\s*\)"
    r"|\bGITHUB_(EVENT|REF|HEAD_REF|BASE_REF|WORKFLOW)",
    re.IGNORECASE,
)


def _called(job: dict) -> str | None:
    called = LOCAL_WORKFLOW.match(str(job.get("uses", "")))
    return called["name"] if called else None


def _needs(job: dict) -> set[str]:
    needs = job.get("needs") or []
    return {needs} if isinstance(needs, str) else set(needs)


def _checks(workflow: dict) -> dict[str, dict]:
    return {
        name: {**job, "needs": _needs(job)}
        for name, job in workflow["jobs"].items()
        if name not in NOT_CHECKS
    }


# a run on the repo's own pull request passes the own-repo gate, as a merge's run does
def _without_own_repo_gate(condition: str) -> str:
    bare = unwrap(condition.strip().removeprefix("${{").removesuffix("}}"))
    if bare == unwrap(OWN_REPO):
        return ""
    if len(top_level_split(bare, "||")) > 1:
        return bare
    parts = top_level_split(bare, "&&")
    return " && ".join(part for part in parts if unwrap(part) != unwrap(OWN_REPO))


def _limits(value: object, where: str) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "continue-on-error" and item is not False:
                yield f"{where}: may fail unseen (continue-on-error)"
            elif key == "if":
                yield from _limits(_without_own_repo_gate(str(item)), f"{where}.if")
            elif key != CACHE_KEY:
                yield from _limits(item, f"{where}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _limits(item, f"{where}[{index}]")
    elif RUN_KIND.search(str(value)):
        yield f"{where}: depends on the event, the ref or the calling workflow"


def _differences(ci: dict, cd: dict, where: str) -> Iterator[str]:
    for key in sorted({*ci, *cd}):
        if ci.get(key) != cd.get(key):
            yield f"{where}: {key} differs between ci and cd"


def _trigger_problems(key: str, workflow: dict, event: str) -> Iterator[str]:
    if event not in triggers_of(workflow):
        yield f"{key}: does not run on {event}"
        return
    triggers = workflow.get("on", workflow.get(True))
    options = (triggers.get(event) if isinstance(triggers, dict) else None) or {}
    skipping = FILTERS | ({"branches", "branches-ignore"} if event == "pull_request" else set())
    for option in sorted(skipping & set(options)):
        yield f"{key}: {event} is limited by {option}"
    types = set(options.get("types", PULL_REQUEST_TYPES))
    if event == "pull_request" and not types >= PULL_REQUEST_TYPES:
        yield f"{key}: pull_request is limited by types"


# a job whose needs are skipped is skipped too, so a condition on a needed job limits the check
def _needed_job_problems(key: str, workflow: dict, *, any_condition: bool) -> Iterator[str]:
    jobs = workflow["jobs"]
    todo = {need for job in _checks(workflow).values() for need in job["needs"]}
    seen: set[str] = set()
    while todo:
        name = todo.pop()
        seen.add(name)
        todo |= _needs(jobs[name]) - seen
        condition = _without_own_repo_gate(str(jobs[name].get("if", "")))
        if name in NOT_CHECKS and condition and (any_condition or RUN_KIND.search(condition)):
            yield f"{key}: a check needs {name}, which has a condition"


def _pair_problems(ci_key: str, ci: dict, cd_key: str, cd: dict) -> Iterator[str]:
    yield from _trigger_problems(ci_key, ci, "pull_request")
    yield from _trigger_problems(cd_key, cd, "push")
    ci_checks, cd_checks = _checks(ci), _checks(cd)
    for name in sorted({*ci_checks, *cd_checks}):
        if name not in cd_checks:
            yield f"{cd_key}: has no check {name}, which ci runs"
        elif name not in ci_checks:
            yield f"{ci_key}: has no check {name}, which cd runs"
        else:
            yield from _differences(ci_checks[name], cd_checks[name], f"{ci_key}: {name}")
    shared = ("env", "defaults", "permissions")
    yield from _differences(
        {key: ci.get(key) for key in shared}, {key: cd.get(key) for key in shared}, ci_key
    )
    for key, workflow, checks in ((ci_key, ci, ci_checks), (cd_key, cd, cd_checks)):
        yield from _limits(workflow.get("env"), f"{key}: env")
        for name, job in checks.items():
            yield from _limits(job, f"{key}: {name}")
        yield from _needed_job_problems(key, workflow, any_condition=workflow is ci)


def _called_problems(workflows: dict[str, dict], callers: set[str]) -> Iterator[str]:
    todo = {
        (str(PurePosixPath(key).parent), called)
        for key in callers
        for job in _checks(workflows[key]).values()
        if (called := _called(job))
    }
    seen: set[tuple[str, str]] = set()
    while todo:
        folder, name = target = todo.pop()
        seen.add(target)
        copies = {
            key: workflow
            for key, workflow in workflows.items()
            if str(PurePosixPath(key).parent) == folder and workflow_name(key) == name
        }
        if not copies:
            yield f"{folder}: has no {name}, which a check calls"
        for key, workflow in copies.items():
            body = {part: workflow[part] for part in workflow if part not in ("on", True)}
            yield from _limits(body, key)
            nested = {called for job in workflow["jobs"].values() if (called := _called(job))}
            todo |= {(folder, called) for called in nested} - seen


def _cd_key(ci_key: str) -> str:
    folder, name = ci_key.rsplit("/", 1)
    return f"{folder}/{name.replace('ci.yml', 'cd.yml', 1)}"


def _keys(workflows: dict[str, dict], name: str) -> set[str]:
    return {key for key in workflows if workflow_name(key) == name}


def parity_problems(workflows: dict[str, dict]) -> list[str]:
    pairs = {ci: _cd_key(ci) for ci in _keys(workflows, "ci.yml") if _cd_key(ci) in workflows}
    problems = [
        problem
        for ci, cd in pairs.items()
        for problem in _pair_problems(ci, workflows[ci], cd, workflows[cd])
    ]
    return sorted([*problems, *_called_problems(workflows, {*pairs, *pairs.values()})])


OWN = ".github/workflows"


@functools.cache
def _own_workflows() -> dict[str, dict]:
    return {key: w for key, w in shipped_workflows().items() if key.startswith(OWN)}


def _both(change: Callable[[dict], object]) -> Callable[[dict[str, dict]], object]:
    def mutate(workflows: dict[str, dict]) -> None:
        change(workflows[f"{OWN}/ci.yml"])
        change(workflows[f"{OWN}/cd.yml"])

    return mutate


def _in(name: str, change: Callable[[dict], object]) -> Callable[[dict[str, dict]], object]:
    return lambda workflows: change(workflows[f"{OWN}/{name}"])


ON_PULL_REQUESTS = "${{ github.event_name == 'pull_request' }}"
ON_LABEL = "${{ needs.check-pre-release.outputs.has_label == 'true' }}"
ON_INDEXED_EVENT = "${{ github['event_name'] == 'pull_request' }}"
TO_JSON = "${{ toJSON(github) }}"
RUN_KIND_PROBLEM = "depends on the event, the ref or the calling workflow"
UNSEEN_PROBLEM = "may fail unseen (continue-on-error)"

MUTATIONS = {
    "ci drops the build": (
        _in("ci.yml", lambda w: w["jobs"].pop("build")),
        [f"{OWN}/ci.yml: has no check build, which cd runs"],
    ),
    "ci builds on a label": (
        _in("ci.yml", lambda w: w["jobs"]["build"].update({"if": ON_LABEL})),
        [f"{OWN}/ci.yml: build: if differs between ci and cd"],
    ),
    "ci sets an env": (
        _in("ci.yml", lambda w: w.update(env={"FAST": "1"})),
        [f"{OWN}/ci.yml: env differs between ci and cd"],
    ),
    "ci computes a version only on a label": (
        _in("ci.yml", lambda w: w["jobs"]["zerv-versioning"].update({"if": ON_LABEL})),
        [f"{OWN}/ci.yml: a check needs zerv-versioning, which has a condition"],
    ),
    "ci skips some paths": (
        _in("ci.yml", lambda w: w[True]["pull_request"].update({"paths-ignore": ["docs/**"]})),
        [f"{OWN}/ci.yml: pull_request is limited by paths-ignore"],
    ),
    "ci skips new pushes": (
        _in("ci.yml", lambda w: w[True]["pull_request"].update(types=["opened"])),
        [f"{OWN}/ci.yml: pull_request is limited by types"],
    ),
    "ci stops running on pull requests": (
        _in("ci.yml", lambda w: w[True].pop("pull_request")),
        [f"{OWN}/ci.yml: does not run on pull_request"],
    ),
    "both limit a check to pull requests": (
        _both(lambda w: w["jobs"]["lint"].update({"if": ON_PULL_REQUESTS})),
        [f"{OWN}/{name}.yml: lint.if: {RUN_KIND_PROBLEM}" for name in ("cd", "ci")],
    ),
    "both limit a check by an or beside the own-repo gate": (
        _both(
            lambda w: w["jobs"]["lint"].update(
                {"if": f"${{{{ github.ref_name == 'main' || {OWN_REPO} }}}}"}
            )
        ),
        [f"{OWN}/{name}.yml: lint.if: {RUN_KIND_PROBLEM}" for name in ("cd", "ci")],
    ),
    "both let a check fail": (
        _both(lambda w: w["jobs"]["lint"].update({"continue-on-error": True})),
        [f"{OWN}/{name}.yml: lint: {UNSEEN_PROBLEM}" for name in ("cd", "ci")],
    ),
    "a called check skips a job by event": (
        _in("test.yml", lambda w: w["jobs"]["test"].update({"if": ON_PULL_REQUESTS})),
        [f"{OWN}/test.yml.jobs.test.if: {RUN_KIND_PROBLEM}"],
    ),
    "a called check is missing": (
        lambda workflows: workflows.pop(f"{OWN}/demo.yml"),
        [f"{OWN}: has no demo.yml, which a check calls"],
    ),
    "cd drops a check": (
        _in("cd.yml", lambda w: w["jobs"].pop("demo")),
        [f"{OWN}/cd.yml: has no check demo, which ci runs"],
    ),
    "a called check lets a step fail": (
        _in(
            "demo.yml", lambda w: w["jobs"]["demo"]["steps"][0].update({"continue-on-error": True})
        ),
        [f"{OWN}/demo.yml.jobs.demo.steps[0]: {UNSEEN_PROBLEM}"],
    ),
    "a check called by a called check lets a step fail": (
        _in(
            "test-leg.yml",
            lambda w: w["jobs"]["test"]["steps"][0].update({"continue-on-error": True}),
        ),
        [f"{OWN}/test-leg.yml.jobs.test.steps[0]: {UNSEEN_PROBLEM}"],
    ),
    "a called check reads the event by index": (
        _in("demo.yml", lambda w: w["jobs"]["demo"].update({"if": ON_INDEXED_EVENT})),
        [f"{OWN}/demo.yml.jobs.demo.if: {RUN_KIND_PROBLEM}"],
    ),
    "a called script reads the ref": (
        _in("demo.yml", lambda w: w["jobs"]["demo"]["steps"][0].update(run='echo "$GITHUB_REF"')),
        [f"{OWN}/demo.yml.jobs.demo.steps[0].run: {RUN_KIND_PROBLEM}"],
    ),
    "a called step reads the whole github context": (
        _in("demo.yml", lambda w: w["jobs"]["demo"]["steps"][0].update(env={"ALL": TO_JSON})),
        [f"{OWN}/demo.yml.jobs.demo.steps[0].env.ALL: {RUN_KIND_PROBLEM}"],
    ),
    "cd stops running on pushes": (
        _in("cd.yml", lambda w: w[True].pop("push")),
        [f"{OWN}/cd.yml: does not run on push"],
    ),
    "ci skips other target branches": (
        _in("ci.yml", lambda w: w[True]["pull_request"].update(branches=["main"])),
        [f"{OWN}/ci.yml: pull_request is limited by branches"],
    ),
    "cd computes a version only by event": (
        _in("cd.yml", lambda w: w["jobs"]["zerv-versioning"].update({"if": ON_PULL_REQUESTS})),
        [f"{OWN}/cd.yml: a check needs zerv-versioning, which has a condition"],
    ),
    "a called check calls a missing one": (
        _in("test.yml", lambda w: w["jobs"].update(nested={"uses": f"$/{OWN}/nested.yml"})),
        [f"{OWN}: has no nested.yml, which a check calls"],
    ),
}


class TestCiCdParity:
    def test_ci_and_cd_run_the_same_checks_in_every_shipped_kind_and_here(self) -> None:
        assert parity_problems(shipped_workflows()) == []

    def test_every_ci_and_cd_is_compared(self) -> None:
        workflows = shipped_workflows()
        ci, cd = _keys(workflows, "ci.yml"), _keys(workflows, "cd.yml")

        assert f"{OWN}/cd.yml" in cd
        assert cd <= {_cd_key(key) for key in ci}
        unpaired = {key for key in ci if _cd_key(key) not in cd}
        assert {key.split("@")[1].split(".")[0] for key in unpaired} == CI_ONLY_SNAPSHOTS

    def test_the_comparison_sees_the_shipped_checks(self) -> None:
        workflows = shipped_workflows()

        seen = {name for key in _keys(workflows, "cd.yml") for name in _checks(workflows[key])}

        assert {"test", "lint", "build", "demo"} <= seen

    # cd skips versioning on a merge with nothing to release, and every job that needs it
    def test_no_cd_check_but_the_build_needs_the_version(self) -> None:
        workflows = shipped_workflows()

        needing = [
            f"{key}: {name}"
            for key in _keys(workflows, "cd.yml")
            for name, job in _checks(workflows[key]).items()
            if name != "build" and "zerv-versioning" in job["needs"]
        ]

        assert needing == []

    @pytest.mark.parametrize("mutation", MUTATIONS)
    def test_a_difference_or_a_limit_fails_naming_it(self, mutation: str) -> None:
        mutate, expected = MUTATIONS[mutation]
        workflows = copy.deepcopy(_own_workflows())

        mutate(workflows)

        assert parity_problems(workflows) == expected

    def test_a_limit_in_one_shipped_kind_s_called_check_fails(self) -> None:
        workflows = copy.deepcopy(shipped_workflows())
        key = next(key for key in workflows if key.endswith("test.yml@ZervFlowRustSpace.expected"))
        workflows[key]["jobs"]["test"]["if"] = ON_PULL_REQUESTS

        assert parity_problems(workflows) == [f"{key}.jobs.test.if: {RUN_KIND_PROBLEM}"]
