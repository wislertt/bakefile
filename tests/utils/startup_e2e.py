import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pytest

from tests.utils.startup_trace import REPO_ROOT, TracedRun, installed_command, run_traced

WALL_TIME_PROPERTY = "startup_wall_ms"
STARTUP_COMMANDS = frozenset({"bake", "bakefile", "bf"})
RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")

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


def build_project_level(
    sandbox: StartupSandbox,
    name: str,
    *,
    bakefile: str = STARTUP_BAKEFILE,
    requirement: Path = REPO_ROOT,
) -> Path:
    project = sandbox.root / name
    project.mkdir()
    sandbox.run(["uv", "init", "--bare", "--no-workspace"], cwd=project)
    (project / "bakefile.py").write_text(bakefile, encoding="utf-8")
    sandbox.run(["uv", "add", f"bakefile @ {requirement.as_posix()}"], cwd=project)
    return project


def last_release() -> str:
    # the newest final release tag this checkout descends from, so the release flow keeps it current
    tags = subprocess.run(
        ["git", "tag", "--merged", "HEAD", "--list", "v*"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    releases = [tuple(map(int, m.groups())) for t in tags if (m := RELEASE_TAG.fullmatch(t))]
    if not releases:
        pytest.fail("no vX.Y.Z tag reachable from HEAD: fetch tags (git fetch --tags)")
    return ".".join(map(str, max(releases)))


def download_release_wheel(version: str, folder: Path) -> Path:
    with urllib.request.urlopen(f"https://pypi.org/pypi/bakefile/{version}/json") as response:
        files = json.load(response)["urls"]
    wheel = next(f for f in files if f["packagetype"] == "bdist_wheel")
    target = folder / wheel["filename"]
    if target.exists():
        return target
    with urllib.request.urlopen(wheel["url"]) as response:
        content = response.read()
    assert hashlib.sha256(content).hexdigest() == wheel["digests"]["sha256"]
    partial = folder / f"{wheel['filename']}.{os.getpid()}.part"
    partial.write_bytes(content)
    # atomic, so an xdist worker never installs a half-written wheel
    partial.replace(target)
    return target


def build_release_wrappers(sandbox: StartupSandbox, wheel: Path) -> Path:
    venv = sandbox.root / "release-tool"
    sandbox.run(["uv", "venv", str(venv)], cwd=sandbox.root)
    sandbox.run(["uv", "pip", "install", "--python", str(venv), str(wheel)], cwd=sandbox.root)
    return venv / ("Scripts" if sys.platform == "win32" else "bin")


class RunCell(Protocol):
    def __call__(self, argv: list[str], *, cwd: Path) -> TracedRun: ...


@pytest.fixture(scope="module")
def sandbox(tmp_path_factory: pytest.TempPathFactory) -> StartupSandbox:
    sandbox = StartupSandbox(tmp_path_factory.mktemp("startup"))
    sandbox.uv_cache.mkdir()
    sandbox.config_dir.mkdir()
    return sandbox


@pytest.fixture(scope="session")
def last_release_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # the parent of the base temp is shared by every xdist worker, so the run downloads it once
    folder = tmp_path_factory.getbasetemp().parent / "last-release"
    folder.mkdir(exist_ok=True)
    return download_release_wheel(last_release(), folder)


@pytest.fixture(autouse=True)
def sandbox_virtual_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # an active venv would steer uv python find away from the cell's own environment
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)


def _startup_wall_ms(run: TracedRun) -> float | None:
    starts = run.events("command_start")
    # a release first process writes no trace, so the lines would start late
    if not run.lines or not starts or run.lines[0]["role"] != "first":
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
    "build_release_wrappers",
    "download_release_wheel",
    "last_release",
    "last_release_wheel",
    "pytest_terminal_summary",
    "run_cell",
    "sandbox",
    "sandbox_virtual_env",
    "ubuntu_only",
]
