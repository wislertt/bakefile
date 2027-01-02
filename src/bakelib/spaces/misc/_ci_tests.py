from bake.utils.exceptions import BakebookError
from bakelib.spaces.base import BaseSpace


def check_ci_tests_are_written(bakebook: BaseSpace, space: type[BaseSpace]) -> None:
    if bakebook._writes_ci_tests():
        return
    name = space.__name__
    raise BakebookError(
        f"{type(bakebook).__qualname__}: `{name}` adds its step to the test workflow bake writes, "
        f"and no Space here writes one: list `ZervFlowGitHubActionsSpace` with a `zerv_flow` that "
        f"has bakelib's test.yml, such as `ZERV_FLOW`, or remove `{name}`"
    )
