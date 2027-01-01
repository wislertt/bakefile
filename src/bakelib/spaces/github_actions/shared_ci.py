import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces.base.steps import COVERAGE_DOWNLOADS, CiStep, CiWorkflow, TokenAccess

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
REPORT = SharedWorkflow(".github/workflows/report.yml", ManagedFile(__package__, "report.yml"))
# no dot first in a part, as upload-artifact skips hidden files
PLAIN_PATH = re.compile(r"[A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)*", re.ASCII)
UPLOAD_COVERAGE = """\
- name: upload-coverage
  uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
  with:
      name: coverage-${{{{ {target_run} && 'target' || strategy.job-index }}}}
      path: |
{files}      if-no-files-found: error
"""
DOWNLOAD_COVERAGE = f"""\
- name: download-coverage
  uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
  with:
      pattern: coverage-*
      path: {COVERAGE_DOWNLOADS}
"""
PLACE_COVERAGE = """\
- name: place-coverage
  env:
      DOWNLOADED: {downloads}
      ROOT: {root}
      FILES: {files}
"""
# its errors name no downloaded file, as a test run picks those names
PLACE_COVERAGE_RUN = """\
  run: |
      read -ra files <<< "$FILES"
      declared=(-false)
      for file in "${files[@]}"; do
          declared+=(-o -path "*/$file")
      done
      allowed=(-type f "(" "${declared[@]}" ")")
      undeclared=$(find "$DOWNLOADED" ! -type d ! "(" "${allowed[@]}" ")" -print -quit)
      if [ -n "$undeclared" ]; then
          echo "::error::a coverage-* artifact holds something other than the files $FILES"
          exit 1
      fi
      # download-artifact makes no folder for an artifact it downloads alone
      target="$DOWNLOADED/coverage-target"
      [ -d "$target" ] || target="$DOWNLOADED"
      for file in "${files[@]}"; do
          tracked=$(git ls-files -- "$ROOT/$file")
          if [ -n "$tracked" ]; then
              echo "::error::$file is tracked by git, so the one a test run saved cannot replace it"
              exit 1
          fi
          if [ ! -f "$target/$file" ]; then
              echo "::error::the target test run saved no $file"
              exit 1
          fi
          mkdir -p "$(dirname "$ROOT/$file")"
          cp "$target/$file" "$ROOT/$file"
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


def _upload_coverage(stack: StackCi) -> str:
    on_target = ["runner.os == 'Linux'"]
    for axis in stack.test_matrix:
        target = f"target_{axis.replace('-', '_')}"
        if target in stack.test_inputs:
            on_target.append(f"matrix.{axis} == inputs.{target}")
    return UPLOAD_COVERAGE.format(
        target_run=" && ".join(on_target),
        files=as_lines(f"          {file}" for file in sorted(stack.report_files)),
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
                f"CI step {name!r}: report.yml takes a step only at the after_test hook"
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
            steps.append(("upload-coverage", CiStep("after_test", _upload_coverage(stack))))
    return steps


# an input no step or axis reads goes with them, as a dropped step's secrets do
def _read_inputs(inputs: Mapping[str, str], text: str) -> dict[str, str]:
    return {
        name: body
        for name, body in inputs.items()
        if re.search(rf"\binputs\.{re.escape(name)}\b", text)
    }


def _fill(
    workflow: CiWorkflow, shared: SharedWorkflow, stack: StackCi
) -> tuple[ManagedFile, CallerNeeds]:
    managed_file = shared.template
    if stack.cache_paths:
        managed_file = managed_file.insert("cache_paths", as_lines(sorted(stack.cache_paths)))
    taken = set(EDITABLE_OPEN.findall(managed_file.read_template()))
    job_id = workflow.replace("-", "_")
    needs = CallerNeeds()
    for name, step in _steps_of(workflow, stack):
        _check_step(name, step, workflow)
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
    if shared.takes_test_matrix and stack.test_matrix:
        axes = as_lines(f"{axis}: {value}" for axis, value in stack.test_matrix.items())
        managed_file = managed_file.insert("test_matrix", axes)
    inputs = _read_inputs(stack.test_inputs, managed_file.read_template())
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
    if workflows.get(BUILD.path) == BUILD.template:
        workflows[BUILD.path] = _fill_build(stack)
    _check_report_files(stack.report_files)
    needs: dict[CiWorkflow, CallerNeeds] = {}
    # before the loop fills test.yml, whose artifacts the report reads
    if stack.reports and workflows.get(TEST.path) == TEST.template:
        # it installs and caches nothing, so no code of the project runs beside its rights
        bare = replace(stack, install_commands=[], cache_paths=set(), test_matrix={})
        report, needs["report"] = _fill("report", REPORT, bare)
        workflows.setdefault(REPORT.path, report)
    for workflow, shared in SHARED_WORKFLOWS.items():
        if workflows.get(shared.path) == shared.template:
            workflows[shared.path], needs[workflow] = _fill(workflow, shared, stack)
    return needs
