import pytest

from bake.utils.settings import bake_settings


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    # a CI host sets CI, which makes a Space with no CI context refuse to record
    monkeypatch.setattr(bake_settings, "ci", False)
