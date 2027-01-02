import copy
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, replace
from functools import partial
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Literal, get_args

from bake import Step, Steps
from bake.utils.exceptions import ContextNotAvailableError
from bakelib.managed_content import (
    BlockCheck,
    ManagedContent,
    ManagedContentError,
    ManagedFile,
    exit_on_error,
    read_file,
)
from bakelib.spaces.base.deployable import (
    DEFAULT_UNIT,
    DEPLOY_PHASE,
    POST_DEPLOY_PHASE,
    PRE_DEPLOY_PHASE,
    _DeployableSpace,
    deploy_unit,
)
from bakelib.spaces.base.steps import (
    CHECK_TRUST_JOB,
    OWN_REPO,
    TRUSTED,
    BuildTarget,
    CiStep,
    CiWorkflow,
    DeployJob,
    RegistryJob,
)
from bakelib.spaces.github_settings import GitHubLabel
from bakelib.spaces.github_settings._declarations import (
    _GitHubDeclarationsSpace,
    describe_entry,
    find_clash,
)
from bakelib.utils import Fetch
from bakelib.utils.deploy_units import deploy_unit_problem

from ._deploy_jobs import (
    BUILD_JOB,
    FIRST_LEG,
    VERSIONING_JOB,
    by_workflow,
    deploy_jobs,
    downloading_dist,
    is_split,
    pre_deploy_step,
)
from ._job_text import JOB_BODY_INDENT, as_lines, indent, pin_blocks
from ._shared_deploy_steps import check_shared_alias, move_shared_steps
from .shared_ci import (
    BUILD,
    SHARED_WORKFLOWS,
    TEST,
    TEST_LEG,
    TEST_LEGS,
    CallerNeeds,
    StackCi,
    check_read_only_jobs,
    count_uploads,
    fill_shared_workflows,
    install_step,
    passed_secrets,
    permissions_key,
)
from .space import GitHubActionsSpace

if TYPE_CHECKING:
    from bakelib.spaces.lib import Publisher

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
DEPLOY_REPORT = ".github/workflows/deploy-report.yml"
WORKFLOW_PATHS = {"ci": CI, "cd": CD}
REGRESSED_IN = ".github/workflows/regressed-in.yml"
SEMANTIC_PULL_REQUEST = ".github/workflows/semantic-pull-request.yml"
SECTIONS_HOOK = "zerv_flow_sections"
RULE = "# ===================================================="
JOB_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
# a job key as a repo may write it in a section's block: bare or quoted, a space before the colon
BLOCK_JOB_KEY = re.compile(
    rf"""^ {{4}}(?P<quote>["']?)(?P<name>{JOB_NAME})(?P=quote)[ \t]*:""", re.MULTILINE
)
JOB_KEY = re.compile(rf"""^(?P<quote>["']?)(?P<name>{JOB_NAME})(?P=quote)[ \t]*:""", re.MULTILINE)
JOB_FILE_KEY = re.compile(rf"(?P<name>{JOB_NAME}):")
# read as a package resource, since a zipped install has no folder next to this module
JOBS_DIR = files("bakelib.spaces.github_actions") / "zerv_flow_jobs"
# fixed text above each block for a repo's own jobs, so a job ending on its pin never touches it
ADDITIONAL_JOBS = "# additional jobs"
ONCE_PER_WORKFLOW = "a job name appears once per workflow, remove one of the two"
# each deploy section and whether its deploys have an Env
DEPLOY_SECTIONS = {"deploy_with_env": True, "deploy_without_env": False}
SECTION_TITLES = {
    "versioning": "Versioning",
    "checks": "Checks",
    "deploy_with_env": "Deployment with environment",
    "deploy_without_env": "Deployment without environment",
    "extra": "Extra",
}


@dataclass(frozen=True)
class ZervFlowJob:
    name: str
    text: str
    labels: tuple[GitHubLabel, ...] = ()


