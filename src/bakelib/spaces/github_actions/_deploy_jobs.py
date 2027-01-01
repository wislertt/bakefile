import re
from collections.abc import Collection, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, NamedTuple

from bakelib.managed_content import ManagedContentError, ManagedFile
from bakelib.spaces.base.deployable import POST_DEPLOY_PHASE, PRE_DEPLOY_PHASE
from bakelib.spaces.base.steps import (
    CHECK_TRUST_JOB,
    DIST_DOWNLOAD_DIRS,
    OWN_REPO,
    TRUSTED,
    DeployJob,
    DeployWhen,
    DeployWorkflow,
    DistDownload,
    RegistryJob,
)

from ._job_text import as_lines, indent, pin_blocks
from .shared_ci import BUILD, Grant, install_step, permissions_key

if TYPE_CHECKING:
    import zerv

    from bakelib.spaces.lib import Publisher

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
# the rulesets bake declares keep this token off the default branch and the release tags
EVENTS_WHY = "deploy and check-deploy push their deploy events to the storage branch"
PULL_REQUESTS_WHY = "deploy links each shipped commit to its pull request for lead time"
# gh reads it, so bake deploy looks up pull requests without ever reading a token itself
GH_TOKEN = "${{ github.token }}"
NOT_A_MANUAL_RUN = "github.event_name != 'workflow_dispatch'"
DEPLOY_HEAD = """\
name: {job}
{gates}runs-on: {{% editable {block}_runs_on %}}ubuntu-26.04{{% endeditable %}}
timeout-minutes: {{% editable {block}_timeout %}}{timeout}{{% endeditable %}}
{keys}defaults:
    run:
        shell: bash
"""
# lead time and fixes read the history and the pull request refs
FULL_HISTORY = """\
  with:
      fetch-depth: 0
      filter: blob:none
      persist-credentials: true # git fetches old files on demand; a real deploy pushes its events
"""
KEEPS_TOKEN = """\
  with:
      persist-credentials: true # the deploy may use git on origin
"""
SETUP_STEPS = """\
- name: checkout
  uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
{checkout_with}
- name: setup-mise
  uses: jdx/mise-action@52c224d3fd1306f28093070a2459b5ad26d3fcf7 # v5.8.0
  with:
      cache: false # no cache beside a token that may hold contents: write

{install}- name: setup-path
  run: echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"

"""
# the last step, so a failed upload leaves the output empty
SET_UPLOADED = """\
- name: set-uploaded
  id: set-uploaded
  run: echo "uploaded=true" >> "$GITHUB_OUTPUT"
"""
UPLOAD_OUTPUTS = """\
outputs:
    uploaded: ${{ steps.set-uploaded.outputs.uploaded }}
"""
FIRST_LEG = "${{ strategy.job-index == 0 }}"
BUILD_ARTIFACT_IDS = f"${{{{ needs.{BUILD_JOB}.outputs.dist_artifact_ids }}}}"
DOWNLOAD_DIST = """\
- name: download-dist
  uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
  with:
      artifact-ids: {ids}
      path: {folder}/{{{{ bakefile.dist_leg_folder }}}}

- name: check-dist
  env:
      ARTIFACT_IDS: {ids}
      DOWNLOADED: {folder}
"""
CHECK_DIST = """\
  run: |
      # download-artifact only warns when one of several artifacts is missing
      shopt -s nullglob
      read -ra ids <<< "${ARTIFACT_IDS//,/ }"
      folders=("$DOWNLOADED"/dist-*/)
      if [ "${#ids[@]}" -ne {{ bakefile.build_leg_count }} ] || \
[ "${#folders[@]}" -ne {{ bakefile.build_leg_count }} ]; then
          echo "::error::legs: {{ bakefile.build_leg_count }}, \
artifact IDs: ${#ids[@]}, downloads: ${#folders[@]}"
          exit 1
      fi
"""
MERGE_DIST = f"""\
      mkdir -p {DIST_DOWNLOAD_DIRS["merged"]}
      for folder in "${{folders[@]}}"; do
          cp -R "$folder." {DIST_DOWNLOAD_DIRS["merged"]}/
      done
"""
# merging starts outside the checkout, so dist/ holds only what the legs built
DOWNLOAD_FOLDERS: dict[DistDownload, str] = {
    "merged": f"${{{{ runner.temp }}}}/{DIST_DOWNLOAD_DIRS['merged']}",
    "by-target": DIST_DOWNLOAD_DIRS["by-target"],
}
WORKFLOW_HEAD = """\
# the caller grants the permissions: asking for more here fails a dry-run caller that grants less
# arbitre ignore=excessive-permissions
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
        if: ${{{{ {own_repo} }}}}
        runs-on: {{% editable {block}_runs_on %}}ubuntu-26.04{{% endeditable %}}
        timeout-minutes: {{% editable {block}_timeout %}}{timeout}{{% endeditable %}}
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
ARTIFACT_IDS_INPUT = """\
dist_artifact_ids:
    required: true
    type: string
    description: "IDs of the artifacts to deploy, as build.yml outputs them"
