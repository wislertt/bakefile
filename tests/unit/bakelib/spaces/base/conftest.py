from pathlib import Path

import pytest

from tests.utils.stepped import PlatformSpace


@pytest.fixture
def platform_space() -> PlatformSpace:
    PlatformSpace.seen = []
    return PlatformSpace()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    return repo


@pytest.fixture
def sub(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    sub = repo / "services" / "api"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    return sub