@dataclass
class ZervFlowSection:
    jobs: list[ZervFlowJob] = field(default_factory=list)
    shown: bool = False
    # set by the workflow that holds the section, for the errors that name it
    name: str = field(default="", init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        # a copy, so a list two sections were built from is not shared between them
        self.jobs = list(self.jobs)

    def index(self, name: str) -> int:
        for position, job in enumerate(self.jobs):
            if job.name == name:
                return position
        raise ManagedContentError(
            f"zerv flow: section {self.name!r} has no job {name!r}; it holds "
            f"{[job.name for job in self.jobs]}"
        )


ZervFlowSectionContent = ZervFlowSection | Iterable[ZervFlowJob]


def _as_section(content: ZervFlowSectionContent | None, name: str) -> ZervFlowSection:
    if isinstance(content, ZervFlowSection):
        section = ZervFlowSection(content.jobs, content.shown)
    else:
        section = ZervFlowSection(list(content or ()), shown=name == "versioning")
    section.name = name
    return section


@dataclass(init=False)
class ZervFlowWorkflow:
    versioning: ZervFlowSection
    checks: ZervFlowSection
    deploy_with_env: ZervFlowSection
    deploy_without_env: ZervFlowSection
    extra: ZervFlowSection

    def __init__(
        self,
        versioning: ZervFlowSectionContent | None = None,
        checks: ZervFlowSectionContent | None = None,
        deploy_with_env: ZervFlowSectionContent | None = None,
        deploy_without_env: ZervFlowSectionContent | None = None,
        extra: ZervFlowSectionContent | None = None,
    ) -> None:
        contents = (versioning, checks, deploy_with_env, deploy_without_env, extra)
        for section_field, content in zip(fields(self), contents, strict=True):
            setattr(self, section_field.name, content)

    def __setattr__(self, name: str, content: ZervFlowSectionContent | None) -> None:
        # always a new section, so one assigned to two places is neither shared nor renamed
        super().__setattr__(name, _as_section(content, name))


def _sections_of(workflow: ZervFlowWorkflow) -> Iterator[ZervFlowSection]:
    return (getattr(workflow, section_field.name) for section_field in fields(workflow))


@dataclass
class ZervFlowJobs:
    ci: ZervFlowWorkflow = field(default_factory=ZervFlowWorkflow)
    cd: ZervFlowWorkflow = field(default_factory=ZervFlowWorkflow)
    workflows: dict[str, ManagedFile] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # a copy, so a dict two kinds were built from is not shared between them
        self.workflows = dict(self.workflows)


def _job_file_bodies(path: Path | Traversable) -> dict[str, list[str]]:
    bodies: dict[str, list[str]] = {}
    body: list[str] | None = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(keepends=True), 1):
        if not line.strip():
            if body is not None:
                body.append("\n")
        elif key := JOB_FILE_KEY.fullmatch(line.rstrip()):
            if key["name"] in bodies:
                raise ManagedContentError(
                    f"zerv flow jobs file {path}: line {number} is job {key['name']!r} a "
                    f"second time; a job name appears once per file"
                )
            body = bodies[key["name"]] = []
        elif body is not None and line.startswith(JOB_BODY_INDENT):
            body.append(line.removeprefix(JOB_BODY_INDENT))
        else:
            raise ManagedContentError(
                f"zerv flow jobs file {path}: line {number} is neither a job key at column 0 "
                f"(`name:` alone on its line) nor a line of a job's body, indented four spaces "
                f"or more under its key"
            )
    return bodies


def read_zerv_flow_jobs(path: Path | Traversable) -> tuple[ZervFlowJob, ...]:
    bodies = _job_file_bodies(path)
    if not bodies:
        raise ManagedContentError(
            f"zerv flow jobs file {path}: no job found; write each job's key at column 0 with "
            f"its body indented four spaces below it"
        )
    jobs = [ZervFlowJob(name, "".join(lines).rstrip() + "\n") for name, lines in bodies.items()]
    for job in jobs:
        if not job.text.strip():
            raise ManagedContentError(
                f"zerv flow jobs file {path}: job {job.name!r} has no body; indent it four "
                f"spaces under the job's key"
            )
    return tuple(jobs)


def _with_labels(
    jobs: tuple[ZervFlowJob, ...], job_name: str, *labels: GitHubLabel
) -> tuple[ZervFlowJob, ...]:
    names = [job.name for job in jobs]
    if job_name not in names:
        raise ManagedContentError(
            f"zerv flow: no job {job_name!r} to carry labels {[label.name for label in labels]}; "
            f"the set holds {names}"
        )
    return tuple(replace(job, labels=labels) if job.name == job_name else job for job in jobs)


