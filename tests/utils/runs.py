import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from bake import Context
from bake.ui.run import CapturedProcess


@dataclass(frozen=True)
class Run:
    cmd: str
    cwd: str | None = None
    env: Mapping[str, str | None] | None = field(default=None, compare=False)


def record_runs(monkeypatch: pytest.MonkeyPatch, stdout: str = "") -> list[Run]:
    recorded: list[Run] = []

    def record(self: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self
        text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
        cwd = kwargs.get("cwd")
        path = None if cwd is None else Path(cwd).as_posix()
        recorded.append(Run(text, path, env=kwargs.get("env")))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(Context, "run", record)
    return recorded


def passing_tools(ctx: Context) -> Any:
    passed = subprocess.CompletedProcess(args="", returncode=0, stdout="", stderr="")
    return patch.object(ctx, "run", return_value=passed)


def captured(args: Any, code: int = 0, stdout: str = "", stderr: str = "") -> CapturedProcess:
    raw = (stdout.encode(errors="surrogateescape"), stderr.encode(errors="surrogateescape"))
    return CapturedProcess(args, code, (stdout, stderr), raw)
