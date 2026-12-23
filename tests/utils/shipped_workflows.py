import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOTS = (
    REPO_ROOT / "tests/unit/bakelib/managed_content/expected/bakelib/spaces/github_actions/managed"
)
OWN_WORKFLOWS = REPO_ROOT / ".github/workflows"
LOCAL_WORKFLOW = re.compile(r"^[.$]/\.github/workflows/(?P<name>[^/@]+)$")


def workflow_name(key: str) -> str:
    return Path(key).name.removesuffix(".expected").split("@", 1)[0]


def triggers_of(workflow: dict) -> set[str]:
    # PyYAML reads the key `on` as True
    triggers = workflow.get("on", workflow.get(True)) or {}
    return {triggers} if isinstance(triggers, str) else set(triggers)


# the depth before each character, outside string literals; None inside one
def _depths(condition: str) -> list[int | None]:
    depths, depth, quoted = [], 0, False
    for char in condition:
        quoted ^= char == "'"
        depths.append(None if quoted or char == "'" else depth)
        depth += {"(": 1, ")": -1}.get(char, 0) if not quoted else 0
    return depths


def top_level_split(condition: str, operator: str) -> list[str]:
    depths = _depths(condition)
    cuts = [
        index
        for index in range(len(condition))
        if depths[index] == 0 and condition.startswith(operator, index)
    ]
    starts = [0, *(cut + len(operator) for cut in cuts)]
    return [condition[a:b].strip() for a, b in zip(starts, [*cuts, len(condition)], strict=True)]


def unwrap(condition: str) -> str:
    condition = condition.strip()
    # outer parentheses wrap the whole condition when the depth never drops back to 0 inside
    while condition.startswith("(") and condition.endswith(")") and 0 not in _depths(condition)[1:]:
        condition = condition[1:-1].strip()
    return condition


def _load(paths: list[Path]) -> dict[str, dict]:
    loaded = {
        path.relative_to(REPO_ROOT).as_posix(): yaml.safe_load(path.read_text()) for path in paths
    }
    return {key: workflow for key, workflow in loaded.items() if "jobs" in workflow}


def shipped_workflows() -> dict[str, dict]:
    snapshots = [
        path
        for path in SNAPSHOTS.glob("*.yml*.expected")
        if not path.name.endswith(".blocks.expected")
    ]
    return _load([*snapshots, *OWN_WORKFLOWS.glob("*.yml")])
