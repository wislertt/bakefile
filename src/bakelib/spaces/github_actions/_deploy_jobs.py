import re
from collections.abc import Collection, Mapping
from typing import Literal, NamedTuple

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces.base.steps import (
    DeployJob,
    DeployWhen,
    DeployWorkflow,
    DistDownload,
    RegistryJob,
)

from ._job_text import as_lines, indent, pin_blocks
from .shared_ci import BUILD, Grant, install_step, permissions_key

CiBuild = Literal["with-deploys", "always"]
BUILD_JOB = "build"
VERSIONING_JOB = "zerv-versioning"
PRE_RELEASE_JOB = "check-pre-release"
STEPS_ANCHOR = "deploy-steps"
STEPS_BLOCK = "deploy_steps"
REGISTRY = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
WHEN_CONDITIONS: dict[DeployWhen, str] = {
    "pre-release-label": f"needs.{PRE_RELEASE_JOB}.outputs.has_label == 'true'",
    "release-candidate": f"needs.{PRE_RELEASE_JOB}.outputs.is_valid == 'true'",
}
DEPLOY_HEAD = """\
name: deploy-{registry}
{gates}runs-on: {{% editable {block}_runs_on %}}ubuntu-latest{{% endeditable %}}
timeout-minutes: {{% editable {block}_timeout %}}15{{% endeditable %}}
{permissions}env:
{env}defaults:
    run:
        shell: bash
"""
SETUP_STEPS = """\
- name: checkout
  uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

- name: setup-mise
  uses: jdx/mise-action@138657d3802327733c2c415677eb495ff96a46ca # v5.6.0
  with:
      cache: false # a publishing job restores no cache

{install}- name: setup-path
  run: echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"

"""
DOWNLOAD_DIST = """\
- name: download-dist
  uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
  with:
      pattern: dist-*
      path: {path}/
{merge}
"""
DOWNLOADS: dict[DistDownload, str] = {
    "merged": DOWNLOAD_DIST.format(path="dist", merge="      merge-multiple: true\n"),
    "by-target": DOWNLOAD_DIST.format(path="artifacts", merge=""),
}
WORKFLOW_HEAD = """\
# the caller grants the permissions: asking for more here fails a dry-run caller that grants less
# jactionlint ignore=excessive-permissions
name: {job}

on:
    workflow_call:
        inputs:
{inputs}
defaults:
    run:
        shell: bash

jobs:
    {job}:
        name: {job}
        runs-on: {{% editable {block}_runs_on %}}ubuntu-latest{{% endeditable %}}
        timeout-minutes: {{% editable {block}_timeout %}}15{{% endeditable %}}
        env:
{env}        steps:
"""
WORKFLOW_TAIL = """
    # additional jobs
{% editable jobs %}
{% endeditable %}
"""
VERSION_INPUT = """\
version:
    required: true
    type: string
    description: "{format} version to deploy"
"""
DRY_RUN_INPUT = """\
dry_run:
    required: false
    type: boolean
    default: false
    description: "Check the deploy and upload nothing"
"""
ALLOW_FAIL = """\
# allow_fail: a failed upload shows red without failing the workflow
# jactionlint ignore=continue-on-error
continue-on-error: true
"""


def _needs(jobs: list[str]) -> str:
    return f"needs: {jobs[0]}\n" if len(jobs) == 1 else f"needs: [{', '.join(jobs)}]\n"


def _if(whens: Collection[DeployWhen]) -> str:
    return f"if: ${{{{ {' || '.join(WHEN_CONDITIONS[when] for when in whens)} }}}}\n"


def _reject_invalid_deploy_jobs(
    workflow: DeployWorkflow,
    deploys: list[DeployJob],
    declared: Collection[str],
    registry_jobs: Mapping[str, RegistryJob],
) -> None:
    registries: set[str] = set()
    for deploy in deploys:
        where = f"_get_deploy_jobs(): {deploy}"
        if not REGISTRY.fullmatch(deploy.registry):
            raise ManagedContentError(
                f"{where}: registry {deploy.registry!r} is not a lowercase name with dashes, as "
                f"`--registry` takes"
            )
        if deploy.registry not in registry_jobs:
            raise ManagedContentError(
                f"{where}: no Space brings registry {deploy.registry!r}; give one of "
                f"{sorted(registry_jobs)}, or add it in `_get_registry_jobs()`"
            )
        if deploy.registry in registries:
            raise ManagedContentError(
                f"{where}: {workflow} deploys to {deploy.registry!r} twice; list each Registry "
                f"once per workflow"
            )
        for earlier in deploy.after:
            if earlier not in registries:
                raise ManagedContentError(
                    f"{where}: after names {earlier!r}, which {workflow} does not deploy before "
                    f"it; list the deploy to {earlier!r} earlier in {workflow}, or drop it"
                )
        registries.add(deploy.registry)
        if deploy.allow_fail and registry_jobs[deploy.registry].reusable:
            raise ManagedContentError(
                f"{where}: a job that calls a reusable workflow takes no continue-on-error; drop "
                f"allow_fail, or bring the Registry with a RegistryJob that is not reusable"
            )
        if deploy.when is None:
            continue
        if deploy.when not in WHEN_CONDITIONS:
            raise ManagedContentError(
                f"{where}: when is {deploy.when!r}; give one of {list(WHEN_CONDITIONS)} or None"
            )
        if workflow != "ci" or PRE_RELEASE_JOB not in declared:
            raise ManagedContentError(
                f"{where}: a deploy job with a `when` reads the outputs of job "
                f"{PRE_RELEASE_JOB!r}, which ci declares with ZERV_CI_VERSIONING; drop `when` or "
                f"move the job to ci"
            )


