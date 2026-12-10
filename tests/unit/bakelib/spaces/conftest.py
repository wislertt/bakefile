import pytest

from tests.utils.runs import Run, record_runs


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[Run]:
    return record_runs(monkeypatch)
