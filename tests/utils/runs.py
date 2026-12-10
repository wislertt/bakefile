import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from bake import Context


@dataclass(frozen=True)
class Run:
    cmd: str
    cwd: str | None = None


def record_runs(monkeypatch: pytest.MonkeyPatch, stdout: str = "") -> list[Run]:
    recorded: list[Run] = []

    def record(self: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self
        text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
        cwd = kwargs.get("cwd")
        recorded.append(Run(text, None if cwd is None else Path(cwd).as_posix()))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(Context, "run", record)
    return recorded
