import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pytest

from tests.utils.startup_trace import REPO_ROOT, TracedRun, installed_command, run_traced

WALL_TIME_PROPERTY = "startup_wall_ms"
STARTUP_COMMANDS = frozenset({"bake", "bakefile", "bf"})

ubuntu_only = pytest.mark.skipif(
    sys.platform != "linux", reason="the full startup matrix runs on Ubuntu only"
)

STARTUP_BAKEFILE = """\
from bake import Bakebook, console


class StartupBakebook(Bakebook):
    greeting: str = "hi"


bakebook = StartupBakebook()


@bakebook.command()
def hello(name: str = "world"):
    console.echo(f"Hello {name}!")
"""


@dataclass(frozen=True)
class StartupSandbox:
    root: Path

    @property
    def uv_cache(self) -> Path:
        return self.root / "uv-cache"

    @property
    def config_dir(self) -> Path:
        return self.root / "config"

    @property
    def env(self) -> dict[str, str]:
        return {
            "UV_CACHE_DIR": str(self.uv_cache),
            "BAKE_CONFIG_DIR": str(self.config_dir),
            "XDG_CONFIG_HOME": str(self.config_dir),
            "NO_COLOR": "1",
        }

    def run(self, argv: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
        base = {
            k: v for k, v in os.environ.items() if not k.startswith("_BAKE_") and k != "VIRTUAL_ENV"
        }
        return subprocess.run(
            argv,
            cwd=cwd,
            env={**base, **self.env},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )


def build_project_level(sandbox: StartupSandbox, name: str) -> Path:
    project = sandbox.root / name
    project.mkdir()
    sandbox.run(["uv", "init", "--bare", "--no-workspace"], cwd=project)
    (project / "bakefile.py").write_text(STARTUP_BAKEFILE, encoding="utf-8")
    sandbox.run(["uv", "add", f"bakefile @ {REPO_ROOT.as_posix()}"], cwd=project)
    return project


class RunCell(Protocol):
    def __call__(self, argv: list[str], *, cwd: Path) -> TracedRun: ...


@pytest.fixture(scope="module")
def sandbox(tmp_path_factory: pytest.TempPathFactory) -> StartupSandbox:
    sandbox = StartupSandbox(tmp_path_factory.mktemp("startup"))
    sandbox.uv_cache.mkdir()
    sandbox.config_dir.mkdir()
    return sandbox


@pytest.fixture(autouse=True)
def sandbox_virtual_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # an active venv would steer uv python find away from the cell's own environment
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)


def _startup_wall_ms(run: TracedRun) -> float | None:
    starts = run.events("command_start")
    if not run.lines or not starts:
        return None
    return round((starts[-1]["time"] - run.lines[0]["time"]) * 1000, 1)


@pytest.fixture
def run_cell(sandbox: StartupSandbox, request: pytest.FixtureRequest) -> RunCell:
    def run_cell(argv: list[str], *, cwd: Path) -> TracedRun:
        command, *args = argv
        if command in STARTUP_COMMANDS:
            command = str(installed_command(command))
        run = run_traced([command, *args], cwd=cwd, env=sandbox.env)
        wall_ms = _startup_wall_ms(run)
        if wall_ms is not None:
            request.node.user_properties.append((WALL_TIME_PROPERTY, wall_ms))
        return run

    return run_cell


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    # printed for the job log, never asserted: wall time is too noisy to gate on
    rows = [
        (report.nodeid, value)
        for reports in terminalreporter.stats.values()
        for report in reports
        if getattr(report, "when", None) == "call"
        for key, value in getattr(report, "user_properties", ())
        if key == WALL_TIME_PROPERTY
    ]
    if not rows:
        return
    terminalreporter.section("startup wall time (first trace line to command start)")
    for nodeid, wall_ms in sorted(rows):
        terminalreporter.write_line(f"{wall_ms:>9.1f} ms  {nodeid}")


__all__ = [
    "RunCell",
    "StartupSandbox",
    "build_project_level",
    "pytest_terminal_summary",
    "run_cell",
    "sandbox",
    "sandbox_virtual_env",
    "ubuntu_only",
]
