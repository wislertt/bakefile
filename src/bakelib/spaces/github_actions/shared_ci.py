import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import NamedTuple

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces.base.steps import CiStep, CiWorkflow, TokenAccess

from ._job_text import as_lines, indent, with_step_pins

EDITABLE_OPEN = re.compile(r"\{% editable (?P<name>[a-z_][a-z0-9_]*) %\}")


class SharedWorkflow(NamedTuple):
    path: str
    template: ManagedFile
    takes_test_matrix: bool = False
    runs_hook_tool: bool = False


SHARED_WORKFLOWS: dict[CiWorkflow, SharedWorkflow] = {
    "test": SharedWorkflow(
        ".github/workflows/test.yml", ManagedFile(__package__, "test.yml"), takes_test_matrix=True
    ),
    "lint": SharedWorkflow(
        ".github/workflows/lint.yml", ManagedFile(__package__, "lint.yml"), runs_hook_tool=True
    ),
}
PUBLISH = SharedWorkflow(".github/workflows/publish.yml", ManagedFile(__package__, "publish.yml"))
BUILD = SharedWorkflow(".github/workflows/build.yml", ManagedFile(__package__, "build.yml"))


@dataclass(frozen=True)
class Grant:
    access: TokenAccess
    reasons: tuple[str, ...]


@dataclass
class CallerNeeds:
    secrets: set[str] = field(default_factory=set)
    permissions: dict[str, Grant] = field(default_factory=dict)

    def add(self, step: CiStep) -> None:
        self.secrets |= step.secrets
        for scope, wanted in step.permissions.items():
            held = self.permissions.get(scope)
            if held is None or (held.access, wanted.access) == ("read", "write"):
                self.permissions[scope] = Grant(wanted.access, (wanted.why,))
            elif held.access == wanted.access and wanted.why not in held.reasons:
                self.permissions[scope] = Grant(held.access, (*held.reasons, wanted.why))


def permissions_key(permissions: Mapping[str, Grant]) -> str:
    if not permissions:
        return ""
    # a job's permissions key replaces the workflow's, so the job grants checkout's read again
    lines = [] if "contents" in permissions else ["    contents: read"]
    lines += [
        f"    {scope}: {grant.access} # {'; '.join(grant.reasons)}"
        for scope, grant in permissions.items()
    ]
    return "permissions:\n" + as_lines(lines)


class HookToolRun(NamedTuple):
    hook_tool: str
    command: str


@dataclass(frozen=True)
class StackCi:
    install_commands: list[str]
    cache_paths: set[str]
    steps: Mapping[str, CiStep]
    test_matrix: Mapping[str, str]
    test_inputs: Mapping[str, str]
    hook_tool_run: HookToolRun | None = None


def install_step(commands: list[str]) -> str:
    if not commands:
        return ""
    if len(commands) == 1:
        run = f"  run: {commands[0]}\n"
    else:
        run = "  run: |\n" + as_lines(f"      {command}" for command in commands)
    return f"- name: install-dependencies\n{run}\n"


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


def _fill(
    workflow: CiWorkflow, shared: SharedWorkflow, stack: StackCi
) -> tuple[ManagedFile, CallerNeeds]:
    managed_file = shared.template
    if stack.cache_paths:
        managed_file = managed_file.insert("cache_paths", as_lines(sorted(stack.cache_paths)))
    taken = set(EDITABLE_OPEN.findall(managed_file.read_template()))
    job_id = workflow.replace("-", "_")
    needs = CallerNeeds()
    for step in stack.steps.values():
        if workflow in step.workflows:
            text = with_step_pins(job_id, step.text.rstrip() + "\n", taken)
            # the last hook ends the job's steps, so its blank line goes above the step
            spaced = f"\n{text}" if step.hook == "after_test" else f"{text}\n"
            managed_file = managed_file.insert(step.hook, spaced)
            needs.add(step)
    # after the steps, so a step at the install hook runs before the install
    if install := install_step(stack.install_commands):
        managed_file = managed_file.insert("install", install)
    if permissions := permissions_key(needs.permissions):
        managed_file = managed_file.insert("job_permissions", permissions)
    if shared.runs_hook_tool and stack.hook_tool_run is not None:
        tool, command = stack.hook_tool_run
        run = f"- name: run-{tool}\n  run: {command}\n\n"
        managed_file = managed_file.insert("hook_tool_run", run)
    inputs: dict[str, str] = {}
    if shared.takes_test_matrix:
        if stack.test_matrix:
            axes = as_lines(f"{axis}: {value}" for axis, value in stack.test_matrix.items())
            managed_file = managed_file.insert("test_matrix", axes)
        # an input no step or axis reads goes with them, as a dropped step's secrets do
        text = managed_file.read_template()
        inputs = {
            name: body
            for name, body in stack.test_inputs.items()
            if re.search(rf"\binputs\.{re.escape(name)}\b", text)
        }
    if call := workflow_call(inputs, needs.secrets):
        managed_file = managed_file.insert("workflow_call", call)
    return managed_file, needs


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


def fill_shared_workflows(
    workflows: dict[str, ManagedFile], stack: StackCi
) -> dict[CiWorkflow, CallerNeeds]:
    # only bakelib's own templates have the hooks; a replaced one is the replacer's to fill
    install = install_step(stack.install_commands)
    if workflows.get(PUBLISH.path) == PUBLISH.template and install:
        workflows[PUBLISH.path] = PUBLISH.template.insert("install", install)
    if workflows.get(BUILD.path) == BUILD.template:
        workflows[BUILD.path] = _fill_build(stack)
    needs: dict[CiWorkflow, CallerNeeds] = {}
    for workflow, shared in SHARED_WORKFLOWS.items():
        if workflows.get(shared.path) == shared.template:
            workflows[shared.path], needs[workflow] = _fill(workflow, shared, stack)
    return needs
