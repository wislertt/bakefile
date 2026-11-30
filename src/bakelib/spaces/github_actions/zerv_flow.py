import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from functools import partial

from bakelib.managed_content import ManagedContent, ManagedContentError, ManagedFile
from bakelib.utils import Fetch

from .space import GitHubActionsSpace

CI = ".github/workflows/ci.yml"
CD = ".github/workflows/cd.yml"
SECTIONS_HOOK = "zerv_flow_sections"
RULE = "# ===================================================="
VERSIONING = "versioning"
EDITABLE_TAG = re.compile(r"\{%\s*(?:end)?editable\b")
JOB_KEY = re.compile(r"^ {4}(?P<name>[A-Za-z_][A-Za-z0-9_-]*):", re.M)
ZERV_PRE_RELEASE = ManagedFile(__package__, "zerv-versioning-pre-release.yml")
ZERV_MINIMAL = ManagedFile(__package__, "zerv-versioning-minimal.yml")


@dataclass(frozen=True)
class ZervFlowGate:
    name: str
    text: str


ZERV_GATES = {
    "deploy_env": ZervFlowGate(
        "check-deploy-env-labels",
        """\
name: check-deploy-env-labels
permissions:
    pull-requests: read # read the deploy-* labels of the pull request
uses: wislertt/zerv/.github/workflows/shared-check-pr-labels-with-prefix.yml@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42
with:
    prefix: "deploy-"
""",  # noqa: E501
    ),
    "deploy": ZervFlowGate(
        "check-deploy-label",
        """\
name: check-deploy-label
permissions:
    pull-requests: read # read the deploy label of the pull request
uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@348c40b7e38f9ac640b85919de2d45c7077f6507 # v0.8.42
with:
    target_label: "deploy"
""",  # noqa: E501
    ),
}
SECTION_TITLES = {
    "test_and_lint": "Test and Lint",
    "deploy_env": "Deployment with environment",
    "deploy": "Deployment without environment",
    "extra": "Extra",
}


@dataclass
class ZervFlowSection:
    jobs: dict[str, str] = field(default_factory=dict)
    shown: bool = False


@dataclass
class ZervFlowWorkflow:
    test_and_lint: ZervFlowSection = field(default_factory=ZervFlowSection)
    deploy_env: ZervFlowSection = field(default_factory=ZervFlowSection)
    deploy: ZervFlowSection = field(default_factory=ZervFlowSection)
    extra: ZervFlowSection = field(default_factory=ZervFlowSection)


@dataclass
class ZervFlowJobs:
    ci: ZervFlowWorkflow = field(default_factory=ZervFlowWorkflow)
    cd: ZervFlowWorkflow = field(default_factory=ZervFlowWorkflow)
    workflows: dict[str, ManagedFile] = field(default_factory=dict)


@dataclass(frozen=True)
class ZervFlowWorkflowSpec:
    path: str
    name: str
    # None keeps the template's own versioning block default, as cd does
    versioning: ManagedFile | None
    gates: Mapping[str, ZervFlowGate]


def _indent(text: str) -> str:
    return "".join(f"    {line}" if line.strip() else line for line in text.splitlines(True))


def _job(name: str, text: str) -> str:
    return f"{name}:\n{_indent(text).rstrip()}\n"


def _versioning_default(versioning: ManagedFile) -> str:
    text = versioning.read_template()
    if EDITABLE_TAG.search(text):
        raise ManagedContentError(
            f"zerv versioning template {versioning.key}: holds editable block tags; it becomes "
            f"the default of ci's versioning block, so write only its jobs"
        )
    indented = _indent(text)
    if not JOB_KEY.search(indented):
        raise ManagedContentError(
            f"zerv versioning template {versioning.key}: no job found; write each job's key "
            f"at column 0 with its body indented below it"
        )
    return indented


def _sections(spec: ZervFlowWorkflowSpec, workflow: ZervFlowWorkflow) -> str:
    out: list[str] = []
    for section_field in fields(workflow):
        name = section_field.name
        section = getattr(workflow, name)
        if not (section.jobs or section.shown):
            continue
        gate = spec.gates.get(name)
        jobs = [(gate.name, gate.text)] if gate else []
        jobs += section.jobs.items()
        title = SECTION_TITLES[name]
        body = "\n".join(_job(job, text) for job, text in jobs)
        out.append(
            f"\n{RULE}\n# {title}\n{RULE}\n# (editable) {title.lower()}\n"
            f"{{% editable {name} %}}\n{body}{{% endeditable %}}\n"
        )
    return "".join(out)


def _check_job_names(spec: ZervFlowWorkflowSpec, blocks: Mapping[str, str]) -> None:
    seen: dict[str, str] = {}
    for block, text in blocks.items():
        gate = spec.gates.get(block)
        for index, match in enumerate(JOB_KEY.finditer(text)):
            job = match["name"]
            place = f"{block} (gate)" if gate and index == 0 and job == gate.name else block
            if job in seen:
                raise ManagedContentError(
                    f"zerv flow {spec.name}: job {job!r} is in both sections {seen[job]!r} "
                    f"and {place!r}; a job name appears once per workflow"
                )
            seen[job] = place


class ZervFlowGitHubActionsSpace(GitHubActionsSpace):
    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        return ZervFlowJobs()

    def _get_zerv_versioning(self) -> ManagedFile:
        return ZERV_PRE_RELEASE

    def _get_read_templates(self) -> list[ManagedFile]:
        return [*super()._get_read_templates(), self._get_zerv_versioning()]

    def _zerv_flow_workflows(self) -> tuple[ZervFlowWorkflowSpec, ...]:
        return (
            ZervFlowWorkflowSpec(CI, "ci", self._get_zerv_versioning(), ZERV_GATES),
            ZervFlowWorkflowSpec(CD, "cd", None, {}),
        )

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        flow_jobs = self._get_zerv_flow_jobs()
        specs = self._zerv_flow_workflows()
        files = {
            **super()._get_managed_files(),
            ".releaserc.mjs": ManagedFile(__package__, "releaserc.mjs"),
            ".github/workflows/semantic-pull-request.yml": ManagedFile(
                __package__, "semantic-pull-request.yml"
            ),
        }
        for path, managed_file in flow_jobs.workflows.items():
            if path in files or path in {spec.path for spec in specs}:
                raise ManagedContentError(
                    f"zerv flow: ZervFlowJobs.workflows declares {path!r}, which a Space "
                    f"already manages; give the reusable workflow another path"
                )
            files[path] = managed_file
        for spec in specs:
            managed_file = ManagedFile(__package__, f"{spec.name}.yml")
            if spec.versioning is not None:
                versioning = _versioning_default(spec.versioning)
                managed_file = managed_file.set_default(VERSIONING, versioning)
            if sections := _sections(spec, getattr(flow_jobs, spec.name)):
                managed_file = managed_file.insert(SECTIONS_HOOK, sections)
            files[spec.path] = managed_file
        return files

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        content = super()._managed_content(fetch)
        # on the blocks as sync writes them, so a job the repo added to a block by hand counts
        checks = {
            spec.path: partial(_check_job_names, spec) for spec in self._zerv_flow_workflows()
        }
        return replace(content, checks={**content.checks, **checks})