"""
DRY_RUN_INPUT = """\
dry_run:
    required: false
    type: boolean
    default: false
    description: "Check the deploy and upload nothing"
"""
ALLOW_FAIL = """\
# allow_fail: a failed job shows red without failing the workflow
# arbitre ignore=continue-on-error
continue-on-error: true
"""


def _needs(jobs: list[str]) -> str:
    return f"needs: {jobs[0]}\n" if len(jobs) == 1 else f"needs: [{', '.join(jobs)}]\n"


def _if(whens: Collection[DeployWhen]) -> str:
    return f"if: ${{{{ {' || '.join(WHEN_CONDITIONS[when] for when in whens)} }}}}\n"


def _job_names(registry: str) -> tuple[str, str]:
    job = f"deploy-{registry}"
    return job, job.replace("-", "_")


def _check_job(registry: str) -> tuple[str, str]:
    job, block = _job_names(registry)
    return f"check-{job}", f"check_{block}"


def is_split(deploy: DeployJob, registry_job: RegistryJob) -> bool:
    # a dry run uploads nothing, so one job with no write grant runs it all
    return registry_job.publish_step is not None and not deploy.dry_run


def _env_lines(env: Mapping[str, str], prefix: str = "") -> str:
    return as_lines(f"{prefix}{key}: {value}" for key, value in env.items())


def _version_format(registry_job: RegistryJob) -> "zerv.OutputFormat | None":
    publisher = registry_job.publisher
    return publisher.version_format if publisher is not None else None


def _deploy_passes_version(registry_job: RegistryJob) -> bool:
    publisher = registry_job.publisher
    return publisher is not None and publisher.needs_version


def _job_version(deploy: DeployJob, registry_job: RegistryJob) -> str | None:
    version_format = _version_format(registry_job)
    if version_format is None:
        return None
    # an inline dry run renders no check-deploy step, so only a deploy that takes a version reads it
    if deploy.dry_run and not registry_job.reusable and not _deploy_passes_version(registry_job):
        return None
    return f"${{{{ fromJson(needs.{VERSIONING_JOB}.outputs.versions).{version_format} }}}}"


def _reject_invalid_registry(
    where: str,
    deploy: DeployJob,
    workflow: DeployWorkflow,
    earlier_registries: Collection[str],
    registry_jobs: Mapping[str, RegistryJob],
) -> None:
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
    if deploy.registry in earlier_registries:
        raise ManagedContentError(
            f"{where}: {workflow} deploys to {deploy.registry!r} twice; list each Registry "
            f"once per workflow"
        )
    for earlier in deploy.after:
        if earlier not in earlier_registries:
            raise ManagedContentError(
                f"{where}: after names {earlier!r}, which {workflow} does not deploy before "
                f"it; list the deploy to {earlier!r} earlier in {workflow}, or drop it"
            )
    if deploy.allow_fail and registry_jobs[deploy.registry].reusable:
        raise ManagedContentError(
            f"{where}: a job that calls a reusable workflow takes no continue-on-error; drop "
            f"allow_fail, or bring the Registry with a RegistryJob that is not reusable"
        )
    _reject_invalid_split(where, registry_jobs[deploy.registry])


def _reject_invalid_split(where: str, registry_job: RegistryJob) -> None:
    if registry_job.publish_step is None:
        return
    takes_files = registry_job.dist and registry_job.publisher
    if registry_job.reusable or not takes_files:
        raise ManagedContentError(
            f"{where}: a RegistryJob with publish_step={registry_job.publish_step!r} uploads "
            f"what build made from a job of its own, so it takes a dist and a publisher, and "
            f"not reusable; set publish_step=None to deploy from one job"
        )


def _reject_invalid_when(
    where: str, deploy: DeployJob, workflow: DeployWorkflow, declared: Collection[str]
) -> None:
    if deploy.when is None:
        return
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


def _reject_invalid_deploy_jobs(
    workflow: DeployWorkflow,
    deploys: list[DeployJob],
    declared: Collection[str],
    registry_jobs: Mapping[str, RegistryJob],
) -> None:
    registries: set[str] = set()
    for deploy in deploys:
        where = f"_get_deploy_jobs(): {deploy}"
        _reject_invalid_registry(where, deploy, workflow, registries, registry_jobs)
        registries.add(deploy.registry)
        _reject_invalid_when(where, deploy, workflow, declared)


def by_workflow(deploys: list[DeployJob]) -> dict[DeployWorkflow, list[DeployJob]]:
    grouped: dict[DeployWorkflow, list[DeployJob]] = {"ci": [], "cd": []}
    for deploy in deploys:
        if deploy.workflow not in grouped:
            raise ManagedContentError(
                f"_get_deploy_jobs(): {deploy}: workflow {deploy.workflow!r} is not ci or cd"
            )
        grouped[deploy.workflow].append(deploy)
    return grouped


def _with_dry_runs(
    deploys: list[DeployJob], registry_jobs: Mapping[str, RegistryJob]
) -> Mapping[str, RegistryJob]:
    # one job dry-runs every tier, so it makes the files itself and needs no build
    alone = {
        deploy.registry: replace(registry_jobs[deploy.registry], dist=None, publish_step=None)
        for deploy in deploys
        if deploy.dry_run
        and deploy.registry in registry_jobs
        and registry_jobs[deploy.registry].built_by_pre_deploy
    }
    return {**registry_jobs, **alone}


def downloading_dist(
    deploys: list[DeployJob], registry_jobs: Mapping[str, RegistryJob]
) -> list[DeployJob]:
    registry_jobs = _with_dry_runs(deploys, registry_jobs)
    # an unknown Registry is left for deploy_jobs to reject
    return [d for d in deploys if d.registry in registry_jobs and registry_jobs[d.registry].dist]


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


def pre_deploy_step(registry: str, registry_job: RegistryJob) -> str:
    env = {**registry_job.env, "VERSION": "${{ inputs.version }}"}
    run = f'bake deploy --registry {registry} --version "$VERSION" --tier {PRE_DEPLOY_PHASE}'
    step = _run_step(f"pre-deploy-{registry}", env, run) + "\n"
    return _if_step(step, FIRST_LEG) if registry_job.built_by_pre_deploy else step


class DeployStepsConfig(NamedTuple):
    steps_block: str
    dry_run_option: str = ""
    real_deploy_steps: bool = True
    real_deploy_if: str = ""
    # the Deploy unit of the events the job records, None when it records none
    event_unit: str | None = None
    artifact_ids: str = BUILD_ARTIFACT_IDS


def _download_steps(dist: DistDownload | None, artifact_ids: str) -> str:
    if dist is None:
        return ""
    download = DOWNLOAD_DIST.format(ids=artifact_ids, folder=DOWNLOAD_FOLDERS[dist])
    return f"{download}{CHECK_DIST}{MERGE_DIST if dist == 'merged' else ''}\n"


def _if_step(step: str, condition: str) -> str:
    first, rest = step.split("\n", 1)
    return f"{first}\n  if: {condition}\n{rest}"


def _real_deploy_step(step: str, config: DeployStepsConfig) -> str:
    if not step or not config.real_deploy_steps:
        return ""
    if not config.real_deploy_if:
        return step
    return _if_step(step, config.real_deploy_if)


def _run_step(name: str, env: Mapping[str, str], run: str) -> str:
    env_key = "  env:\n" + _env_lines(env, "      ") if env else ""
    return f"- name: {name}\n{env_key}  run: {run}\n"


def deploy_steps(registry_job: RegistryJob, install: str, config: DeployStepsConfig) -> str:
    version_option = ' --version "$VERSION"'
    deploy_env = dict(registry_job.env)
    if registry_job.token and config.real_deploy_steps:
        deploy_env["BAKE_PUBLISH_TOKEN"] = registry_job.token
    deploy_run = 'bake deploy --registry "$REGISTRY"'
    # a deploy that records its event names the version; a dry run records none
    records_events = registry_job.records_events and config.event_unit is not None
    records_version = records_events and config.real_deploy_steps
    if records_version:
        deploy_env["GH_TOKEN"] = GH_TOKEN
    passes_version = _deploy_passes_version(registry_job) or (
        records_version and _version_format(registry_job) is not None
    )
    deploy_run += version_option if passes_version else ""
    check_run = 'bake check-deploy --registry "$REGISTRY"'
    check_run += version_option if _version_format(registry_job) else ""
    check = _real_deploy_step(_run_step("check-deploy", registry_job.env, check_run), config)
    checkout_with = FULL_HISTORY if records_events else KEEPS_TOKEN
    return (
        SETUP_STEPS.format(checkout_with=checkout_with, install=install)
        + _download_steps(registry_job.dist, config.artifact_ids)
        + _real_deploy_step(registry_job.auth, config)
        + _run_step("deploy", deploy_env, deploy_run + config.dry_run_option)
        + (f"\n{check}" if check else "")
        + f"{{% editable {config.steps_block} %}}\n{{% endeditable %}}\n"
    )


def _publish_script(publisher: "Publisher") -> str:
    command = publisher.publish_command or ""
    if publisher.already_exists_message is None:
        return publisher.publish_script(command)
    return publisher.publish_script(
        "# a rerun passes when the version is there from an earlier run\n"
        f'{command} 2>&1 | tee "$RUNNER_TEMP/publish.log" ||\n'
        f'    grep -qF "{publisher.already_exists_message}" "$RUNNER_TEMP/publish.log"'
    )


def _upload_steps(registry_job: RegistryJob, publisher: "Publisher") -> str:
    script = as_lines(f"      {line}" for line in _publish_script(publisher).splitlines())
    token_env = publisher._token_env(registry_job.token) if registry_job.token else {}
    return (
        _download_steps(registry_job.dist, BUILD_ARTIFACT_IDS)
        + registry_job.upload_setup
        + registry_job.auth
        + _run_step("publish", {**registry_job.env, **token_env}, f"|\n{script}")
        + SET_UPLOADED
    )


def _check_steps(
    registry_job: RegistryJob, install: str, steps_block: str, event_unit: str | None
) -> str:
    records_events = registry_job.records_events and event_unit is not None
    gh_token = {"GH_TOKEN": GH_TOKEN} if records_events else {}
    options = '--registry "$REGISTRY" --version "$VERSION"'
    return (
        SETUP_STEPS.format(
            checkout_with=FULL_HISTORY if records_events else KEEPS_TOKEN, install=install
        )
        + _download_steps(registry_job.dist, BUILD_ARTIFACT_IDS)
        + _run_step(
            POST_DEPLOY_PHASE,
            {**registry_job.env, **gh_token},
            f"bake deploy {options} --tier {POST_DEPLOY_PHASE}",
        )
        + "\n"
        + _run_step("check-deploy", registry_job.env, f"bake check-deploy {options}")
        + f"{{% editable {steps_block} %}}\n{{% endeditable %}}\n"
    )


def _job_needs(deploy: DeployJob, registry_job: RegistryJob, *, versioned_cd: bool) -> list[str]:
    needs = [BUILD_JOB] if registry_job.dist else []
    # cd skips versioning with nothing to release, so a deploy that reads nothing needs it too
    # and the upload job of a split Registry reads no version
    reads_version = _job_version(deploy, registry_job) and not is_split(deploy, registry_job)
    if reads_version or (versioned_cd and not needs):
        needs.append(VERSIONING_JOB)
    needs += [PRE_RELEASE_JOB] if deploy.when else []
    return [CHECK_TRUST_JOB, *needs]


def _gates(
    deploy: DeployJob, registry_job: RegistryJob, after: list[str], *, versioned_cd: bool
) -> str:
    gates = _needs([*_job_needs(deploy, registry_job, versioned_cd=versioned_cd), *after])
    conditions = [NOT_A_MANUAL_RUN] if deploy.workflow == "ci" and not deploy.dry_run else []
    conditions += [WHEN_CONDITIONS[deploy.when]] if deploy.when else []
    gates += f"if: ${{{{ {' && '.join([*conditions, TRUSTED])} }}}}\n"
    return gates + (ALLOW_FAIL if deploy.allow_fail else "")


def _permissions(deploy: DeployJob, registry_job: RegistryJob, event_unit: str | None) -> str:
    grants = {
        scope: Grant(permission.access, (permission.why,))
        for scope, permission in registry_job.permissions.items()
        if not (deploy.dry_run and permission.access == "write")
    }
    if registry_job.records_events and event_unit is not None and not deploy.dry_run:
        held = grants.pop("contents", None)
        reasons = (*(held.reasons if held else ()), EVENTS_WHY)
        grants = {"contents": Grant("write", reasons), **grants}
        if "pull-requests" not in grants:
            grants["pull-requests"] = Grant("read", (PULL_REQUESTS_WHY,))
    return permissions_key(grants) or "permissions:\n    contents: read\n"


def _head(
    names: tuple[str, str],
    deploy: DeployJob,
    registry_job: RegistryJob,
    gates: str,
    event_unit: str | None,
) -> str:
    version = _job_version(deploy, registry_job)
    env = {"REGISTRY": deploy.registry} | ({"VERSION": version} if version else {})
    job, block = names
    return DEPLOY_HEAD.format(
        job=job,
        gates=gates,
        block=block,
        timeout=registry_job.timeout_minutes,
        keys=f"{_permissions(deploy, registry_job, event_unit)}env:\n{_env_lines(env, '    ')}",
    )


def _upload_job(
    deploy: DeployJob, registry_job: RegistryJob, gates: str, publisher: "Publisher"
) -> str:
    job, block = _job_names(deploy.registry)
    grants = {
        scope: Grant(permission.access, (permission.why,))
        for scope, permission in registry_job.permissions.items()
    }
    keys = (
        "# it may upload, so it runs no project code: no checkout, no install, no cache\n"
        f"environment: {deploy.registry}\n"
        f"{permissions_key(grants, checkout=False)}{UPLOAD_OUTPUTS}"
    )
    steps = f"steps:\n{indent(_upload_steps(registry_job, publisher))}"
    pinned = "".join(line for line, _ in pin_blocks(job, steps, set()))
    timeout = registry_job.timeout_minutes
    head = DEPLOY_HEAD.format(job=job, gates=gates, block=block, timeout=timeout, keys=keys)
    return head + pinned


def _check_head(deploy: DeployJob, registry_job: RegistryJob, event_unit: str | None) -> str:
    upload_job, _ = _job_names(deploy.registry)
    # not the upload job's result, which GitHub does not document under continue-on-error
    uploaded = f"!cancelled() && needs.{upload_job}.outputs.uploaded == 'true'"
    needs = _needs([CHECK_TRUST_JOB, BUILD_JOB, VERSIONING_JOB, upload_job])
    gates = f"{needs}if: ${{{{ {uploaded} && {TRUSTED} }}}}\n"
    gates += ALLOW_FAIL if deploy.allow_fail else ""
    no_upload = replace(registry_job, permissions={})
    return _head(_check_job(deploy.registry), deploy, no_upload, gates, event_unit)


def _caller(
    deploy: DeployJob, registry_job: RegistryJob, gates: str, event_unit: str | None
) -> str:
    version = _job_version(deploy, registry_job)
    return (
        f"name: {_job_names(deploy.registry)[0]}\n"
        f"{gates}"
        f"{_permissions(deploy, registry_job, event_unit)}"
        f"uses: $/{workflow_path(deploy.registry)}\n"
        + ("with:\n" if version or registry_job.dist or deploy.dry_run else "")
        + (f"    version: {version}\n" if version else "")
        + (f"    dist_artifact_ids: {BUILD_ARTIFACT_IDS}\n" if registry_job.dist else "")
        + ("    dry_run: true\n" if deploy.dry_run else "")
    )


def workflow_path(registry: str) -> str:
    return f".github/workflows/{_job_names(registry)[0]}.yml"


def deploy_workflow(
    registry: str,
    registry_job: RegistryJob,
    install_commands: list[str],
    *,
    event_unit: str | None = None,
) -> ManagedFile:
    job, block = _job_names(registry)
    version_format = _version_format(registry_job)
    inputs = (ARTIFACT_IDS_INPUT if registry_job.dist else "") + DRY_RUN_INPUT
    if version_format:
        inputs = VERSION_INPUT.format(format=version_format) + inputs
    env = {
        "REGISTRY": registry,
        **({"VERSION": "${{ inputs.version }}"} if version_format else {}),
        "DRY_RUN": "${{ inputs.dry_run && '--dry-run' || '' }}",
    }
    config = DeployStepsConfig(
        f"{block}_steps",
        dry_run_option=' ${DRY_RUN:+"$DRY_RUN"}',
        real_deploy_if="${{ !inputs.dry_run }}",
        event_unit=event_unit,
        artifact_ids="${{ inputs.dist_artifact_ids }}",
    )
    steps = deploy_steps(registry_job, install_step(install_commands), config)
    pinned = "".join(line for line, _ in pin_blocks(job, f"steps:\n{steps}", set()))
    text = (
        WORKFLOW_HEAD.format(
            job=job,
            block=block,
            timeout=registry_job.timeout_minutes,
            own_repo=OWN_REPO,
            inputs=indent(indent(indent(inputs))),
            env=indent(indent(indent(_env_lines(env)))),
        )
        + indent(indent(indent(pinned.split("\n", 1)[1])))
        + WORKFLOW_TAIL
    )
    return ManagedFile.from_text(text, package=__package__, name=f"{job}.yml")


def _inline_steps(
    deploy: DeployJob, registry_job: RegistryJob, install: str, block: str, event_unit: str | None
) -> str:
    if is_split(deploy, registry_job):
        return _check_steps(registry_job, install, block, event_unit)
    config = (
        DeployStepsConfig(block, " --dry-run", real_deploy_steps=False, event_unit=event_unit)
        if deploy.dry_run
        else DeployStepsConfig(block, event_unit=event_unit)
    )
    return deploy_steps(registry_job, install, config)


def _with_steps(
    registry_jobs: Mapping[str, RegistryJob],
    deploys: list[DeployJob],
    install: str,
    event_unit: str | None,
) -> dict[str, str]:
    # per inline Registry, its `steps:` key and text; a later job with the same list aliases it
    def steps_of(deploy: DeployJob, block: str) -> str:
        return _inline_steps(deploy, registry_jobs[deploy.registry], install, block, event_unit)

    lists: dict[str, list[DeployJob]] = {}
    for deploy in deploys:
        if not registry_jobs[deploy.registry].reusable:
            lists.setdefault(steps_of(deploy, STEPS_BLOCK), []).append(deploy)
    taken: set[str] = set()
    steps: dict[str, str] = {}
    for number, sharing in enumerate(lists.values(), 1):
        suffix = "" if number == 1 else f"-{number}"
        anchor = f"{STEPS_ANCHOR}{suffix}" if len(sharing) > 1 else ""
        text = steps_of(sharing[0], STEPS_BLOCK + suffix.replace("-", "_"))
        # later jobs alias these steps for one pin block each; an unaliased anchor fails lint
        key = f"steps: &{anchor}" if anchor else "steps:"
        pinned = "".join(line for line, _ in pin_blocks("deploy", f"{key}\n{indent(text)}", taken))
        steps[sharing[0].registry] = pinned
        for later in sharing[1:]:
            steps[later.registry] = f"steps: *{anchor}\n"
    return steps


def _reject_missing_versioning(
    workflow: DeployWorkflow,
    deploys: list[DeployJob],
    registry_jobs: Mapping[str, RegistryJob],
    *,
    build_always: bool,
) -> None:
    culprits = [
        f"_get_deploy_jobs(): {deploy}"
        for deploy in deploys
        if registry_jobs[deploy.registry].dist
        or _job_version(deploy, registry_jobs[deploy.registry])
    ]
    if build_always or culprits:
        raise ManagedContentError(
            f"{'ci_build' if build_always else culprits[0]}: {workflow} builds or passes a "
            f"version but declares no job {VERSIONING_JOB!r}, which computes it"
        )


def deploy_jobs(
    workflow: DeployWorkflow,
    deploys: list[DeployJob],
    declared: Collection[str],
    install_commands: list[str],
    registry_jobs: Mapping[str, RegistryJob],
    publishers: Mapping[str, "Publisher"],
    *,
    build_always: bool = False,
    event_unit: str | None = None,
) -> list[tuple[str, str]]:
    _reject_invalid_deploy_jobs(workflow, deploys, declared, registry_jobs)
    registry_jobs = _with_dry_runs(deploys, registry_jobs)
    downloading = downloading_dist(deploys, registry_jobs)
    if VERSIONING_JOB not in declared:
        _reject_missing_versioning(workflow, deploys, registry_jobs, build_always=build_always)
    # an always-on build runs whether or not a deploy job does; else only for a job that needs it
    gating = [] if build_always else downloading
    jobs = [(BUILD_JOB, _build_job(gating))] if build_always or downloading else []
    install = install_step(install_commands)
    steps = _with_steps(registry_jobs, deploys, install, event_unit)
    versioned_cd = workflow == "cd" and VERSIONING_JOB in declared
    last_jobs: dict[str, str] = {}
    for deploy in deploys:
        registry_job = registry_jobs[deploy.registry]
        after = [last_jobs[registry] for registry in deploy.after]
        gates = _gates(deploy, registry_job, after, versioned_cd=versioned_cd)
        names = _job_names(deploy.registry)
        if is_split(deploy, registry_job):
            publisher = publishers[deploy.registry]
            jobs.append((names[0], _upload_job(deploy, registry_job, gates, publisher)))
            names = _check_job(deploy.registry)
            text = _check_head(deploy, registry_job, event_unit) + steps[deploy.registry]
        elif registry_job.reusable:
            text = _caller(deploy, registry_job, gates, event_unit)
        else:
            text = _head(names, deploy, registry_job, gates, event_unit) + steps[deploy.registry]
        jobs.append((names[0], text))
        last_jobs[deploy.registry] = names[0]
    return jobs