PRE_RELEASE_LABEL = GitHubLabel(
    "pre-release",
    "fbca04",
    "Version this pull request as a pre-release and run its pre-release deploy jobs",
)
DEPLOY_LABEL = GitHubLabel("deploy", "0e8a16", "Run the deploy jobs gated on this label")
RELEASED_LABEL = GitHubLabel(
    "released",
    "ededed",
    "Added by semantic-release to each issue and pull request in a release",
)
SEMANTIC_RELEASE_LABEL = GitHubLabel(
    "semantic-release", "ededed", "Added by semantic-release to its failed release issue"
)
# not in a jobs file, since oxfmt reads those and editable blocks are no YAML
_CHECK_TRUST = ZervFlowJob(
    CHECK_TRUST_JOB,
    """\
name: check-trust
runs-on: {% editable check_trust_runs_on %}ubuntu-26.04{% endeditable %}
timeout-minutes: {% editable check_trust_timeout %}5{% endeditable %}
permissions: {} # it reads only the event
outputs:
    trusted: ${{ steps.check-trust.outputs.trusted }}
steps:
    - name: check-trust
      id: check-trust
      env:
          TRUSTED: ${{ {{ bakefile.own_repo }} }}
      shell: bash
      run: echo "trusted=$TRUSTED" >> "$GITHUB_OUTPUT"
""",
)
ZERV_CI_VERSIONING = _with_labels(
    read_zerv_flow_jobs(JOBS_DIR / "ci-versioning.yml"), "check-pre-release", PRE_RELEASE_LABEL
)
ZERV_CI_VERSIONING_MINIMAL = read_zerv_flow_jobs(JOBS_DIR / "ci-versioning-minimal.yml")
ZERV_CD_VERSIONING = _with_labels(
    read_zerv_flow_jobs(JOBS_DIR / "cd-versioning.yml"),
    "semantic-release",
    RELEASED_LABEL,
    SEMANTIC_RELEASE_LABEL,
)
_GATES = {job.name: job for job in read_zerv_flow_jobs(JOBS_DIR / "ci-gates.yml")}
ZERV_CHECK_DEPLOY_ENV_LABELS = _GATES["check-deploy-env-labels"]
ZERV_CHECK_DEPLOY_LABEL = replace(_GATES["check-deploy-label"], labels=(DEPLOY_LABEL,))
ZERV_FLOW_BASE = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING),
    cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
)
_CHECKS = {job.name: job for job in read_zerv_flow_jobs(JOBS_DIR / "checks.yml")}
ZERV_TEST = _CHECKS["test"]
ZERV_LINT = _CHECKS["lint"]
PLAIN_TEST_CALL = re.compile(rf"uses: [.$]/{re.escape(TEST.path)}\n")
PASSED_REPORT = f"with:\n    report: ${{{{ {TRUSTED} }}}}\n"
_CHECK_JOBS = (ZERV_TEST, ZERV_LINT)
SHARED_CI_CALLERS: dict[CiWorkflow, ZervFlowJob] = {
    "test": ZERV_TEST,
    "lint": ZERV_LINT,
}
ZERV_WORKFLOWS = {shared.path: shared.template for shared in SHARED_WORKFLOWS.values()}
ZERV_PYTHON_LIB_WORKFLOWS = {
    **ZERV_WORKFLOWS,
    BUILD.path: BUILD.template,
}
ZERV_FLOW = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING, checks=_CHECK_JOBS),
    cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING, checks=_CHECK_JOBS),
    workflows=ZERV_WORKFLOWS,
)
ZERV_FLOW_PYTHON_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING, checks=_CHECK_JOBS),
    cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING, checks=_CHECK_JOBS),
    workflows=ZERV_PYTHON_LIB_WORKFLOWS,
)


def build_targets_json(targets: list[BuildTarget]) -> str:
    if not targets:
        raise ManagedContentError("_get_build_targets() returns no build leg; give at least one")
    artifacts: set[str | None] = set()
    for leg in targets:
        if leg.target in artifacts:
            raise ManagedContentError(
                f"_get_build_targets() lists target {leg.target or 'none'!r} twice; each leg "
                f"uploads dist-<target> (dist-default with no target), so give each a target"
            )
        artifacts.add(leg.target)
    if None in artifacts and len(artifacts) > 1:
        raise ManagedContentError(
            "_get_build_targets() mixes legs with and without a target; build.yml passes "
            "--target on every leg once one has a target, so give each leg a target"
        )
    legs = [
        json.dumps({"os": leg.os} | ({"target": leg.target} if leg.target else {}))
        for leg in targets
    ]
    return "[\n" + ",\n".join(f"    {leg}" for leg in legs) + "\n]"


def _with_pin_blocks(workflow_name: str, job: ZervFlowJob, block_jobs: dict[str, str]) -> str:
    out: list[str] = []
    for line, block in pin_blocks(job.name, job.text, set()):
        if block in block_jobs:
            raise ManagedContentError(
                f"zerv flow {workflow_name}: jobs {block_jobs[block]!r} and {job.name!r} both "
                f"give the pin block {block!r}; rename one of the two jobs"
            )
        if block:
            block_jobs[block] = job.name
        out.append(line)
    return "".join(out)


def _caller_job(job: ZervFlowJob, needs: CallerNeeds) -> ZervFlowJob:
    text = job.text
    if needs.reports:
        text = f"needs: {CHECK_TRUST_JOB}\n{text}{PASSED_REPORT}"
    text = permissions_key(needs.permissions) + text + passed_secrets(needs.secrets)
    return ZervFlowJob(job.name, text, job.labels)


def _check_own_test_caller(workflow_name: str, job: ZervFlowJob, needs: CallerNeeds) -> None:
    grants = {"contents": "read"} | {
        scope: grant.access for scope, grant in needs.permissions.items()
    }
    held = all(
        re.search(rf"\b{scope}: *(?:{access}|write)\b", job.text)
        for scope, access in grants.items()
    )
    if held and re.search(r"\breport: ", job.text):
        return
    permissions = "permissions:\n" + as_lines(f"    {name}: {grants[name]}" for name in grants)
    raise ManagedContentError(
        f"zerv flow {workflow_name}: job {job.name!r} calls {TEST.path} with its own text, and "
        f"that workflow also publishes the results; give the job these lines:\n"
        f"{permissions}needs: {CHECK_TRUST_JOB}\n{PASSED_REPORT.rstrip()}"
    )


def _package(declared: object) -> str:
    return declared.__module__.partition(".")[0]


