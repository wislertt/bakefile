import json
import subprocess
from pathlib import Path

INLINE_BAKEFILE = '# /// script\n# dependencies = ["bakefile"]\n# ///\n'


def synced(python: Path) -> subprocess.CompletedProcess[str]:
    environment = {"python": {"path": str(python)}}
    stdout = json.dumps({"sync": {"environment": environment}})
    return subprocess.CompletedProcess(["uv", "sync"], 0, stdout=stdout, stderr="")


def failed(stderr: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["uv"], 2, stdout="", stderr=stderr)
