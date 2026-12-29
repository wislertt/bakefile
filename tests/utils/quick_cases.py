from collections.abc import Hashable, Iterable
from collections.abc import Set as AbstractSet

import pytest


def mark_slow_except(
    quick: AbstractSet[Hashable], cases: Iterable[tuple[Hashable, pytest.ParameterSet]]
) -> list[pytest.ParameterSet]:
    named = list(cases)
    if unknown := quick - {name for name, _ in named}:
        raise ValueError(f"no case is named {sorted(map(repr, unknown))}")
    return [
        case
        if name in quick
        else pytest.param(*case.values, id=case.id, marks=[*case.marks, pytest.mark.slow])
        for name, case in named
    ]
