from collections.abc import Mapping
from math import prod
from pathlib import Path
from typing import Any

from bakelib.managed_content import ManagedContentError

from .shared_ci import TEST, read_workflow

CODECOV_YML = ".codecov.yml"
CODECOV_COUNT = "codecov_after_n_builds"
CODECOV_ACTION = "codecov/codecov-action@"
# every path where Codecov looks for its one config
CONFIG_PATHS = tuple(
    f"{folder}{dot}codecov.{suffix}"
    for folder in ("", ".github/", "dev/")
    for dot in ("", ".")
    for suffix in ("yml", "yaml")
)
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
    waited = [name for name in systems if "macos" not in str(name).lower()] or systems
    return len(waited) * prod(len(values) for values in axes.values())


def check_one_config(root: Path, _blocks: Mapping[str, str], _text: str) -> None:
    for path in CONFIG_PATHS:
        if path != CODECOV_YML and (root / path).is_file():
            raise ManagedContentError(
                f"Codecov reads one config, and the repo has its own Codecov config {path}; copy "
                f"its settings, delete it and sync again, then put them in the editable block "
                f"'repo' of {CODECOV_YML}"
            )
