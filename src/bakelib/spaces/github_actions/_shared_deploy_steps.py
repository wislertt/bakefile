import re

from bakelib.managed_content import ManagedFile, template_blocks

from ._job_text import pin_blocks

# TODO(2027-07-01): drop this module once every repo synced past  # NOSONAR a dated reminder
# bakefile 0.0.162, whose deploy jobs shared steps, in blocks numbered by job order
JOB_KEY = re.compile(r"^ {4}(?=\S)", re.MULTILINE)
REGISTRY_ENV = re.compile(r"^ {12}REGISTRY: (\S+)$", re.MULTILINE)
STEPS = re.compile(r"^ {8}steps:(?: ([&*])(deploy-steps\S*))?\n", re.MULTILINE)
# a repo's own steps follow it, and their actions have no block
LAST_STEP = re.compile(r"run: bake (?:check-deploy\b.*|deploy\b.* --dry-run)\n")


def _shared_lists(text: str) -> list[tuple[str, list[str]]]:
    anchored: dict[str, list[str]] = {}
    lists: list[tuple[str, list[str]]] = []
    for job in JOB_KEY.split(text):
        registry, key = REGISTRY_ENV.search(job), STEPS.search(job)
        if registry is None or key is None:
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


def move_shared_steps(managed_file: ManagedFile, written: str) -> ManagedFile:
    blocks = set(template_blocks(managed_file.read_template()))
    taken: set[str] = set()
    for number, (steps, registries) in enumerate(_shared_lists(written), 1):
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
