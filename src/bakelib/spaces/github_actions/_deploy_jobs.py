import re
from collections.abc import Collection, Mapping
from typing import Literal

from bakelib.managed_content import ManagedContentError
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
# crates.io accepts trusted publishing from a reusable workflow, so its upload needs no job here
UNGENERATED_REGISTRIES = ("crates",)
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
STEPS_BLOCK = "{% editable deploy_steps %}\n{% endeditable %}\n"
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
        if deploy.registry in UNGENERATED_REGISTRIES:
            raise ManagedContentError(
                f"{where}: registry {deploy.registry!r} has no generated deploy job; write the "
                f"job in the section's block"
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


def _steps(registry_job: RegistryJob, install: str) -> str:
    env = dict(registry_job.env)
    if registry_job.token:
        env["BAKE_PUBLISH_TOKEN"] = registry_job.token
    run = 'bake deploy --registry "$REGISTRY"'
    run += ' --version "$VERSION"' if _version(registry_job) else ""
    return (
        SETUP_STEPS.format(install=install)
        + (DOWNLOADS[registry_job.dist] if registry_job.dist else "")
        + registry_job.auth
        + "- name: deploy\n"
        + (
            "  env:\n" + as_lines(f"      {key}: {value}" for key, value in env.items())
            if env
            else ""
        )
        + f"  run: {run}\n"
        + STEPS_BLOCK
    )


def _job_needs(deploy: DeployJob, registry_job: RegistryJob) -> list[str]:
    needs = [BUILD_JOB] if registry_job.dist else []
    needs += [VERSIONING_JOB] if _version(registry_job) else []
    needs += [PRE_RELEASE_JOB] if deploy.when else []
    return needs + [f"deploy-{registry}" for registry in deploy.after]


def _head(deploy: DeployJob, registry_job: RegistryJob, job: str) -> str:
    version = _version(registry_job)
    needs = _job_needs(deploy, registry_job)
    gates = _needs(needs) if needs else ""
    gates += _if([deploy.when]) if deploy.when else ""
    gates += ALLOW_FAIL if deploy.allow_fail else ""
    grants = {
        scope: Grant(permission.access, (permission.why,))
        for scope, permission in registry_job.permissions.items()
    }
    env = {"REGISTRY": deploy.registry} | ({"VERSION": version} if version else {})
    return DEPLOY_HEAD.format(
        registry=deploy.registry,
        gates=gates,
        block=job.replace("-", "_"),
        permissions=permissions_key(grants) or "permissions:\n    contents: read\n",
        env=as_lines(f"    {key}: {value}" for key, value in env.items()),
    )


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
    install = install_step(install_commands)
    steps = {deploy.registry: _steps(registry_jobs[deploy.registry], install) for deploy in deploys}
    # TODO: give each distinct step list its own anchor, editable block and pin blocks
    if len(set(steps.values())) > 1:
        raise ManagedContentError(
            f"_get_deploy_jobs(): {workflow} deploys to {list(steps)}, whose jobs have different "
            f"steps; list them in different workflows"
        )
    # an always-on build runs whether or not a deploy job does
    jobs = [(BUILD_JOB, _build_job([] if build_always else deploys))]
    for position, deploy in enumerate(deploys):
        job = f"deploy-{deploy.registry}"
        text = _head(deploy, registry_jobs[deploy.registry], job)
        if position == 0:
            # later jobs alias these steps for one pin block each; an unaliased anchor fails lint
            anchor = f" &{STEPS_ANCHOR}" if len(deploys) > 1 else ""
            text += f"steps:{anchor}\n{indent(steps[deploy.registry])}"
            text = "".join(line for line, _ in pin_blocks("deploy", text, set()))
        else:
            text += f"steps: *{STEPS_ANCHOR}\n"
        jobs.append((job, text))
    return jobs