def _skipped_override(
    registry_job: RegistryJob, publisher: "Publisher", steps: Steps[Step]
) -> str | None:
    if publisher._upload_command(check=False) != publisher.publish_command:
        return "own _upload_command"
    for method in ("publish_phases", "wait_until_served"):
        declared = getattr(registry_job.publisher, method, None)
        if getattr(type(publisher), method, None) is not declared:
            return f"own {method}"
    step = steps.get(registry_job.publish_step or "")
    # the RegistryJob's publisher and publish step ship together, so another package's replaced it
    if step is None or _package(step.run) != _package(registry_job.publisher):
        return f"own step {registry_job.publish_step!r}"
    for span in steps.context_spans():
        if step.at in span.phases:
            return f"context {span.name!r}"
    return None


def _is_caller(job: ZervFlowJob, caller: ZervFlowJob) -> bool:
    return (job.name, job.text) == (caller.name, caller.text)


def _filled_caller(
    workflow_name: str, job: ZervFlowJob, needs_of: Mapping[CiWorkflow, CallerNeeds]
) -> ZervFlowJob:
    test = needs_of.get("test")
    if test is not None and test.reports and TEST.path in job.text:
        # whatever its job name, as GitHub refuses a run whose caller grants less than it needs
        if PLAIN_TEST_CALL.fullmatch(job.text):
            return _caller_job(job, test)
        _check_own_test_caller(workflow_name, job, test)
        return job
    for workflow, needs in needs_of.items():
        if _is_caller(job, SHARED_CI_CALLERS[workflow]):
            return _caller_job(job, needs)
    return job


def _with_check_trust(jobs: ZervFlowJobs) -> ZervFlowJobs:
    # a copy, since a repo's hook may return a value it shares
    jobs = copy.deepcopy(jobs)
    for workflow in (jobs.ci, jobs.cd):
        if any(
            f"needs.{CHECK_TRUST_JOB}." in job.text
            for section in _sections_of(workflow)
            for job in section.jobs
        ):
            workflow.versioning.jobs.insert(0, _CHECK_TRUST)
    return jobs


def _check_keys_once(workflow_name: str, job: ZervFlowJob) -> None:
    keys = [found["name"] for found in JOB_KEY.finditer(job.text)]
    if twice := [key for key in dict.fromkeys(keys) if keys.count(key) > 1]:
        raise ManagedContentError(
            f"zerv flow {workflow_name}: job {job.name!r} has the key {twice[0]!r} more than once, "
            f"as when an override of `_get_zerv_flow_jobs()` adds one the job already has; write "
            f"it once there, with what each of them holds"
        )


def _declared_jobs(workflow_name: str, workflow: ZervFlowWorkflow) -> dict[str, str]:
    declared: dict[str, str] = {}
    for section in _sections_of(workflow):
        for job in section.jobs:
            if declared.get(job.name) == section.name:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job.name!r} is twice in section "
                    f"{section.name!r}; a job name appears once per workflow"
                )
            if job.name in declared:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job.name!r} is declared in both sections "
                    f"{declared[job.name]!r} and {section.name!r}; {ONCE_PER_WORKFLOW}"
                )
            declared[job.name] = section.name
            _check_keys_once(workflow_name, job)
    return declared


def _label_clash(
    first: tuple[tuple[str, str], GitHubLabel], second: tuple[tuple[str, str], GitHubLabel]
) -> ManagedContentError:
    (first_workflow, first_job), first_label = first
    (workflow, job), label = second
    where = (
        f"zerv flow {workflow}: jobs {first_job!r} and {job!r}"
        if first_workflow == workflow
        else f"zerv flow: {first_workflow} job {first_job!r} and {workflow} job {job!r}"
    )
    return ManagedContentError(
        f"{where} declare one label differently, as {describe_entry(first_label)} and as "
        f"{describe_entry(label)}; give both jobs one value, or drop the label from one in "
        f"`_get_zerv_flow_jobs()`"
    )


def _job_labels(jobs: ZervFlowJobs) -> list[tuple[tuple[str, str], GitHubLabel]]:
    return [
        ((workflow_name, job.name), label)
        for workflow_name in WORKFLOW_PATHS
        for section in _sections_of(getattr(jobs, workflow_name))
        for job in section.jobs
        for label in job.labels
    ]


def _render_sections(workflow_name: str, workflow: ZervFlowWorkflow) -> str:
    out: list[str] = []
    block_jobs: dict[str, str] = {}
    for section in _sections_of(workflow):
        if not (section.jobs or section.shown):
            continue
        jobs = "".join(
            f"{job.name}:\n{indent(_with_pin_blocks(workflow_name, job, block_jobs)).rstrip()}\n\n"
            for job in section.jobs
        )
        out.append(
            f"{RULE}\n# {SECTION_TITLES[section.name]}\n{RULE}\n{jobs}{ADDITIONAL_JOBS}\n"
            f"{{% editable {section.name} %}}\n{{% endeditable %}}\n"
        )
    return "\n".join(out)


