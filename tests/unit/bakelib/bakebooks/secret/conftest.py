import pytest

from tests.utils.fake_fnox import FakeFnox


# autouse, so that no secret test runs the real fnox
@pytest.fixture(autouse=True)
def fnox(monkeypatch: pytest.MonkeyPatch) -> FakeFnox:
    fake = FakeFnox()
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake
