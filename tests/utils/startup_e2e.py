import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pytest

from _bake_launcher.target_python import record_synced_lock
from tests.utils.startup_trace import (
    CHILD_ENCODING,
    REPO_ROOT,
    TRACE_ENV,
    TracedRun,
    installed_command,
    read_trace,
    run_traced,
)

WALL_TIME_PROPERTY = "startup_wall_ms"
STARTUP_COMMANDS = frozenset({"bake", "bakefile", "bf"})
RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")

FULL_MATRIX_ENV = "STARTUP_E2E_FULL"

ubuntu_only = pytest.mark.skipif(
    sys.platform != "linux" and not os.environ.get(FULL_MATRIX_ENV),
    reason=f"the full startup matrix runs on Ubuntu only (set {FULL_MATRIX_ENV}=1 to run it here)",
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

NESTED_BAKE_ENV = "STARTUP_NESTED_BAKE"

# the startup matrix's bakefile: failing and crashing tasks, a task that logs, a task to
# interrupt, and a nested bake two ways
MATRIX_BAKEFILE = (
    STARTUP_BAKEFILE
    + f"""

import os
import subprocess
import time

from bake import Context


@bakebook.command()
def fail(code: int = 3):
    console.echo("failing on purpose")
    raise SystemExit(code)


@bakebook.command()
def crash():
    raise RuntimeError("crashing on purpose")


@bakebook.command()
def log_lines():
    import logging

    from loguru import logger

    logging.getLogger("app.tasks").warning("stdlib warning line")
    logger.info("loguru info line")


@bakebook.command()
def sleepy():
    print("sleepy is ready", flush=True)
    time.sleep(60)


@bakebook.command()
def nested(ctx: Context, raw: bool = False):
    bake = os.environ["{NESTED_BAKE_ENV}"]
    if raw:
        # inherits this process's environment as is, so a leaked marker would reach it
        subprocess.run([bake, "hello", "--name", "nested"], check=True)
    else:
        # ctx.run drops inherited _BAKE_* variables, so the trace file is passed on by hand
        trace = {{"{TRACE_ENV}": os.environ["{TRACE_ENV}"]}}
        ctx.run([bake, "hello", "--name", "nested"], env=trace)
"""
)


@dataclass(frozen=True)
class StartupSandbox:
    root: Path

    @classmethod
    def create(cls, root: Path) -> "StartupSandbox":
        sandbox = cls(root)
        sandbox.uv_cache.mkdir(parents=True)
        sandbox.config_dir.mkdir()
        return sandbox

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
    extras: tuple[str, ...] = (),
) -> Path:
    project = sandbox.root / name
    project.mkdir()
    sandbox.run(["uv", "init", "--bare", "--no-workspace"], cwd=project)
    (project / "bakefile.py").write_text(bakefile, encoding="utf-8")
    package = f"bakefile[{','.join(extras)}]" if extras else "bakefile"
    sandbox.run(["uv", "add", f"{package} @ {requirement.as_posix()}"], cwd=project)
    return project


def build_inline(
    sandbox: StartupSandbox, folder: Path, *, bakefile: str = STARTUP_BAKEFILE, sync: bool = True
) -> Path:
    # a Bakefile-level bakefile.py; sync=False leaves it fresh, with no lock and no environment
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "bakefile.py"
    path.write_text(bakefile, encoding="utf-8")
    sandbox.run(
        ["uv", "add", "--script", "bakefile.py", f"bakefile @ {REPO_ROOT.as_posix()}"], cwd=folder
    )
    if sync:
        sandbox.run(["uv", "sync", "--script", "bakefile.py"], cwd=folder)
        sandbox.run(["uv", "lock", "--script", "bakefile.py"], cwd=folder)
        # as bake's own sync leaves it, so the first cell finds an environment that matches its lock
        found = sandbox.run(["uv", "python", "find", "--script", "bakefile.py"], cwd=folder)
        record_synced_lock(Path(found.stdout.strip()), path)
    return path


def venv_command(project: Path, name: str) -> str:
    # the wrapper the project's own venv has, where bake needs no re-invocation
    if sys.platform == "win32":
        return str(project / ".venv" / "Scripts" / f"{name}.exe")
    return str(project / ".venv" / "bin" / name)


def script_envs(sandbox: StartupSandbox) -> list[Path]:
    return sorted(sandbox.uv_cache.glob("environments-v*/bakefile-*"))


def script_env_of(sandbox: StartupSandbox, bakefile: Path) -> Path:
    found = sandbox.run(["uv", "python", "find", "--script", bakefile.name], cwd=bakefile.parent)
    # <env>/bin/python on POSIX, <env>/Scripts/python.exe on Windows
    return Path(found.stdout.strip()).parents[1]


def echoed(command: str) -> str:
    # the line bake prints when it starts a command; the finished line repeats the command
    return f"\N{HEAVY RIGHT-POINTING ANGLE QUOTATION MARK ORNAMENT} {command}"


MANY_SCRIPT_ENVS_WARNING = "bakefile-* script environments. Run `uv cache prune`"


def many_script_envs(sandbox: StartupSandbox) -> dict[str, str]:
    # one stand-in folder plus a limit at the count: the cell's env, since the root conftest sets 0
    (sandbox.uv_cache / "environments-v2" / "bakefile-standin").mkdir(parents=True, exist_ok=True)
    return {"BAKE_SCRIPT_ENV_WARN_LIMIT": str(len(script_envs(sandbox)))}


def site_packages(env: Path) -> Path:
    # POSIX: <env>/lib/python3.X/site-packages; Windows: <env>/Lib/site-packages
    return next(
        candidate
        for pattern in ("lib/python*/site-packages", "Lib/site-packages")
        for candidate in env.glob(pattern)
    )


def gut(env: Path) -> None:
    packages = site_packages(env)
    packages.rename(packages.with_name("site-packages.gutted"))


def drop_package(env: Path, package: str) -> None:
    # the dist-info goes too, or a plain uv sync trusts it and reinstalls nothing
    packages = site_packages(env)
    shutil.rmtree(packages / package)
    for dist_info in packages.glob(f"{package}-*.dist-info"):
        shutil.rmtree(dist_info)


def release_versions() -> list[str]:
    # release tags this checkout descends from, newest first, so the release flow keeps them current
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
    return [".".join(map(str, release)) for release in sorted(releases, reverse=True)]


def _pypi_files(version: str) -> list[dict] | None:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/bakefile/{version}/json") as response:
            return json.load(response)["urls"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def download_last_release_wheel(folder: Path) -> Path:
    # semantic-release pushes the tag before publishing, so the newest tag can be missing on PyPI
    for version in release_versions():
        if (files := _pypi_files(version)) is not None:
            return download_release_wheel(files, folder)
    pytest.fail("no vX.Y.Z tag reachable from HEAD is on PyPI")


def download_release_wheel(files: list[dict], folder: Path) -> Path:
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


def wheel_version(wheel: Path) -> str:
    # wheel file names are <name>-<version>-<tags>.whl
    return wheel.name.split("-")[1]


def build_release_wrappers(sandbox: StartupSandbox, wheel: Path) -> Path:
    venv = sandbox.root / "release-tool"
    sandbox.run(["uv", "venv", str(venv)], cwd=sandbox.root)
    sandbox.run(["uv", "pip", "install", "--python", str(venv), str(wheel)], cwd=sandbox.root)
    return venv / ("Scripts" if sys.platform == "win32" else "bin")


class RunCell(Protocol):
    def __call__(
        self,
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        sandbox: StartupSandbox | None = None,
    ) -> TracedRun: ...


@pytest.fixture(scope="module")
def sandbox(tmp_path_factory: pytest.TempPathFactory) -> StartupSandbox:
    return StartupSandbox.create(tmp_path_factory.mktemp("startup"))


@pytest.fixture
def own_sandbox(tmp_path: Path) -> StartupSandbox:
    # a cell that changes its environment builds it here, never in the module's shared sandbox
    return StartupSandbox.create(tmp_path / "sandbox")


@pytest.fixture(scope="session")
def last_release_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # the parent of the base temp is shared by every xdist worker, so the run downloads it once
    folder = tmp_path_factory.getbasetemp().parent / "last-release"
    folder.mkdir(exist_ok=True)
    return download_last_release_wheel(folder)


@pytest.fixture(autouse=True)
def sandbox_virtual_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # an active venv would steer uv python find away from the cell's own environment
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)


