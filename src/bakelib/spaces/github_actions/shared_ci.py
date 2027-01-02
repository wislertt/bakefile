import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from math import prod
from typing import Any, NamedTuple

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces.base.steps import (
    COVERAGE_DOWNLOADS,
    ON_TARGET_LEG,
    CiStep,
    CiWorkflow,
    TokenAccess,
)

from ._job_text import as_lines, indent, with_step_pins

EDITABLE_OPEN = re.compile(r"\{% editable (?P<name>[a-z_][a-z0-9_]*) %\}")


class SharedWorkflow(NamedTuple):
    path: str
    template: ManagedFile
    takes_test_matrix: bool = False


TEST = SharedWorkflow(
    ".github/workflows/test.yml", ManagedFile(__package__, "test.yml"), takes_test_matrix=True
)
SHARED_WORKFLOWS: dict[CiWorkflow, SharedWorkflow] = {
    "test": TEST,
    "lint": SharedWorkflow(".github/workflows/lint.yml", ManagedFile(__package__, "lint.yml")),
}
BUILD = SharedWorkflow(".github/workflows/build.yml", ManagedFile(__package__, "build.yml"))
# test.yml as it is when a step publishes the results: each matrix entry calls test-leg.yml
TEST_LEGS = ManagedFile(__package__, "test-legs.yml")
TEST_LEG = SharedWorkflow(
    ".github/workflows/test-leg.yml", ManagedFile(__package__, "test-leg.yml")
)
STEPS_KEY = "        steps:\n"
STEP_INDENT = " " * 12
JOBS_END = "\n    # additional jobs\n"
REPORT_INPUT = """\
type: boolean
default: false
description: "Whether to publish the results, never for a pull request from a fork"
"""
LEG_INPUTS = {
    "matrix": "type: string\nrequired: true\n",
    "artifact": "type: string\nrequired: true\n",
    "target": "type: boolean\nrequired: true\n",
    "report": "type: boolean\nrequired: true\n",
}
# the two keys of a matrix that are no axis
MATRIX_KEYS = ("include", "exclude")
INPUT_LIST_OPEN = "${{ fromJson(inputs."
INPUT_LIST_CLOSE = ") }}"
INPUT_TYPE = re.compile(r"^type: (?P<type>\w+)$", re.MULTILINE)
TAKE_OVER_SECRETS = (
    "# repository secrets; to use an environment, take this job over in the section's block "
    "and drop the ignore\n# arbitre ignore=secrets-outside-env\n"
)
PASS_ON_SECRETS = (
    "# repository secrets, passed on from the caller\n# arbitre ignore=secrets-outside-env\n"
)
# no dot first in a part, as upload-artifact skips hidden files
PLAIN_PATH = re.compile(r"[A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)*", re.ASCII)
UPLOAD_COVERAGE = """\
- name: upload-coverage
  id: upload-coverage
  uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
  with:
      name: ${{{{ inputs.artifact }}}}
      path: |
{files}      if-no-files-found: error
"""
LEG_OUTPUTS = {
    "target": "${{ inputs.target && runner.os == 'Linux' }}",
    "coverage_artifact_id": "${{ steps.upload-coverage.outputs.artifact-id }}",
}
DOWNLOAD_COVERAGE = f"""\
- name: download-coverage
  uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
  with:
      artifact-ids: ${{{{ needs.test.outputs.coverage_artifact_id }}}}
      path: {COVERAGE_DOWNLOADS}
"""
PLACE_COVERAGE = """\
- name: place-coverage
  env:
      DOWNLOADED: {downloads}
      ROOT: {root}
      FILES: {files}
      TARGET: ${{{{ needs.test.outputs.target }}}}
"""
# its errors name no downloaded file, as a test run picks those names
PLACE_COVERAGE_RUN = """\
  run: |
      read -ra files <<< "$FILES"
      declared=(-false)
      for file in "${files[@]}"; do
          declared+=(-o -path "./$file")
      done
      allowed=(-type f "(" "${declared[@]}" ")")
      undeclared=$(cd "$DOWNLOADED" && find . ! -type d ! "(" "${allowed[@]}" ")" -print -quit)
      if [ -n "$undeclared" ]; then
          echo "::error::the coverage artifact holds something other than the files $FILES"
          exit 1
      fi
      # only the scans read the files in the checkout, and they run on the target leg alone
      [ "$TARGET" = true ] || exit 0
      for file in "${files[@]}"; do
          tracked=$(git ls-files -- "$ROOT/$file")
          if [ -n "$tracked" ]; then
              echo "::error::$file is tracked by git, so the one a test run saved cannot replace it"
              exit 1
          fi
          if [ ! -f "$DOWNLOADED/$file" ]; then
              echo "::error::the target test run saved no $file"
              exit 1
          fi
          mkdir -p "$(dirname "$ROOT/$file")"
          cp "$DOWNLOADED/$file" "$ROOT/$file"
      done
"""


