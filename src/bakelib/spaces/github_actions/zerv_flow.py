import copy
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from functools import partial
from pathlib import Path
from typing import ClassVar

from bakelib.managed_content import ManagedContent, ManagedContentError, ManagedFile
from bakelib.utils import Fetch

from .space import GitHubActionsSpace

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
WORKFLOW_PATHS = {"ci": CI, "cd": CD}
SECTIONS_HOOK = "zerv_flow_sections"
RULE = "# ===================================================="
JOB_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
JOB_KEY = re.compile(rf"^ {{4}}(?P<name>{JOB_NAME}):", re.M)
JOB_FILE_KEY = re.compile(rf"(?P<name>{JOB_NAME}):")
JOB_FILE_INDENT = "    "
JOBS_DIR = Path(__file__).parent / "zerv_flow_jobs"
SECTION_TITLES = {
    "versioning": "Versioning and Release",
    "test_and_lint": "Test and Lint",
    "deploy_env": "Deployment with environment",
    "deploy": "Deployment without environment",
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


def _section(content: ZervFlowSectionContent | None, *, shown: bool = False) -> ZervFlowSection:
    if isinstance(content, ZervFlowSection):
        return ZervFlowSection(content.jobs, content.shown)
    return ZervFlowSection(list(content or ()), shown)


@dataclass(init=False)
class ZervFlowWorkflow:
    versioning: ZervFlowSection
    test_and_lint: ZervFlowSection
    deploy_env: ZervFlowSection
    deploy: ZervFlowSection
    extra: ZervFlowSection

    def __init__(
        self,
        versioning: ZervFlowSectionContent | None = None,
        test_and_lint: ZervFlowSectionContent | None = None,
        deploy_env: ZervFlowSectionContent | None = None,
        deploy: ZervFlowSectionContent | None = None,
        extra: ZervFlowSectionContent | None = None,
    ) -> None:
        self.versioning = _section(versioning, shown=True)
        self.test_and_lint = _section(test_and_lint)
        self.deploy_env = _section(deploy_env)
        self.deploy = _section(deploy)
        self.extra = _section(extra)

    def __setattr__(self, name: str, value: object) -> None:
        if isinstance(value, ZervFlowSection):
            value.name = name
        super().__setattr__(name, value)


@dataclass
class ZervFlowJobs:
    ci: ZervFlowWorkflow = field(default_factory=ZervFlowWorkflow)
    cd: ZervFlowWorkflow = field(default_factory=ZervFlowWorkflow)
    workflows: dict[str, ManagedFile] = field(default_factory=dict)


def read_zerv_flow_jobs(path: Path) -> tuple[ZervFlowJob, ...]:
    bodies: dict[str, list[str]] = {}
    for number, line in enumerate(path.read_text().splitlines(keepends=True), 1):
        if not line.strip():
            if bodies:
                bodies[next(reversed(bodies))].append("\n")
        elif key := JOB_FILE_KEY.fullmatch(line.rstrip()):
            if key["name"] in bodies:
                raise ManagedContentError(
                    f"zerv flow jobs file {path}: line {number} is job {key['name']!r} a "
                    f"second time; a job name appears once per file"
                )
            bodies[key["name"]] = []
        elif bodies and line.startswith(JOB_FILE_INDENT):
            bodies[next(reversed(bodies))].append(line.removeprefix(JOB_FILE_INDENT))
        else:
            raise ManagedContentError(
                f"zerv flow jobs file {path}: line {number} is neither a job key at column 0 "
                f"(`name:` alone on its line) nor a line of a job's body, indented four spaces "
                f"or more under its key"
            )
    if not bodies:
        raise ManagedContentError(
            f"zerv flow jobs file {path}: no job found; write each job's key at column 0 with "
            f"its body indented four spaces below it"
        )
    jobs = [ZervFlowJob(name, "".join(body).rstrip() + "\n") for name, body in bodies.items()]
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
ZERV_CHECK_DEPLOY_ENV_LABELS, ZERV_CHECK_DEPLOY_LABEL = read_zerv_flow_jobs(
    JOBS_DIR / "ci-gates.yml"
)
ZERV_FLOW_BASE = ZervFlowJobs(
    ci=ZervFlowWorkflow(versioning=ZERV_CI_VERSIONING),
    cd=ZervFlowWorkflow(versioning=ZERV_CD_VERSIONING),
)


def _indent(text: str) -> str:
    return "".join(f"    {line}" if line.strip() else line for line in text.splitlines(True))


def _job(job: ZervFlowJob) -> str:
    return f"{job.name}:\n{_indent(job.text).rstrip()}\n"


def _sections(workflow_name: str, workflow: ZervFlowWorkflow) -> str:
    out: list[str] = []
    for section_field in fields(workflow):
        name = section_field.name
        section: ZervFlowSection = getattr(workflow, name)
        names = [job.name for job in section.jobs]
        if twice := sorted({job for job in names if names.count(job) > 1}):
            raise ManagedContentError(
                f"zerv flow {workflow_name}: job {twice[0]!r} is twice in section {name!r}; "
                f"a job name appears once per workflow"
            )
        if not (section.jobs or section.shown):
            continue
        title = SECTION_TITLES[name]
        body = "\n".join(_job(job) for job in section.jobs)
        out.append(
            f"{RULE}\n# {title}\n{RULE}\n# (editable) {title.lower()}\n"
            f"{{% editable {name} %}}\n{body}{{% endeditable %}}\n"
        )
    return "\n".join(out)


def _check_job_names(workflow_name: str, blocks: Mapping[str, str]) -> None:
    seen: dict[str, str] = {}
    for block, text in blocks.items():
        for match in JOB_KEY.finditer(text):
            job = match["name"]
            if job in seen:
                raise ManagedContentError(
                    f"zerv flow {workflow_name}: job {job!r} is in both sections {seen[job]!r} "
                    f"and {block!r}; a job name appears once per workflow"
                )
            seen[job] = block


class ZervFlowGitHubActionsSpace(GitHubActionsSpace):
    zerv_flow: ClassVar[ZervFlowJobs] = ZERV_FLOW_BASE

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        # a copy, so no Space or bakebook changes the value another one picked
        return copy.deepcopy(self.zerv_flow)

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        flow_jobs = self._get_zerv_flow_jobs()
        files = {
            **super()._get_managed_files(),
            ".releaserc.mjs": ManagedFile(__package__, "releaserc.mjs"),
            ".github/workflows/semantic-pull-request.yml": ManagedFile(
                __package__, "semantic-pull-request.yml"
            ),
        }
        for path, managed_file in flow_jobs.workflows.items():
            if path in files or path in WORKFLOW_PATHS.values():
                raise ManagedContentError(
                    f"zerv flow: ZervFlowJobs.workflows declares {path!r}, which a Space "
                    f"already manages; give the reusable workflow another path"
                )
            files[path] = managed_file
        for name, path in WORKFLOW_PATHS.items():
            managed_file = ManagedFile(__package__, f"{name}.yml")
            if sections := _sections(name, getattr(flow_jobs, name)):
                managed_file = managed_file.insert(SECTIONS_HOOK, sections)
            files[path] = managed_file
        return files

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        content = super()._managed_content(fetch)
        # on the blocks as sync writes them, so a job the repo added to a block by hand counts
        checks = {path: partial(_check_job_names, name) for name, path in WORKFLOW_PATHS.items()}
        return replace(content, checks={**content.checks, **checks})