def _startup_wall_ms(run: TracedRun) -> float | None:
    starts = run.events("command_start")
    # a release first process older than the launcher trace writes none, so lines would start late
    if not run.lines or not starts or run.lines[0]["role"] != "first":
        return None
    return round((starts[-1]["time"] - run.lines[0]["time"]) * 1000, 1)


def _command(argv: list[str]) -> list[str]:
    command, *args = argv
    if command in STARTUP_COMMANDS:
        command = str(installed_command(command))
    return [command, *args]


@pytest.fixture
def run_cell(sandbox: StartupSandbox, request: pytest.FixtureRequest) -> RunCell:
    module_sandbox = sandbox

    def run_cell(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        sandbox: StartupSandbox | None = None,
    ) -> TracedRun:
        cell_env = {**(sandbox or module_sandbox).env, **(env or {})}
        run = run_traced(_command(argv), cwd=cwd, env=cell_env)
        wall_ms = _startup_wall_ms(run)
        if wall_ms is not None:
            request.node.user_properties.append((WALL_TIME_PROPERTY, wall_ms))
        return run

    return run_cell


def interrupt_cell(
    argv: list[str], *, cwd: Path, sandbox: StartupSandbox, ready: str, timeout: float = 120
) -> TracedRun:
    # Ctrl+C in a terminal signals the whole foreground process group, so signal the group
    base = {k: v for k, v in os.environ.items() if not k.startswith("_BAKE_")}
    with tempfile.TemporaryDirectory() as tmp:
        trace_file = Path(tmp) / "trace.jsonl"
        process = subprocess.Popen(
            _command(argv),
            cwd=cwd,
            env={**base, **sandbox.env, TRACE_ENV: str(trace_file)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding=CHILD_ENCODING,
            start_new_session=True,
        )
        assert process.stdout is not None
        seen: list[str] = []
        try:
            while line := process.stdout.readline():
                seen.append(line)
                if ready in line:
                    break
            assert any(ready in line for line in seen), f"never saw {ready!r}: {seen}"
            os.killpg(process.pid, signal.SIGINT)
            stdout, stderr = process.communicate(timeout=timeout)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        result = subprocess.CompletedProcess(
            process.args, process.returncode, "".join(seen) + stdout, stderr
        )
        return TracedRun(result=result, lines=read_trace(trace_file))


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
    "MANY_SCRIPT_ENVS_WARNING",
    "MATRIX_BAKEFILE",
    "NESTED_BAKE_ENV",
    "RunCell",
    "StartupSandbox",
    "build_inline",
    "build_project_level",
    "build_release_wrappers",
    "download_last_release_wheel",
    "download_release_wheel",
    "drop_package",
    "echoed",
    "gut",
    "interrupt_cell",
    "last_release_wheel",
    "many_script_envs",
    "own_sandbox",
    "pytest_terminal_summary",
    "release_versions",
    "run_cell",
    "sandbox",
    "sandbox_virtual_env",
    "script_env_of",
    "script_envs",
    "site_packages",
    "ubuntu_only",
    "venv_command",
    "wheel_version",
]