def by_workflow(deploys: list[DeployJob]) -> dict[DeployWorkflow, list[DeployJob]]:
    grouped: dict[DeployWorkflow, list[DeployJob]] = {"ci": [], "cd": []}
    for deploy in deploys:
        if deploy.workflow not in grouped:
            raise ManagedContentError(
                f"_get_deploy_jobs(): {deploy}: workflow {deploy.workflow!r} is not ci or cd"
            )
        grouped[deploy.workflow].append(deploy)
    return grouped


def _build_job(gating: list[DeployJob]) -> str:
    whens = [deploy.when for deploy in gating]
    build_needs, build_if = [VERSIONING_JOB], ""
    # a build no deploy job of the run uses is skipped with them
    if whens and all(whens):
        build_needs.append(PRE_RELEASE_JOB)
        build_if = _if(dict.fromkeys(when for when in whens if when))
    return (
        f"{_needs(build_needs)}{build_if}uses: $/{BUILD.path}\nwith:\n"
        f"    version: ${{{{ fromJson(needs.{VERSIONING_JOB}.outputs.versions).pep440 }}}}\n"
    )


def _version(registry_job: RegistryJob) -> str | None:
    publisher = registry_job.publisher
    if publisher is None or not publisher.needs_version:
        return None
    return (
        f"${{{{ fromJson(needs.{VERSIONING_JOB}.outputs.versions).{publisher.version_format} }}}}"
    )


class StepsInput(NamedTuple):
    block: str
    # appended to the `bake deploy` line
    dry_run_option: str = ""
    # an `if:` for the auth step, as a reusable workflow skips it on its dry_run input
    auth_if: str = ""
    # False drops the auth step and the token
    auth: bool = True


def deploy_steps(registry_job: RegistryJob, install: str, how: StepsInput) -> str:
    env = dict(registry_job.env)
    if registry_job.token and how.auth:
        env["BAKE_PUBLISH_TOKEN"] = registry_job.token
    auth = registry_job.auth if how.auth else ""
    if auth and how.auth_if:
        first, rest = auth.split("\n", 1)
        auth = f"{first}\n  if: {how.auth_if}\n{rest}"
    run = 'bake deploy --registry "$REGISTRY"'
    run += ' --version "$VERSION"' if _version(registry_job) else ""
    run += how.dry_run_option
    return (
        SETUP_STEPS.format(install=install)
        + (DOWNLOADS[registry_job.dist] if registry_job.dist else "")
        + auth
        + "- name: deploy\n"
        + (
            "  env:\n" + as_lines(f"      {key}: {value}" for key, value in env.items())
            if env
            else ""
        )
        + f"  run: {run}\n"
        + f"{{% editable {how.block} %}}\n{{% endeditable %}}\n"
    )


def _job_needs(deploy: DeployJob, registry_job: RegistryJob) -> list[str]:
    needs = [BUILD_JOB] if registry_job.dist else []
    needs += [VERSIONING_JOB] if _version(registry_job) else []
    needs += [PRE_RELEASE_JOB] if deploy.when else []
    return needs + [f"deploy-{registry}" for registry in deploy.after]


def _gates(deploy: DeployJob, registry_job: RegistryJob) -> str:
    needs = _job_needs(deploy, registry_job)
    gates = _needs(needs) if needs else ""
    gates += _if([deploy.when]) if deploy.when else ""
    return gates + (ALLOW_FAIL if deploy.allow_fail else "")


def _permissions(deploy: DeployJob, registry_job: RegistryJob) -> str:
    grants = {
        scope: Grant(permission.access, (permission.why,))
        for scope, permission in registry_job.permissions.items()
        if not (deploy.dry_run and permission.access == "write")
    }
    return permissions_key(grants) or "permissions:\n    contents: read\n"


def _head(deploy: DeployJob, registry_job: RegistryJob, job: str) -> str:
    version = _version(registry_job)
    env = {"REGISTRY": deploy.registry} | ({"VERSION": version} if version else {})
    return DEPLOY_HEAD.format(
        registry=deploy.registry,
        gates=_gates(deploy, registry_job),
        block=job.replace("-", "_"),
        permissions=_permissions(deploy, registry_job),
        env=as_lines(f"    {key}: {value}" for key, value in env.items()),
    )


