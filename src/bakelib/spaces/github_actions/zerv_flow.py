import copy
import re
from collections.abc import Iterable, Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, replace
from functools import partial
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import ClassVar

from bakelib.managed_content import (
    ManagedContent,
    ManagedContentError,
    ManagedFile,
    exit_on_error,
)
from bakelib.utils import Fetch

from .action_pins import ACTION
from .space import GitHubActionsSpace

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
WORKFLOW_PATHS = {"ci": CI, "cd": CD}
SECTIONS_HOOK = "zerv_flow_sections"
RULE = "# ===================================================="
JOB_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
# a job key as a repo may write it in a section's block: bare or quoted, a space before the colon
BLOCK_JOB_KEY = re.compile(
    rf"""^ {{4}}(?P<quote>["']?)(?P<name>{JOB_NAME})(?P=quote)[ \t]*:""", re.MULTILINE
)
JOB_FILE_KEY = re.compile(rf"(?P<name>{JOB_NAME}):")
# a job's body sits this far under its key, in a jobs file and in the rendered workflow
JOB_BODY_INDENT = "    "
# read as a package resource, since a zipped install has no folder next to this module
JOBS_DIR = files("bakelib.spaces.github_actions") / "zerv_flow_jobs"
MORE_JOBS = "# (editable) more jobs below"
PIN_MARKER = "# (editable) pin"
# the closing quote of a quoted call is in the ref, so the block is everything after the `@`
PINNED_USES = re.compile(
    rf"""(?P<indent> *)(?P<call>(?:- +)?uses: (?P<quote>["']?){ACTION}@)"""
    r"""(?P<ref>[^\s"']+(?P=quote)(?:\s+#.*)?)"""
)
KEY_LINE = re.compile(r"(?P<indent> *)(?P<dash>- +)?(?=[^\s#-])")
STEPS_KEY = re.compile(r"steps:\s*(?:#.*)?")
TEMPLATE_TAG = re.compile(r"\{%|\{\{-?\s*bakefile\b")
ONCE_PER_WORKFLOW = "a job name appears once per workflow, remove one of the two"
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
    for number, line in enumerate(path.read_text().splitlines(keepends=True), 1):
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


ZERV_CI_VERSIONING = read_zerv_flow_jobs(JOBS_DIR / "ci-versioning.yml")
ZERV_CI_VERSIONING_MINIMAL = read_zerv_flow_jobs(JOBS_DIR / "ci-versioning-minimal.yml")
ZERV_CD_VERSIONING = read_zerv_flow_jobs(JOBS_DIR / "cd-versioning.yml")
_GATES = {job.name: job for job in read_zerv_flow_jobs(JOBS_DIR / "ci-gates.yml")}
ZERV_CHECK_DEPLOY_ENV_LABELS = _GATES["check-deploy-env-labels"]
ZERV_CHECK_DEPLOY_LABEL = _GATES["check-deploy-label"]
ZERV_FLOW_BASE = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING),
    cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
)
_PYTHON = {job.name: job for job in read_zerv_flow_jobs(JOBS_DIR / "python.yml")}
ZERV_TEST = _PYTHON["test"]
ZERV_PRE_COMMIT = _PYTHON["pre-commit"]
ZERV_PUBLISH_PYPI = _PYTHON["publish-pypi"]
_PYTHON_CHECKS = (ZERV_TEST, ZERV_PRE_COMMIT)
ZERV_PYTHON_WORKFLOWS = {
    ".github/workflows/test.yml": ManagedFile(__package__, "test.yml"),
    ".github/workflows/pre-commit.yml": ManagedFile(__package__, "pre-commit.yml"),
}
ZERV_PYTHON_LIB_WORKFLOWS = {
    **ZERV_PYTHON_WORKFLOWS,
    ".github/workflows/publish.yml": ManagedFile(__package__, "publish.yml"),
}
ZERV_FLOW_PYTHON = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING, checks=_PYTHON_CHECKS),
    cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING, checks=_PYTHON_CHECKS),
    workflows=ZERV_PYTHON_WORKFLOWS,
)
ZERV_FLOW_PYTHON_LIB = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING, checks=_PYTHON_CHECKS),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        checks=_PYTHON_CHECKS,
        deploy_without_env=[ZERV_PUBLISH_PYPI],
    ),
    workflows=ZERV_PYTHON_LIB_WORKFLOWS,
)


def _indent(text: str) -> str:
    return "".join(
        f"{JOB_BODY_INDENT}{line}" if line.strip() else line for line in text.splitlines(True)
    )


def _lines_with_key_flag(job_text: str) -> Iterator[tuple[str, bool]]:
    # flags a key of the job or of a step: a deeper line (an input, a script) only looks like one
    in_steps = False
    dash_column: int | None = None
    step_column: int | None = None
    for line in job_text.splitlines(keepends=True):
        key = KEY_LINE.match(line)
        if key is None:
            yield line, False
            continue
        column, dash = len(key["indent"]), key["dash"]
        if column == 0 and not dash:
            in_steps = STEPS_KEY.fullmatch(line.rstrip()) is not None
            dash_column = step_column = None
            yield line, True
        elif in_steps and dash and dash_column in (None, column):
            dash_column, step_column = column, column + len(dash)
            yield line, True
        else:
            yield line, in_steps and not dash and column == step_column


