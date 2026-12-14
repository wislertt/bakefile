import subprocess
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bakelib.spaces.lib import registry
from bakelib.spaces.lib.registry import RegistryRelease


class FakeRegistry:
    def __init__(self) -> None:
        self.releases: dict[tuple[str, str, str], RegistryRelease] = {}
        self.asked: list[tuple[str, str, str]] = []
        self.stale_lookups = 0
        self.slept: list[float] = []

    def lookup(self, name: str, package: str, version: str) -> RegistryRelease | None:
        self.asked.append((name, package, version))
        if self.stale_lookups:
            self.stale_lookups -= 1
            return None
        return self.releases.get((name, package, version))


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeRegistry:
    fake = FakeRegistry()
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)
    monkeypatch.setattr(registry, "_sleep", fake.slept.append)

    def run(self: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self, kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="demo 0.1.0", stderr="")

    monkeypatch.setattr(Context, "run", run)
    monkeypatch.chdir(tmp_path)
    return fake
