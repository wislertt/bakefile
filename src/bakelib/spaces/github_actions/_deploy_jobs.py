import re
from collections.abc import Collection

from bakelib.managed_content import ManagedContentError
from bakelib.spaces.base.steps import DeployJob, DeployWhen, DeployWorkflow

from ._job_text import indent, pin_blocks
from .shared_ci import BUILD, install_step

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
{needs}runs-on: {{% editable {block}_runs_on %}}ubuntu-latest{{% endeditable %}}
timeout-minutes: {{% editable {block}_timeout %}}15{{% endeditable %}}
permissions:
    contents: read
    id-token: write # upload by trusted publishing
env:
    REGISTRY: {registry}
defaults:
    run:
        shell: bash
"""
DEPLOY_STEPS = """\
- name: checkout
  uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

- name: setup-mise
  uses: jdx/mise-action@138657d3802327733c2c415677eb495ff96a46ca # v5.6.0

{install}- name: setup-path
  run: echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"

- name: download-dist
  uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
  with:
      pattern: dist-*
      path: dist/
      merge-multiple: true

- name: deploy
  run: bake deploy --registry "$REGISTRY"
{{% editable deploy_steps %}}
{{% endeditable %}}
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
    workflow: DeployWorkflow, deploys: list[DeployJob], declared: Collection[str]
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
        if deploy.registry in registries:
            raise ManagedContentError(
                f"{where}: {workflow} deploys to {deploy.registry!r} twice; list each Registry "
                f"once per workflow"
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


def _build_job(deploys: list[DeployJob]) -> str:
    whens = [deploy.when for deploy in deploys]
    build_needs, build_if = [VERSIONING_JOB], ""
    # a build no deploy job of the run uses is skipped with them
    if all(whens):
        build_needs.append(PRE_RELEASE_JOB)
        build_if = _if(dict.fromkeys(when for when in whens if when))
    return (
        f"{_needs(build_needs)}{build_if}uses: $/{BUILD.path}\nwith:\n"
        f"    version: ${{{{ fromJson(needs.{VERSIONING_JOB}.outputs.versions).pep440 }}}}\n"
    )


def deploy_jobs(
    workflow: DeployWorkflow,
    deploys: list[DeployJob],
    declared: Collection[str],
    install_commands: list[str],
) -> list[tuple[str, str]]:
    if not deploys:
        return []
    _reject_invalid_deploy_jobs(workflow, deploys, declared)
    if VERSIONING_JOB not in declared:
        raise ManagedContentError(
            f"_get_deploy_jobs(): {workflow} has deploy jobs but declares no job "
            f"{VERSIONING_JOB!r}, whose version the {BUILD_JOB!r} job builds"
        )
    jobs = [(BUILD_JOB, _build_job(deploys))]
    steps = DEPLOY_STEPS.format(install=install_step(install_commands))
    for position, deploy in enumerate(deploys):
        needs = [BUILD_JOB] + ([PRE_RELEASE_JOB] if deploy.when else [])
        head = _needs(needs) + (_if([deploy.when]) if deploy.when else "")
        head += ALLOW_FAIL if deploy.allow_fail else ""
        job = f"deploy-{deploy.registry}"
        text = DEPLOY_HEAD.format(registry=deploy.registry, needs=head, block=job.replace("-", "_"))
        if position == 0:
            # later jobs alias these steps for one pin block each; an unaliased anchor fails lint
            anchor = f" &{STEPS_ANCHOR}" if len(deploys) > 1 else ""
            text += f"steps:{anchor}\n{indent(steps)}"
            text = "".join(line for line, _ in pin_blocks("deploy", text, set()))
        else:
            text += f"steps: *{STEPS_ANCHOR}\n"
        jobs.append((job, text))
    return jobs