@dataclass(frozen=True)
class Grant:
    access: TokenAccess
    reasons: tuple[str, ...]


@dataclass
class CallerNeeds:
    secrets: set[str] = field(default_factory=set)
    permissions: dict[str, Grant] = field(default_factory=dict)
    reports: bool = False

    def add(self, step: CiStep) -> None:
        self.secrets |= step.secrets
        for scope, wanted in step.permissions.items():
            held = self.permissions.get(scope)
            if held is None or (held.access, wanted.access) == ("read", "write"):
                self.permissions[scope] = Grant(wanted.access, (wanted.why,))
            elif held.access == wanted.access and wanted.why not in held.reasons:
                self.permissions[scope] = Grant(held.access, (*held.reasons, wanted.why))


def permissions_key(permissions: Mapping[str, Grant], *, checkout: bool = True) -> str:
    if not permissions:
        return ""
    # a job's permissions key replaces the workflow's, so the job grants checkout's read again
    lines = ["    contents: read"] if checkout and "contents" not in permissions else []
    lines += [
        f"    {scope}: {grant.access} # {'; '.join(grant.reasons)}"
        for scope, grant in permissions.items()
    ]
    return "permissions:\n" + as_lines(lines)


@dataclass(frozen=True)
class StackCi:
    install_commands: list[str]
    cache_paths: set[str]
    steps: Mapping[str, CiStep]
    test_matrix: Mapping[str, str]
    test_inputs: Mapping[str, str]
    report_files: set[str]

    @property
    def reports(self) -> bool:
        return any("report" in step.workflows for step in self.steps.values())


def install_step(commands: list[str]) -> str:
    if not commands:
        return ""
    if len(commands) == 1:
        run = f"  run: {commands[0]}\n"
    else:
        run = "  run: |\n" + as_lines(f"      {command}" for command in commands)
    return f"- name: install-dependencies\n{run}\n"


def passed_secrets(secrets: set[str], note: str = TAKE_OVER_SECRETS) -> str:
    if not secrets:
        return ""
    passed = as_lines(f"    {name}: ${{{{ secrets.{name} }}}}" for name in sorted(secrets))
    return f"{note}secrets:\n{passed}"


def workflow_call(inputs: Mapping[str, str], secrets: set[str]) -> str:
    text = ""
    if inputs:
        text += "inputs:\n" + "".join(
            f"    {name}:\n{indent(indent(body))}" for name, body in inputs.items()
        )
    if secrets:
        text += "secrets:\n" + as_lines(
            f"    {name}:\n        required: false" for name in sorted(secrets)
        )
    return text


def _upload_coverage(report_files: set[str]) -> str:
    return UPLOAD_COVERAGE.format(
        files=as_lines(f"          {file}" for file in sorted(report_files))
    )


def _download_coverage(report_files: set[str]) -> str:
    files = sorted(report_files)
    # upload-artifact keeps the paths below the folder the files share
    root = posixpath.commonpath([posixpath.dirname(file) for file in files]) or "."
    names = " ".join(posixpath.relpath(file, root) for file in files)
    place = PLACE_COVERAGE.format(downloads=COVERAGE_DOWNLOADS, root=root, files=names)
    return f"{DOWNLOAD_COVERAGE}\n{place}{PLACE_COVERAGE_RUN}"


def _check_report_files(report_files: set[str]) -> None:
    for file in sorted(report_files):
        if not PLAIN_PATH.fullmatch(file):
            raise ManagedContentError(
                f"_get_ci_report_files() returns {file!r}; give a path from the repo root whose "
                f"parts start with a letter, digit or `_` and hold only those, `.` and `-`"
            )


