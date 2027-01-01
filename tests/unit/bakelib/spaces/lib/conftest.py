import subprocess
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bakelib.spaces.lib import registry
from bakelib.spaces.lib.registry import RegistryRelease
from tests.utils.cargo import write_packed_crate
from tests.utils.misc import write_pyproject


class FakeRegistry:
    def __init__(self) -> None:
        self.releases: dict[tuple[str, str, str], RegistryRelease] = {}
        self.asked: list[tuple[str, str, str]] = []
        self.stale_lookups = 0
        self.slept: list[float] = []
        self.complete_after_lookups = 0
        self.complete_release: RegistryRelease | None = None
        self.stale: dict[str, int] = {}
        self.failures: dict[str, int] = {}
        self.failure: OSError = ConnectionResetError("connection reset")

    def lookup(self, name: str, package: str, version: str) -> RegistryRelease | None:
        self.asked.append((name, package, version))
        if self.failures.get(package):
            self.failures[package] -= 1
            raise self.failure
        if self.stale.get(package):
            self.stale[package] -= 1
            return None
        if self.stale_lookups:
            self.stale_lookups -= 1
            return None
        if self.complete_release is not None and len(self.asked) > self.complete_after_lookups:
            return self.complete_release
        return self.releases.get((name, package, version))


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeRegistry:
    fake = FakeRegistry()
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)
    monkeypatch.setattr(registry, "_sleep", fake.slept.append)

    def run(self: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self, kwargs
        if str(cmd).startswith("cargo package --no-verify"):
            write_packed_crate()
        return subprocess.CompletedProcess(cmd, 0, stdout="demo 0.1.0", stderr="")

    monkeypatch.setattr(Context, "run", run)
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    return fake
