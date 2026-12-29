import os

import pytest

from bake.utils._concurrency import considerate_concurrency
from bake.utils.constants import ENV__BAKE_CONCURRENCY_BUDGET


@pytest.fixture(autouse=True)
def no_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV__BAKE_CONCURRENCY_BUDGET, raising=False)


def _machine(monkeypatch: pytest.MonkeyPatch, cpus: int, load: float) -> None:
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    monkeypatch.setattr(os, "process_cpu_count", lambda: cpus, raising=False)
    monkeypatch.setattr(os, "getloadavg", lambda: (load, 0.0, 0.0), raising=False)


@pytest.mark.parametrize(
    ("cpus", "load", "expected"),
    [
        (1, 0.0, 1),
        (2, 0.0, 2),
        (4, 0.0, 2),
        (8, 1.0, 4),
        (8, 4.5, 3),
        (8, 30.0, 2),
        (32, 2.0, 16),
        (32, 25.0, 7),
    ],
)
def test_it_takes_the_free_cpus_up_to_half_of_all(
    cpus: int, load: float, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    _machine(monkeypatch, cpus, load)

    assert considerate_concurrency() == expected


def test_it_takes_two_where_the_load_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    def unknown() -> tuple[float, float, float]:
        raise OSError

    _machine(monkeypatch, 16, 0.0)
    monkeypatch.setattr(os, "getloadavg", unknown)
    assert considerate_concurrency() == 2

    monkeypatch.delattr(os, "getloadavg")
    assert considerate_concurrency() == 2


@pytest.mark.parametrize(("budget", "expected"), [("1", 1), ("3", 2), ("8", 4)])
def test_it_stays_within_the_share_that_foreach_gave(
    budget: str, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    _machine(monkeypatch, 16, 0.0)
    monkeypatch.setenv(ENV__BAKE_CONCURRENCY_BUDGET, budget)

    assert considerate_concurrency() == expected