def _check_step(name: str, step: CiStep, workflow: CiWorkflow) -> None:
    if workflow == "report":
        if step.hook != "after_test":
            raise ManagedContentError(
                f"CI step {name!r}: the report job takes a step only at the after_test hook"
            )
        return
    for scope, wanted in step.permissions.items():
        if wanted.access == "write":
            raise ManagedContentError(
                f"CI step {name!r}: asks for {scope}: write in {workflow}.yml, which runs the "
                f"project's code; give the step `workflows=frozenset({{'report'}})` and return "
                f"the files it reads from `_get_ci_report_files()`"
            )


def _steps_of(workflow: CiWorkflow, stack: StackCi) -> list[tuple[str, CiStep]]:
    steps = [(name, step) for name, step in stack.steps.items() if workflow in step.workflows]
    if stack.reports and stack.report_files:
        if workflow == "report":
            download = CiStep("after_test", _download_coverage(stack.report_files))
            steps.insert(0, ("download-coverage", download))
        elif workflow == "test":
            upload = CiStep("after_test", _upload_coverage(stack.report_files))
            steps.append(("upload-coverage", upload))
    return steps


# an input no step or axis reads goes with them, as a dropped step's secrets do
def _read_inputs(inputs: Mapping[str, str], text: str) -> dict[str, str]:
    return {
        name: body
        for name, body in inputs.items()
        if re.search(rf"\binputs\.{re.escape(name)}\b", text)
    }


def _add_steps(
    managed_file: ManagedFile, workflow: CiWorkflow, stack: StackCi, needs: CallerNeeds
) -> ManagedFile:
    taken = set(EDITABLE_OPEN.findall(managed_file.read_template()))
    for name, step in _steps_of(workflow, stack):
        _check_step(name, step, workflow)
        text = with_step_pins(workflow, step.text.rstrip() + "\n", taken)
        # the last hook ends the job's steps, so its blank line goes above the step
        spaced = f"\n{text}" if step.hook == "after_test" else f"{text}\n"
        hook = "report_steps" if workflow == "report" else step.hook
        managed_file = managed_file.insert(hook, spaced)
        needs.add(step)
    return managed_file


def _fill_project_job(
    managed_file: ManagedFile, workflow: CiWorkflow, stack: StackCi, needs: CallerNeeds
) -> ManagedFile:
    if stack.cache_paths:
        managed_file = managed_file.insert("cache_paths", as_lines(sorted(stack.cache_paths)))
    managed_file = _add_steps(managed_file, workflow, stack, needs)
    # after the steps, so a step at the install hook runs before the install
    if install := install_step(stack.install_commands):
        managed_file = managed_file.insert("install", install)
    return managed_file


def _add_axes(managed_file: ManagedFile, stack: StackCi) -> ManagedFile:
    if not stack.test_matrix:
        return managed_file
    axes = as_lines(f"{axis}: {value}" for axis, value in stack.test_matrix.items())
    return managed_file.insert("test_matrix", axes)


def _fill(
    workflow: CiWorkflow, shared: SharedWorkflow, stack: StackCi
) -> tuple[ManagedFile, CallerNeeds]:
    needs = CallerNeeds()
    managed_file = _fill_project_job(shared.template, workflow, stack, needs)
    if permissions := permissions_key(needs.permissions):
        managed_file = managed_file.insert("job_permissions", permissions)
    if shared.takes_test_matrix:
        managed_file = _add_axes(managed_file, stack)
    inputs = _read_inputs(stack.test_inputs, managed_file.read_template())
    if call := workflow_call(inputs, needs.secrets):
        managed_file = managed_file.insert("workflow_call", call)
    return managed_file, needs


def _test_job_steps() -> str:
    # from test.yml, so the two templates hold the steps once
    _, _, steps = TEST.template.read_template().partition(STEPS_KEY)
    lines = steps.partition(JOBS_END)[0].splitlines()
    return as_lines(line.removeprefix(STEP_INDENT) for line in lines)


def _target_input(axis: str) -> str:
    return f"target_{axis.replace('-', '_')}"


def _target_leg(stack: StackCi) -> str:
    on_target = [
        f"matrix.{axis} == inputs.{target}"
        for axis in stack.test_matrix
        if (target := _target_input(axis)) in stack.test_inputs
    ]
    return f"${{{{ {' && '.join(on_target)} }}}}" if on_target else "true"


# GitHub's checks list cuts the middle of a name, so the last part tells the runs apart
def _leg_name(job: str, leg: str, stack: StackCi) -> str:
    axes = ["os", *(axis for axis in stack.test_matrix if axis not in MATRIX_KEYS)]
    return f"name: {job} ({', '.join(f'${{{{ {leg}.{axis} }}}}' for axis in axes)})\n"