def _caller(deploy: DeployJob, registry_job: RegistryJob, job: str) -> str:
    version = _version(registry_job)
    return (
        f"name: {job}\n{_gates(deploy, registry_job)}{_permissions(deploy, registry_job)}"
        f"uses: $/{workflow_path(deploy.registry)}\n"
        + ("with:\n" if version or deploy.dry_run else "")
        + (f"    version: {version}\n" if version else "")
        + ("    dry_run: true\n" if deploy.dry_run else "")
    )


def workflow_path(registry: str) -> str:
    return f".github/workflows/deploy-{registry}.yml"


def deploy_workflow(
    registry: str, registry_job: RegistryJob, install_commands: list[str]
) -> ManagedFile:
    job = f"deploy-{registry}"
    block = job.replace("-", "_")
    publisher = registry_job.publisher
    version = publisher is not None and publisher.needs_version
    inputs = DRY_RUN_INPUT
    if publisher is not None and publisher.needs_version:
        inputs = VERSION_INPUT.format(format=publisher.version_format) + inputs
    env = {
        "REGISTRY": registry,
        **({"VERSION": "${{ inputs.version }}"} if version else {}),
        "DRY_RUN": "${{ inputs.dry_run && '--dry-run' || '' }}",
    }
    how = StepsInput(
        f"{block}_steps",
        dry_run_option=' ${DRY_RUN:+"$DRY_RUN"}',
        auth_if="${{ !inputs.dry_run }}",
    )
    steps = deploy_steps(registry_job, install_step(install_commands), how)
    pinned = "".join(line for line, _ in pin_blocks(job, f"steps:\n{steps}", set()))
    text = (
        WORKFLOW_HEAD.format(
            job=job,
            block=block,
            inputs=indent(indent(indent(inputs))),
            env=indent(indent(indent(as_lines(f"{key}: {value}" for key, value in env.items())))),
        )
        + indent(indent(indent(pinned.split("\n", 1)[1])))
        + WORKFLOW_TAIL
    )
    return ManagedFile.from_text(text, package=__package__, name=f"deploy-{registry}.yml")


def _with_steps(
    registry_jobs: Mapping[str, RegistryJob], deploys: list[DeployJob], install: str
) -> dict[str, str]:
    # per inline Registry, its `steps:` key and text; a later job with the same list aliases it
    def steps_of(deploy: DeployJob, block: str) -> str:
        how = StepsInput(block, " --dry-run", auth=False) if deploy.dry_run else StepsInput(block)
        return deploy_steps(registry_jobs[deploy.registry], install, how)

    lists: dict[str, list[DeployJob]] = {}
    for deploy in deploys:
        if not registry_jobs[deploy.registry].reusable:
            lists.setdefault(steps_of(deploy, STEPS_BLOCK), []).append(deploy)
    taken: set[str] = set()
    steps: dict[str, str] = {}
    for number, users in enumerate(lists.values(), 1):
        suffix = "" if number == 1 else f"-{number}"
        anchor = f"{STEPS_ANCHOR}{suffix}" if len(users) > 1 else ""
        text = steps_of(users[0], STEPS_BLOCK + suffix.replace("-", "_"))
        # later jobs alias these steps for one pin block each; an unaliased anchor fails lint
        key = f"steps: &{anchor}" if anchor else "steps:"
        pinned = "".join(line for line, _ in pin_blocks("deploy", f"{key}\n{indent(text)}", taken))
        steps[users[0].registry] = pinned
        for later in users[1:]:
            steps[later.registry] = f"steps: *{anchor}\n"
    return steps


def deploy_jobs(
    workflow: DeployWorkflow,
    deploys: list[DeployJob],
    declared: Collection[str],
    install_commands: list[str],
    registry_jobs: Mapping[str, RegistryJob],
    *,
    build_always: bool = False,
) -> list[tuple[str, str]]:
    if not deploys and not build_always:
        return []
    if not deploys and VERSIONING_JOB not in declared:
        raise ManagedContentError(
            f"ci_build: {workflow} builds but declares no job {VERSIONING_JOB!r}, whose version "
            f"the {BUILD_JOB!r} job builds"
        )
    _reject_invalid_deploy_jobs(workflow, deploys, declared, registry_jobs)
    if VERSIONING_JOB not in declared:
        raise ManagedContentError(
            f"_get_deploy_jobs(): {workflow} has deploy jobs but declares no job "
            f"{VERSIONING_JOB!r}, whose version the {BUILD_JOB!r} job builds"
        )
    users = [deploy for deploy in deploys if registry_jobs[deploy.registry].dist]
    # an always-on build runs whether or not a deploy job does; else only for a job that needs it
    jobs = [(BUILD_JOB, _build_job([] if build_always else users))] if build_always or users else []
    steps = _with_steps(registry_jobs, deploys, install_step(install_commands))
    for deploy in deploys:
        job = f"deploy-{deploy.registry}"
        registry_job = registry_jobs[deploy.registry]
        if registry_job.reusable:
            jobs.append((job, _caller(deploy, registry_job, job)))
        else:
            jobs.append((job, _head(deploy, registry_job, job) + steps[deploy.registry]))
    return jobs