def _show(block: str, dropped: str, declared: Mapping[str, str]) -> str:
    if any(section == block for job, section in declared.items() if job != dropped):
        return ""
    return f" and set `shown = True` on section {block!r}, which has no other job,"


def _written_twice(workflow_name: str, job: str, first: str, second: str) -> ManagedContentError:
    if first in SECTION_TITLES:
        return ManagedContentError(
            f"zerv flow {workflow_name}: job {job!r} is written in the editable blocks "
            f"{first!r} and {second!r}; {ONCE_PER_WORKFLOW}"
        )
    return ManagedContentError(
        f"zerv flow {workflow_name}: job {job!r} is written under the steps of two deploy jobs, "
        f"in {first!r} and {second!r}; move it to a section's block, such as "
        f"'deploy_without_env'. If {workflow_name}.yml still has `&deploy-steps`, do that with "
        f"the previous bakefile and run `bake mc lock`, then sync with this one"
    )


def _check_block_jobs(
    workflow_name: str,
    declared: Mapping[str, str],
    generated_way_out: Mapping[str, str],
    blocks: Mapping[str, str],
    text: str,
) -> None:
    check_shared_alias(workflow_name, text)
    seen: dict[str, str] = {}
    # a job may also be pasted under the last step of a deploy job
    for block in (*SECTION_TITLES, *(name for name in blocks if name.endswith("_steps"))):
        for match in BLOCK_JOB_KEY.finditer(blocks.get(block, "")):
            job = match["name"]
            if job in generated_way_out:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job!r} is written in the editable block "
                    f"{block!r} and also generated; {ONCE_PER_WORKFLOW} "
                    f"({generated_way_out[job]})"
                )
            if job in declared:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job!r} is written in the editable block "
                    f"{block!r} and declared in section {declared[job]!r}; {ONCE_PER_WORKFLOW} "
                    f"(drop the declared job in `_get_zerv_flow_jobs()`"
                    f"{_show(block, job, declared)} to keep the written one)"
                )
            if job in seen:
                raise _written_twice(workflow_name, job, seen[job], block)
            seen[job] = block


def _already_managed(path: str) -> ManagedContentError:
    return ManagedContentError(
        f"zerv flow: ZervFlowJobs.workflows declares {path!r}, which a Space already manages; "
        f"to replace a shared workflow's template, replace its entry in "
        f"ZervFlowJobs.workflows (in `zerv_flow` or `_get_zerv_flow_jobs()`), not in "
        f"`_get_managed_files()`; otherwise give the reusable workflow another path"
    )


def _template_source(managed_file: ManagedFile) -> tuple[str | None, str, str | None]:
    return managed_file.package, managed_file.name, managed_file.text


@dataclass(frozen=True)
class _Flow:
    jobs: ZervFlowJobs
    # per workflow, the section of each declared job
    declared: Mapping[str, Mapping[str, str]]


# the Space whose sync is running and its flow, so the render and the block check read one value
_FLOW_OF_SYNC: ContextVar[tuple[object, _Flow] | None] = ContextVar(
    "zerv_flow_of_sync", default=None
)


def _check_not_replaced(flow: _Flow, content: ManagedContent) -> None:
    for path, declared_file in flow.jobs.workflows.items():
        written = content.managed_files.get(path)
        # another template means a Space ahead of the flow in the bases replaced the file
        if written and _template_source(written) != _template_source(declared_file):
            raise _already_managed(path)


def _check_report_steps_run(workflows: Mapping[str, ManagedFile], steps: dict[str, CiStep]) -> None:
    step = next((name for name, step in steps.items() if "report" in step.workflows), None)
    test = workflows.get(TEST.path)
    # a detached file is the repo's own, which calls what it likes
    if step is None or (test and test.detached):
        return
    for path, generated in ((TEST.path, TEST_LEGS), (TEST_LEG.path, TEST_LEG.template)):
        written = workflows.get(path)
        if written and (
            written.detached or _template_source(written) == _template_source(generated)
        ):
            continue
        raise ManagedContentError(
            f"zerv flow: CI step {step!r} publishes the test results, and {path} is not the one "
            f"bake generates, so the step would never run; keep that entry of "
            f"ZervFlowJobs.workflows in `_get_zerv_flow_jobs()`, call `.detach()` on it to write "
            f"the file yourself, or remove the step or the Space that adds it"
        )


CiBuild = Literal["with-cd", "with-deploys", "always"]


