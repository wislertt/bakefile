import json
import locale
import os
import subprocess
import sys
import sysconfig
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACE_ENV = "_BAKE_STARTUP_TRACE"
# turns PEP 810 lazy imports off on 3.15+, so a budget checks the hand-written cuts 3.11 to 3.14 get
EAGER_IMPORTS = {"PYTHON_LAZY_IMPORTS": "normal"}
LAZY_IMPORTS = sys.version_info >= (3, 15)
needs_lazy_imports = pytest.mark.skipif(
    not LAZY_IMPORTS, reason="PEP 810 lazy imports need Python 3.15"
)
# uv would pick an active venv over the project's own .venv
NO_ACTIVE_VENV = {"VIRTUAL_ENV": ""}
# a child Python writes to a pipe in this encoding: the ANSI code page on Windows before 3.15
CHILD_ENCODING = os.environ.get("PYTHONIOENCODING", "").partition(":")[0] or (
    locale.getpreferredencoding(False)
)


def installed_command(name: str) -> Path:
    # the wrapper [project.scripts] generates, beside the interpreter running the tests
    suffix = ".exe" if sys.platform == "win32" else ""
    return Path(sys.executable).parent / f"{name}{suffix}"


@dataclass
class TracedRun:
    result: subprocess.CompletedProcess[str]
    lines: list[dict[str, Any]]

    def events(self, event: str, role: str | None = None) -> list[dict[str, Any]]:
        return [
            line
            for line in self.lines
            if line["event"] == event and (role is None or line["role"] == role)
        ]

    def one(self, event: str, role: str | None = None) -> dict[str, Any]:
        found = self.events(event, role)
        assert len(found) == 1, f"expected one {event!r} line, got {found}"
        return found[0]

    @property
    def roles(self) -> set[str]:
        return {line["role"] for line in self.lines}

    def subprocesses(self, purpose: str | None = None) -> list[list[str]]:
        return [
            line["argv"]
            for line in self.events("subprocess")
            if purpose is None or line["purpose"] == purpose
        ]

    @property
    def uv_python_finds(self) -> list[list[str]]:
        return [argv for argv in self.subprocesses("uv") if argv[1:3] == ["python", "find"]]


def read_trace(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


_CI_COLOUR_VARS = {"FORCE_COLOR", "TTY_COMPATIBLE", "NO_COLOR", "GITHUB_ACTIONS", "TERM"}


def run_traced(
    argv: list[str], *, cwd: Path, env: dict[str, str] | None = None, timeout: float = 120
) -> TracedRun:
    # no inherited _BAKE_* or CI colour variable, as a user's shell would have none
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("_BAKE_") and k not in _CI_COLOUR_VARS
    }
    # a module fixture runs before the root conftest sets this, and a full uv cache adds a warning
    base["BAKE_SCRIPT_ENV_WARN_LIMIT"] = "0"
    with tempfile.TemporaryDirectory() as tmp:
        trace_file = Path(tmp) / "trace.jsonl"
        result = subprocess.run(
            argv,
            cwd=cwd,
            env={**base, **(env or {}), TRACE_ENV: str(trace_file)},
            capture_output=True,
            text=True,
            encoding=CHILD_ENCODING,
            timeout=timeout,
            check=False,
        )
        return TracedRun(result=result, lines=read_trace(trace_file))


def venv_python(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def project_with_repo_venv(project: Path, files: dict[str, str]) -> Path:
    # a project .venv that reuses the repo's packages, so re-invocation needs no install
    project.mkdir(parents=True, exist_ok=True)
    (project / "pyproject.toml").write_text('[project]\nname = "p"\nversion = "0"\n')
    for name, text in files.items():
        (project / name).write_text(text)
    venv = project / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    purelib = Path(sysconfig.get_path("purelib", vars={"base": str(venv), "platbase": str(venv)}))
    (purelib / "repo.pth").write_text(f"{sysconfig.get_path('purelib')}\n{REPO_ROOT / 'src'}\n")
    return project
