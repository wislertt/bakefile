import re
from collections.abc import Mapping
from math import prod
from pathlib import Path
from typing import Any

from bakelib.managed_content import ManagedContentError

from .shared_ci import TEST, read_workflow

CODECOV_YML = ".codecov.yml"
CODECOV_ACTION = "codecov/codecov-action@"
# Codecov reads one file, so a second one would hide what the managed one says
OTHER_CONFIGS = tuple(
    f"{folder}{name}"
    for folder in ("", ".github/", "dev/")
    for name in ("codecov.yml", CODECOV_YML)
)
OWN_CODECOV_KEY = re.compile(r"^codecov *:", re.MULTILINE)
INPUT_LIST_OPEN = "${{ fromJson(inputs."
INPUT_LIST_CLOSE = ") }}"


def _cannot_count(axis: str, why: str) -> ManagedContentError:
    return ManagedContentError(
        f"{CODECOV_YML}: cannot count the coverage uploads, as {axis} in the matrix of "
        f"{TEST.path} {why}; give it a list, or keep your own count by calling `.detach()` on "
        f"the entry {CODECOV_YML!r} in `_get_managed_files()`"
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
    for key in ("include", "exclude"):
        if key in matrix:
            raise _cannot_count(f"{key!r}", "changes the runs one by one")
    axes = {axis: _axis_values(axis, value, inputs) for axis, value in matrix.items()}
    systems = axes.pop("os")
    # a project tested on macOS alone still waits for its runs
    waited = [name for name in systems if not str(name).startswith("macos")] or systems
    return len(waited) * prod(len(values) for values in axes.values())


def check_codecov_file(root: Path, blocks: Mapping[str, str], _text: str) -> None:
    if OWN_CODECOV_KEY.search(blocks["repo"]):
        raise ManagedContentError(
            "the key 'codecov' is written in the editable block 'repo' and by bake; move its keys "
            "to the editable block 'codecov_keys'"
        )
    for name in OTHER_CONFIGS:
        if name != CODECOV_YML and (root / name).is_file():
            raise ManagedContentError(
                f"Codecov reads one config, and the repo also has {name}; move its settings to "
                f"the editable block 'repo' of {CODECOV_YML} and delete it"
            )
