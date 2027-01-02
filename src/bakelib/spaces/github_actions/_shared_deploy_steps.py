import re
from collections.abc import Collection

from bakelib.managed_content import ManagedContentError, ManagedFile, template_blocks

from ._job_text import pin_blocks

# TODO(2027-07-01): drop this module once every repo synced past  # NOSONAR a dated reminder
# bakefile 0.0.163, whose deploy jobs shared steps, in blocks numbered by job order
JOB_KEY = re.compile(r"^ {4}(?=\S)", re.MULTILINE)
REGISTRY_ENV = re.compile(r"^ {12}REGISTRY: (\S+)$", re.MULTILINE)
STEPS = re.compile(r"^ {8}steps:(?: ([&*])(deploy-steps\S*))?\n", re.MULTILINE)
# a repo's own steps follow it, and their actions have no block
LAST_STEP = re.compile(r"run: bake (?:check-deploy\b.*|deploy\b.* --dry-run)\n")
SHARED_ANCHOR = re.compile(r"deploy-steps(?:-\d+)?")


def _shared_lists(text: str, own_jobs: Collection[str]) -> list[tuple[str, list[str]]]:
    anchored: dict[str, list[str]] = {}
    lists: list[tuple[str, list[str]]] = []
    for job in JOB_KEY.split(text):
        name = job.partition(":")[0]
        registry, key = REGISTRY_ENV.search(job), STEPS.search(job)
        if registry is None or key is None or name in own_jobs:
            continue
        if name not in (f"deploy-{registry[1]}", f"check-deploy-{registry[1]}"):
            continue
        sign, anchor = key.groups()
        if sign == "*":
            anchored.get(anchor, []).append(registry[1])
        elif last := LAST_STEP.search(job, key.end()):
            registries = [registry[1]]
            lists.append((job[key.end() : last.end()], registries))
            if anchor:
                anchored[anchor] = registries
    return lists


def _pins(job: str, steps: str, taken: set[str]) -> list[str]:
    return [block for _, block in pin_blocks(job, f"steps:\n{steps}", taken) if block]


def move_shared_steps(
    managed_file: ManagedFile, written: str, own_jobs: Collection[str]
) -> ManagedFile:
    blocks = set(template_blocks(managed_file.read_template()))
    taken: set[str] = set()
    for number, (steps, registries) in enumerate(_shared_lists(written, own_jobs), 1):
        old = ["deploy_steps" if number == 1 else f"deploy_steps_{number}"]
        old += _pins("deploy", steps, taken)
        for registry in registries:
            job = f"deploy-{registry}"
            if f"check_{job}_steps".replace("-", "_") in blocks:
                job = f"check-{job}"
            new = [f"{job}_steps".replace("-", "_"), *_pins(job, steps, set())]
            for old_name, new_name in zip(old, new, strict=True):
                if new_name in blocks:
                    managed_file = managed_file.move_block(old_name, into=new_name)
    return managed_file


def _undefined_shared_alias(text: str) -> tuple[str, int] | None:
    import yaml

    anchors: set[str] = set()
    for token in yaml.scan(text):
        if isinstance(token, yaml.AnchorToken):
            anchors.add(token.value)
        elif (
            isinstance(token, yaml.AliasToken)
            and token.value not in anchors
            and SHARED_ANCHOR.fullmatch(token.value)
        ):
            return token.value, token.start_mark.index
    return None


def check_shared_alias(workflow_name: str, text: str) -> None:
    if "*deploy-steps" not in text:
        return
    import yaml

    try:
        alias = _undefined_shared_alias(text)
    except yaml.YAMLError as e:
        raise ManagedContentError(
            f"zerv flow {workflow_name}: no valid YAML, so look at its editable blocks: {e}"
        ) from e
    if alias is None:
        return
    anchor, start = alias
    job = JOB_KEY.split(text[:start])[-1].partition(":")[0]
    raise ManagedContentError(
        f"zerv flow {workflow_name}: job {job!r} has the alias `*{anchor}`, whose anchor bake "
        f"no longer writes; with the previous bakefile, copy the steps under `&{anchor}` of "
        f"{workflow_name}.yml in place of the alias and run `bake mc lock`, then sync with "
        f"this one"
    )