def _leg_input(name: str, body: str) -> str:
    declared = INPUT_TYPE.search(body)
    if declared is None:
        raise ManagedContentError(
            f"_get_ci_test_inputs() gives the input {name!r} no `type:` line; add one, such as "
            f"`type: string`"
        )
    return f"type: {declared['type']}\nrequired: true\n"


def _fill_test_leg(stack: StackCi) -> tuple[ManagedFile, list[str], CallerNeeds]:
    managed_file = TEST_LEG.template.insert("test_job_steps", _test_job_steps())
    managed_file = managed_file.insert("test_name", _leg_name("test", "matrix", stack))
    report_name = _leg_name("report", "fromJson(inputs.matrix)", stack)
    managed_file = managed_file.insert("report_name", report_name)
    test, report = CallerNeeds(), CallerNeeds()
    managed_file = _fill_project_job(managed_file, "test", stack, test)
    managed_file = _add_steps(managed_file, "report", stack, report)
    # always its own key: the caller's grant holds the report's rights, and blocks may edit the rest
    test_rights = permissions_key(test.permissions) or "permissions:\n    contents: read\n"
    managed_file = managed_file.insert("job_permissions", test_rights)
    if report_rights := permissions_key(report.permissions):
        managed_file = managed_file.insert("report_permissions", report_rights)
    outputs = [
        f"    {name}: {value}"
        for name, value in LEG_OUTPUTS.items()
        if re.search(rf"\bneeds\.test\.outputs\.{name}\b", managed_file.read_template())
    ]
    if outputs:
        managed_file = managed_file.insert("test_outputs", as_lines(["outputs:", *outputs]))
    text = managed_file.read_template()
    read = _read_inputs(stack.test_inputs, text)
    inputs = _read_inputs(LEG_INPUTS, text) | {
        name: _leg_input(name, body) for name, body in read.items()
    }
    needs = CallerNeeds(reports=True)
    for step in stack.steps.values():
        if step.workflows & {"test", "report"}:
            needs.add(step)
    managed_file = managed_file.insert("workflow_call", workflow_call(inputs, needs.secrets))
    return managed_file, list(inputs), needs


def _fill_test_legs(stack: StackCi, leg_inputs: list[str], needs: CallerNeeds) -> ManagedFile:
    own = {
        "matrix": "${{ toJson(matrix) }}",
        "artifact": "coverage-${{ strategy.job-index }}",
        "target": _target_leg(stack),
    }
    managed_file = _add_axes(TEST_LEGS, stack).insert(
        "leg_inputs",
        as_lines(f"{name}: {own.get(name, f'${{{{ inputs.{name} }}}}')}" for name in leg_inputs),
    )
    if permissions := permissions_key(needs.permissions):
        managed_file = managed_file.insert("job_permissions", permissions)
    if secrets := passed_secrets(needs.secrets, PASS_ON_SECRETS):
        managed_file = managed_file.insert("leg_secrets", secrets)
    read = _read_inputs(stack.test_inputs, managed_file.read_template())
    inputs = {"report": REPORT_INPUT} | read
    return managed_file.insert("workflow_call", workflow_call(inputs, needs.secrets))


def _fill_build(stack: StackCi) -> ManagedFile:
    managed_file = BUILD.template
    taken = set(EDITABLE_OPEN.findall(managed_file.read_template()))
    for name, step in stack.steps.items():
        if "build" not in step.workflows:
            continue
        if step.hook != "install" or step.secrets or step.permissions:
            raise ManagedContentError(
                f"CI step {name!r}: build.yml takes a step only at the install hook, with no "
                f"secrets or permissions"
            )
        text = with_step_pins("build", step.text.rstrip() + "\n", taken)
        managed_file = managed_file.insert("install", f"{text}\n")
    if install := install_step(stack.install_commands):
        managed_file = managed_file.insert("install", install)
    return managed_file


def read_workflow(path: str, text: str) -> dict[Any, Any]:
    import yaml

    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ManagedContentError(
            f"{path} is no valid YAML, so look at its editable blocks: {e}"
        ) from e


def _cannot_count(axis: str, why: str) -> ManagedContentError:
    return ManagedContentError(
        f"cannot count the coverage uploads, as {axis} in the matrix of {TEST.path} {why}; give "
        f"it a list, or return your own count from `_get_ci_uploads_waited()`"
    )