def _with_pin_blocks(workflow_name: str, job: ZervFlowJob, block_jobs: dict[str, str]) -> str:
    out: list[str] = []
    own_blocks: set[str] = set()
    for line, is_key in _lines_with_key_flag(job.text):
        match = PINNED_USES.fullmatch(line.rstrip("\n")) if is_key else None
        if match is None or TEMPLATE_TAG.search(line):
            out.append(line)
            continue
        # the repository is in the name, so a job moved to another one drops the stored pin
        name = re.sub(
            r"[^a-z0-9]+", "_", f"pin_{job.name}_{match['owner']}_{match['repo']}".lower()
        )
        # a repeat takes the next free number: a repository named `<repo>-2` may hold `_2`
        block, number = name, 1
        while block in own_blocks:
            number += 1
            block = f"{name}_{number}"
        own_blocks.add(block)
        if block in block_jobs:
            raise ManagedContentError(
                f"zerv flow {workflow_name}: jobs {block_jobs[block]!r} and {job.name!r} both "
                f"give the pin block {block!r}; rename one of the two jobs"
            )
        block_jobs[block] = job.name
        out.append(
            f"{match['indent']}{PIN_MARKER}\n{match['indent']}{match['call']}"
            f"{{% editable {block} %}}{match['ref']}{{% endeditable %}}\n"
        )
    return "".join(out)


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
    return declared


def _render_sections(workflow_name: str, workflow: ZervFlowWorkflow) -> str:
    out: list[str] = []
    block_jobs: dict[str, str] = {}
    for section in _sections_of(workflow):
        if not (section.jobs or section.shown):
            continue
        jobs = "".join(
            f"{job.name}:\n{_indent(_with_pin_blocks(workflow_name, job, block_jobs)).rstrip()}\n\n"
            for job in section.jobs
        )
        out.append(
            f"{RULE}\n# {SECTION_TITLES[section.name]}\n{RULE}\n{jobs}{MORE_JOBS}\n"
            f"{{% editable {section.name} %}}\n{{% endeditable %}}\n"
        )
    return "\n".join(out)


def _check_block_jobs(
    workflow_name: str, declared: Mapping[str, str], blocks: Mapping[str, str]
) -> None:
    seen: dict[str, str] = {}
    # only the section blocks hold jobs; the others are pins
    for block in SECTION_TITLES:
        for match in BLOCK_JOB_KEY.finditer(blocks.get(block, "")):
            job = match["name"]
            if job in declared:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job!r} is written in the editable block "
                    f"{block!r} and declared in section {declared[job]!r}; {ONCE_PER_WORKFLOW} "
                    f"(drop the declared job in `_get_zerv_flow_jobs()` to keep the written one)"
                )
            if job in seen:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job!r} is written in the editable blocks "
                    f"{seen[job]!r} and {block!r}; {ONCE_PER_WORKFLOW}"
                )
            seen[job] = block


def _already_managed(path: str) -> ManagedContentError:
    return ManagedContentError(
        f"zerv flow: ZervFlowJobs.workflows declares {path!r}, which a Space already manages; "
        f"give the reusable workflow another path"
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


class ZervFlowGitHubActionsSpace(GitHubActionsSpace):
    zerv_flow: ClassVar[ZervFlowJobs] = ZERV_FLOW_BASE

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        # a copy, so no Space or bakebook changes the value another one picked
        return copy.deepcopy(self.zerv_flow)

    def _flow(self) -> _Flow:
        running = _FLOW_OF_SYNC.get()
        if running is not None and running[0] is self:
            return running[1]
        jobs = self._get_zerv_flow_jobs()
        declared = {name: _declared_jobs(name, getattr(jobs, name)) for name in WORKFLOW_PATHS}
        return _Flow(jobs, declared)

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        flow_jobs = self._flow().jobs
        files = {
            **super()._get_managed_files(),
            ".releaserc.mjs": ManagedFile(__package__, "releaserc.mjs"),
            ".github/workflows/semantic-pull-request.yml": ManagedFile(
                __package__, "semantic-pull-request.yml"
            ),
        }
        for path, managed_file in flow_jobs.workflows.items():
            if path in files or path in WORKFLOW_PATHS.values():
                raise _already_managed(path)
            files[path] = managed_file
        for name, path in WORKFLOW_PATHS.items():
            managed_file = ManagedFile(__package__, f"{name}.yml")
            if sections := _render_sections(name, getattr(flow_jobs, name)):
                managed_file = managed_file.insert(SECTIONS_HOOK, sections)
            files[path] = managed_file
        return files

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        with exit_on_error():
            flow = self._flow()
        token = _FLOW_OF_SYNC.set((self, flow))
        try:
            content = super()._managed_content(fetch)
        finally:
            _FLOW_OF_SYNC.reset(token)
        with exit_on_error():
            for path, declared_file in flow.jobs.workflows.items():
                written = content.managed_files.get(path)
                # another template means a Space ahead of the flow in the bases replaced the file
                if written and _template_source(written) != _template_source(declared_file):
                    raise _already_managed(path)
        # two declared jobs of one name raised above; one written in a block shows in the plan
        checks = {
            path: partial(_check_block_jobs, name, flow.declared[name])
            for name, path in WORKFLOW_PATHS.items()
        }
        return replace(content, checks={**content.checks, **checks})