class ZervFlowGitHubActionsSpace(GitHubActionsSpace, _GitHubDeclarationsSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True
    zerv_flow: ClassVar[ZervFlowJobs] = ZERV_FLOW_BASE
    release_branch: ClassVar[str] = "main"
    ci_build: ClassVar[CiBuild] = "with-cd"

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        # a copy, so no Space or bakebook changes the value another one picked
        jobs = copy.deepcopy(self.zerv_flow)
        deploys = self._rendered_deploy_jobs()
        if any(registry_job.built_by_pre_deploy for registry_job in self._downloaded(deploys)):
            jobs.workflows.setdefault(BUILD.path, BUILD.template)
        self._fill_shared_workflows(jobs)
        self._add_deploy_jobs(jobs, deploys)
        return jobs

    def _add_deploy_jobs(self, jobs: ZervFlowJobs, deploys: list[DeployJob]) -> None:
        install_commands = self._get_ci_install_commands()
        registry_jobs = self._get_registry_jobs()
        if self.ci_build not in get_args(CiBuild):
            raise ManagedContentError(
                f"ci_build is {self.ci_build!r}; give one of {list(get_args(CiBuild))}"
            )
        if self.ci_build == "always" and BUILD.path not in jobs.workflows:
            raise ManagedContentError(
                f"ci_build: 'always' renders the build job, which calls {BUILD.path}, and the "
                f"picked zerv_flow has no {BUILD.path}; pick a kind with it, such as "
                f"ZERV_FLOW_PYTHON_LIB, or drop ci_build"
            )
        event_unit = self._deploy_job_unit()
        deploys_of = by_workflow(deploys)
        cd_builds = bool(downloading_dist(deploys_of["cd"], registry_jobs))
        # an unknown Registry is left for deploy_jobs to reject
        publishers = {
            deploy.registry: self._split_publisher(deploy.registry, registry_jobs[deploy.registry])
            for deploy in deploys
            if deploy.registry in registry_jobs and is_split(deploy, registry_jobs[deploy.registry])
        }
        for registry in publishers:
            jobs.workflows[BUILD.path] = jobs.workflows[BUILD.path].insert(
                "pre_deploy", pre_deploy_step(registry, registry_jobs[registry])
            )
        for name, workflow_deploys in deploys_of.items():
            workflow: ZervFlowWorkflow = getattr(jobs, name)
            declared = {job.name for section in _sections_of(workflow) for job in section.jobs}
            # with-cd skips a ci that computes no version, where always fails sync
            build_always = self.ci_build == "always" or (
                self.ci_build == "with-cd" and cd_builds and VERSIONING_JOB in declared
            )
            workflow.deploy_without_env.jobs += [
                ZervFlowJob(job_name, text)
                for job_name, text in deploy_jobs(
                    name,
                    workflow_deploys,
                    declared,
                    install_commands,
                    registry_jobs,
                    publishers,
                    build_always=name == "ci" and build_always,
                    event_unit=event_unit,
                )
            ]

    def _split_publisher(self, registry: str, registry_job: RegistryJob) -> "Publisher":
        from bakelib.spaces.lib import BaseLibSpace

        publish_step = registry_job.publish_step
        if (
            not isinstance(self, BaseLibSpace)
            or (publisher := self.get_publisher(registry)).publish_command is None
        ):
            raise ManagedContentError(
                f"registry {registry!r}: its RegistryJob has publish_step={publish_step!r}, so "
                f"get_publisher({registry!r}) must return a Publisher with a publish_command"
            )
        # any version: it only shows the steps that bake deploy --version adds
        steps = self._get_deploy_steps(version="0.0.0", registry=registry)
        if others := [
            name
            for name, step in steps.items()
            if step.tiers == (DEPLOY_PHASE,) and name != publish_step
        ]:
            raise ManagedContentError(
                f"registry {registry!r}: no job would run deploy step {', '.join(others)}, since "
                f"deploy-{registry} runs only the publish command of {publish_step!r}; give it "
                f'at="{PRE_DEPLOY_PHASE}" or at="{POST_DEPLOY_PHASE}", or set publish_step=None '
                f"on the RegistryJob to deploy from one job"
            )
        if registry_job.publisher and (
            override := _skipped_override(registry_job, publisher, steps)
        ):
            raise ManagedContentError(
                f"registry {registry!r}: deploy-{registry} would skip this repo's {override}, "
                f"since it runs only publish_command; override publish_command on its Publisher "
                f"instead, or set publish_step=None on the RegistryJob to deploy from one job"
            )
        return publisher

    def _deploy_job_unit(self) -> str | None:
        if not self._records_deploy_events():
            return None
        # a Registry job deploys with no Env, under the Root bakebook's own unit
        unit = self._get_deploy_unit() if isinstance(self, _DeployableSpace) else DEFAULT_UNIT
        if (problem := deploy_unit_problem(unit)) is not None:
            raise ManagedContentError(problem)
        return unit

    def _get_flow_deploy_units(self) -> set[str]:
        jobs = self._flow().jobs
        service_name = getattr(self, "service_name", None)
        return {
            deploy_unit(service_name, has_env=has_env)
            for workflow in (jobs.ci, jobs.cd)
            for name, has_env in DEPLOY_SECTIONS.items()
            if (section := getattr(workflow, name)).jobs or section.shown
        }

    def _rendered_deploy_jobs(self) -> list[DeployJob]:
        deploys = self._get_deploy_jobs()
        if BUILD.path in self.zerv_flow.workflows:
            return deploys
        registry_jobs = self._get_registry_jobs()
        # a kind without build.yml skips the deploys that download what bake build makes
        return [
            deploy
            for deploy in deploys
            if (registry_job := registry_jobs.get(deploy.registry)) is None
            or not registry_job.dist
            or registry_job.built_by_pre_deploy
        ]

    def _downloaded(self, deploys: list[DeployJob]) -> list[RegistryJob]:
        registry_jobs = self._get_registry_jobs()
        # per workflow, since a dry run in one needs no build where the other uploads
        return [
            registry_jobs[deploy.registry]
            for workflow_deploys in by_workflow(deploys).values()
            for deploy in downloading_dist(workflow_deploys, registry_jobs)
        ]

    def _fill_shared_workflows(self, jobs: ZervFlowJobs) -> None:
        stack = StackCi(
            install_commands=self._get_ci_install_commands(),
            cache_paths=self._get_ci_cache_paths(),
            steps=self._get_ci_steps(),
            test_matrix=self._get_ci_test_matrix(),
            test_inputs=self._get_ci_test_inputs(),
            report_files=self._get_ci_report_files(),
        )
        needs_of = fill_shared_workflows(jobs.workflows, stack)
        for name in WORKFLOW_PATHS:
            for section in _sections_of(getattr(jobs, name)):
                section.jobs = [_filled_caller(name, job, needs_of) for job in section.jobs]

    def _get_github_labels(self) -> list[GitHubLabel]:
        declared = _job_labels(self._flow().jobs)
        return [*super()._get_github_labels(), *(label for _, label in declared)]

    def _check_github_declarations(self) -> None:
        if clash := find_clash(_job_labels(self._flow().jobs)):
            raise _label_clash(*clash)
        super()._check_github_declarations()

    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        key_files = sorted(self._get_ci_cache_key_files())
        targets = self._get_build_targets()
        has_target = any(leg.target for leg in targets)
        downloaded = self._downloaded(self._rendered_deploy_jobs())
        # the other legs leave dist/ empty, which would fail their upload
        one_leg_fills_dist = bool(downloaded) and all(job.built_by_pre_deploy for job in downloaded)
        dist_targets = targets[:1] if one_leg_fills_dist else targets
        legs = range(len(dist_targets))
        return {
            **super()._get_managed_values(fetch),
            "release_branch": self.release_branch,
            "own_repo": OWN_REPO,
            # an empty pattern keeps hashFiles() well formed for a project with no lockfile
            "ci_cache_key_files": ", ".join(f"'{name}'" for name in key_files) or "''",
            # one part per axis: an expression cannot join the matrix
            "ci_test_matrix_key": "".join(
                f"-${{{{ matrix.{axis} }}}}" for axis in self._get_ci_test_matrix()
            ),
            "build_targets": build_targets_json(targets),
            "build_target_env": "TARGET: ${{ matrix.target }}" if has_target else "",
            "build_target_option": ' --target "$TARGET"' if has_target else "",
            "build_upload_if": f"if: {FIRST_LEG}" if len(dist_targets) < len(targets) else "",
            "build_leg_count": str(len(dist_targets)),
            "build_leg_outputs": "\n".join(
                f"dist_{leg}: ${{{{ strategy.job-index == {leg} "
                f"&& steps.upload-dist.outputs.artifact-id || '' }}}}"
                for leg in legs
            ),
            "build_artifact_ids": ",".join(
                f"${{{{ jobs.build.outputs.dist_{leg} }}}}" for leg in legs
            ),
            # download-artifact makes no folder for an artifact it downloads alone
            "dist_leg_folder": (
                f"dist-{dist_targets[0].target or 'default'}/" if len(dist_targets) == 1 else ""
            ),
        }

    def _flow(self) -> _Flow:
        running = _FLOW_OF_SYNC.get()
        if running is not None and running[0] is self:
            return running[1]
        # after the hook, so a repo that replaces jobs there cannot drop it
        jobs = _with_check_trust(self._get_zerv_flow_jobs())
        declared = {name: _declared_jobs(name, getattr(jobs, name)) for name in WORKFLOW_PATHS}
        return _Flow(jobs, declared)

    def _generated_way_out(self, workflow: str, jobs: ZervFlowJobs) -> dict[str, str]:
        declared = [
            job for section in _sections_of(getattr(jobs, workflow)) for job in section.jobs
        ]
        way_out = "delete the written job"
        ways_out = {CHECK_TRUST_JOB: way_out} if _CHECK_TRUST in declared else {}
        if any(job.name == BUILD_JOB and f"uses: $/{BUILD.path}\n" in job.text for job in declared):
            deploys = [deploy for deploy in self._get_deploy_jobs() if deploy.workflow == workflow]
            # with-deploys still renders build for a ci deploy that downloads dist
            if workflow == "ci" and not downloading_dist(deploys, self._get_registry_jobs()):
                way_out += ', or set `ci_build = "with-deploys"`'
            ways_out[BUILD_JOB] = way_out
        return ways_out

    def _declared_zerv_flow_jobs(self, workflow: str) -> Mapping[str, str]:
        return self._flow().declared[workflow]

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        flow_jobs = self._flow().jobs
        files = {
            **super()._get_managed_files(),
            ".releaserc.mjs": ManagedFile(__package__, "releaserc.mjs"),
            SEMANTIC_PULL_REQUEST: ManagedFile(__package__, "semantic-pull-request.yml"),
        }
        if self._records_deploy_events():
            files[REGRESSED_IN] = self._bake_only_workflow("regressed-in.yml")
        for path, managed_file in flow_jobs.workflows.items():
            if path in files or path in WORKFLOW_PATHS.values():
                raise _already_managed(path)
            files[path] = managed_file
        for name, path in WORKFLOW_PATHS.items():
            files[path] = ManagedFile(__package__, f"{name}.yml")
        if self._records_deploy_events():
            files[DEPLOY_REPORT] = self._bake_only_workflow("deploy-report.yml")
        return files

    def _bake_only_workflow(self, template: str) -> ManagedFile:
        managed_file = ManagedFile(__package__, template)
        # a PEP 723 bakebook syncs its own environment from bakefile.py.lock when bake starts
        if self._is_standalone_bakefile():
            return managed_file
        if install := install_step(self._get_ci_install_commands()):
            managed_file = managed_file.insert("install", install)
        return managed_file

    def _is_standalone_bakefile(self) -> bool:
        try:
            return self.ctx.obj.is_standalone_bakefile
        except ContextNotAvailableError:
            # the managed-content TemplateSuite renders a Space outside any bake command
            return False

    def _assembled_managed_files(self) -> dict[str, ManagedFile]:
        # after the hook, so a template a bakebook replaced there still gets the sections
        files = super()._assembled_managed_files()
        flow_jobs = self._flow().jobs
        for name, path in WORKFLOW_PATHS.items():
            managed_file = files.get(path)
            if managed_file is None or managed_file.detached:
                continue
            if sections := _render_sections(name, getattr(flow_jobs, name)):
                if f"{{% hook {SECTIONS_HOOK} %}}" not in managed_file.read_template():
                    raise ManagedContentError(
                        f"zerv flow: {path} has no template hook {SECTIONS_HOOK!r}, where the "
                        f"flow's sections go; keep `{{% hook {SECTIONS_HOOK} %}}` under `jobs:` "
                        f"in a replaced template"
                    )
                files[path] = managed_file.insert(SECTIONS_HOOK, sections)
        return files

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        with exit_on_error():
            flow = self._flow()
            _check_report_steps_run(flow.jobs.workflows, self._get_ci_steps())
        token = _FLOW_OF_SYNC.set((self, flow))
        try:
            content = super()._managed_content(fetch)
        finally:
            _FLOW_OF_SYNC.reset(token)
        with exit_on_error():
            _check_not_replaced(flow, content)
        # two declared jobs of one name raised above; one written in a block shows in the plan
        with exit_on_error():
            checks: dict[str, BlockCheck] = {
                path: partial(
                    _check_block_jobs,
                    name,
                    flow.declared[name],
                    self._generated_way_out(name, flow.jobs),
                )
                for name, path in WORKFLOW_PATHS.items()
            }
            if TEST_LEG.path in flow.jobs.workflows:
                checks[TEST.path] = partial(check_read_only_jobs, TEST.path, "test")
                checks[TEST_LEG.path] = partial(check_read_only_jobs, TEST_LEG.path, "report")
            managed_files = dict(content.managed_files)
            for name, path in WORKFLOW_PATHS.items():
                managed_file = managed_files.get(path)
                if managed_file is None or managed_file.detached:
                    continue
                if text := read_file(content.root, path):
                    own_jobs = self._own_jobs(name, flow, content.locked_blocks(path))
                    jobs = {job["name"] for job in BLOCK_JOB_KEY.finditer(text)}
                    unknown = jobs - own_jobs - {*flow.declared[name]}
                    if content.changed_since_lock(path, text) and any(
                        job.startswith(("deploy-", "check-deploy-")) for job in unknown
                    ):
                        continue
                    managed_files[path] = move_shared_steps(managed_file, text, own_jobs)
        return replace(content, managed_files=managed_files, checks={**content.checks, **checks})

    def _own_jobs(self, workflow: str, flow: _Flow, blocks: Mapping[str, str]) -> set[str]:
        generated = {
            name
            for deploy in self._rendered_deploy_jobs()
            if deploy.workflow == workflow
            for name in (f"deploy-{deploy.registry}", f"check-deploy-{deploy.registry}")
        }
        written = {
            job["name"] for block in blocks.values() for job in BLOCK_JOB_KEY.finditer(block)
        }
        return {*flow.declared[workflow]} - generated | written

    def _writes_ci_tests(self) -> bool:
        return self.zerv_flow.workflows.get(TEST.path) == TEST.template

    def _get_ci_uploads_waited(self, content: ManagedContent) -> int | None:
        test = content.managed_files.get(TEST.path)
        if test is None or test.detached:
            return None
        _check_not_replaced(self._flow(), content)
        # the repo edits the matrix in blocks of test.yml, so the count is read from its text
        return count_uploads(content.text_of(TEST.path))