def _axis_values(axis: str, value: object, inputs: Mapping[str, Any]) -> list[object]:
    import yaml

    if isinstance(value, str) and value.startswith(INPUT_LIST_OPEN):
        name = value.removeprefix(INPUT_LIST_OPEN).removesuffix(INPUT_LIST_CLOSE)
        default = inputs.get(name, {}).get("default")
        value = yaml.safe_load(default) if isinstance(default, str) else None
    if not isinstance(value, list) or not value:
        raise _cannot_count(f"{axis!r}", "is no list bake can read")
    return value


def count_uploads(test_workflow: str) -> int:
    workflow = read_workflow(TEST.path, test_workflow)
    # YAML 1.1 reads the key `on` as true
    inputs = workflow[True]["workflow_call"]["inputs"]
    matrix = workflow["jobs"]["test"]["strategy"]["matrix"]
    for key in MATRIX_KEYS:
        if key in matrix:
            raise _cannot_count(f"{key!r}", "changes the runs one by one")
    axes = {axis: _axis_values(axis, value, inputs) for axis, value in matrix.items()}
    systems = axes.pop("os")
    # a project tested on macOS alone still waits for its runs
    waited = [name for name in systems if "macos" not in str(name).lower()] or systems
    return len(waited) * prod(len(values) for values in axes.values())


def check_read_only_jobs(path: str, publisher: str, _blocks: Mapping[str, str], text: str) -> None:
    workflow = read_workflow(path, text)
    for name, job in workflow["jobs"].items():
        # with no key at all, a job gets every right the caller grants
        rights = job.get("permissions", workflow.get("permissions", "write-all"))
        granted = rights.values() if isinstance(rights, dict) else [rights]
        if name != publisher and {"write", "write-all"} & set(granted):
            raise ManagedContentError(
                f"job {name!r} holds a write right, and only {publisher!r} may: the caller grants "
                f"the rights to publish the test results, and a job here runs the project's code; "
                f"keep `permissions:` with `contents: read` at the top of the file, or move the "
                f"job to a workflow of its own"
            )


def _check_test_legs(workflows: Mapping[str, ManagedFile], stack: StackCi) -> None:
    if TEST_LEG.path in workflows:
        raise ManagedContentError(
            f"zerv flow: ZervFlowJobs.workflows declares {TEST_LEG.path!r}, which bakelib's "
            f"{TEST.path} calls once per matrix entry; give the declared workflow another path, "
            f"or replace the template of {TEST.path} too"
        )
    if clash := sorted(LEG_INPUTS.keys() & stack.test_inputs.keys()):
        raise ManagedContentError(
            f"_get_ci_test_inputs() returns {clash}, which {TEST_LEG.path} already takes as its "
            f"own; give each another name"
        )


def _check_one_target_leg(stack: StackCi) -> None:
    scans = [name for name, step in stack.steps.items() if ON_TARGET_LEG in step.text]
    for axis in stack.test_matrix:
        if axis in MATRIX_KEYS or _target_input(axis) in stack.test_inputs:
            continue
        if scans:
            raise ManagedContentError(
                f"CI step {scans[0]!r} runs on the target test run alone, and the matrix axis "
                f"{axis!r} names no target, so it would run once per value; add the input "
                f"{_target_input(axis)!r} in `_get_ci_test_inputs()`, with the `type:` of "
                f"the axis's values and, as its `default:`, the value to run it on"
            )


def fill_shared_workflows(
    workflows: dict[str, ManagedFile], stack: StackCi
) -> dict[CiWorkflow, CallerNeeds]:
    # only bakelib's own templates have the hooks; a replaced one is the replacer's to fill
    if workflows.get(BUILD.path) == BUILD.template:
        workflows[BUILD.path] = _fill_build(stack)
    _check_report_files(stack.report_files)
    needs: dict[CiWorkflow, CallerNeeds] = {}
    if stack.reports and workflows.get(TEST.path) == TEST.template:
        _check_test_legs(workflows, stack)
        _check_one_target_leg(stack)
        leg, leg_inputs, needs["test"] = _fill_test_leg(stack)
        workflows[TEST_LEG.path] = leg
        workflows[TEST.path] = _fill_test_legs(stack, leg_inputs, needs["test"])
    for workflow, shared in SHARED_WORKFLOWS.items():
        if workflows.get(shared.path) == shared.template:
            workflows[shared.path], needs[workflow] = _fill(workflow, shared, stack)
    return needs
