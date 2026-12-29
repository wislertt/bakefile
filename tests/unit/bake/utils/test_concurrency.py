import os
from pathlib import Path

import pytest

from bake.utils import _concurrency
from bake.utils._concurrency import auto_concurrency, considerate_concurrency
from bake.utils.constants import ENV__BAKE_CONCURRENCY_BUDGET


@pytest.fixture(autouse=True)
def no_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ENV__BAKE_CONCURRENCY_BUDGET, raising=False)
    monkeypatch.setattr(_concurrency, "CPU_QUOTA_FILE", tmp_path / "cpu.max")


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


@pytest.mark.parametrize(("budget", "expected"), [("1", 1), ("3", 2), ("8", 4), ("40", 8)])
def test_it_stays_within_the_share_that_foreach_gave(
    budget: str, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    _machine(monkeypatch, 16, 0.0)
    monkeypatch.setenv(ENV__BAKE_CONCURRENCY_BUDGET, budget)

    assert considerate_concurrency() == expected


@pytest.mark.parametrize(
    ("quota", "expected"),
    [("50000 100000", 1), ("200000 100000", 2), ("800000 100000", 4), ("max 100000", 32)],
)
def test_it_stays_within_the_cpus_of_a_limited_container(
    quota: str, expected: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _machine(monkeypatch, 64, 0.0)
    (tmp_path / "cpu.max").write_text(f"{quota}\n")

    assert considerate_concurrency() == expected


def test_an_older_python_counts_only_the_cpus_it_may_use(monkeypatch: pytest.MonkeyPatch) -> None:
    _machine(monkeypatch, 64, 0.0)
    monkeypatch.delattr(os, "process_cpu_count")
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: {0, 1, 2}, raising=False)
    assert auto_concurrency() == 3

    monkeypatch.delattr(os, "sched_getaffinity")
    assert auto_concurrency() == 64
