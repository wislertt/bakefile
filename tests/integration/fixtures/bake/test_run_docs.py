import json
import os
import re
import shutil
import socket
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX shells", allow_module_level=True)

DOCS = Path(__file__).parents[4] / "docs/site"

FAKE = """#!/bin/sh
case "$(basename "$0") $*" in
  "gh auth token") echo "s3cret-token"; exit 0;;
  "docker login"*) cat > login.txt; exit 0;;
  "terraform plan") echo "plan: 1 to add"; exit 0;;
  "curl --fail http://localhost:"*) exec "$REAL_CURL" --silent "$@";;
esac
echo "$(basename "$0") $*"
"""
FAKES = ["npm", "docker", "terraform", "make", "sudo", "gh", "deploy", "curl"]

# a part of an example: what holds once the example has run
CHECKS = {
    "sha = run(": "len(sha) == 40 and has_changes is False",
    "files = result.stdout": "'?? notes.txt' in files",
    "plan = run(": "plan == 'plan: 1 to add\\n'",
    'run(["rm", path])': "not path.exists()",
    'run(Path("scripts/build.sh"))': "Path('built').exists()",
    "grep -q TODO": "result.returncode == 1",
    "--password-stdin": "Path('login.txt').read_text() == token",
    "key = run(": "key == token",
    "count = int(": "count == 1",
    "server.terminate()": "server.returncode is not None",
    "commit = self.ctx": "len(commit) >= 7",
}

# runs each example with the names that the page uses but does not define
PROGRAM = """
import ast, asyncio, inspect, json, os, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
from bake import run

for example, checks in json.loads(sys.argv[1]):
    path = Path("my file; name.txt")
    path.touch()
    names = {
        "asyncio": asyncio, "message": "fix: a b; c", "Path": Path, "path": path, "run": run,
        "self": SimpleNamespace(ctx=SimpleNamespace(run=run)), "subprocess": subprocess,
        "token": "s3cret-token",
    }
    print(example, file=sys.stderr, flush=True)
    code = compile(example, "example", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    waits = eval(code, names)
    if inspect.iscoroutine(waits):
        asyncio.run(waits)
    for check in checks:
        assert eval(check, names), check
"""


def _examples() -> list[str]:
    page = (DOCS / "usage/run.mdx").read_text(encoding="utf-8")
    context = (DOCS / "concepts/context.mdx").read_text(encoding="utf-8")
    section = context[context.index("## ctx.run") : context.index("## Output")]
    blocks = re.findall(r"```python.*?\n(.*?)```", page + section, re.DOTALL)
    return [textwrap.dedent(block) for block in blocks]


def _prepare(here: Path) -> dict[str, str]:
    (here / "programs").mkdir()
    for name in FAKES:
        (here / "programs" / name).write_text(FAKE)
        (here / "programs" / name).chmod(0o755)
    work = here / "work"
    (work / "web").mkdir(parents=True)
    (work / "scripts").mkdir()
    (work / "scripts/build.sh").write_text("#!/bin/sh\ntouch built\n")
    (work / "scripts/build.sh").chmod(0o755)
    (work / "tracked.txt").touch()
    (work / "notes.txt").write_text("all done\n")
    (work / "index.html").write_text("served")
    for command in (["init", "-q"], ["add", "tracked.txt"]):
        subprocess.run(["git", *command], cwd=work, check=True)
    who = {f"GIT_{role}_NAME": "me" for role in ("AUTHOR", "COMMITTER")}
    who |= {f"GIT_{role}_EMAIL": "me@example.com" for role in ("AUTHOR", "COMMITTER")}
    path = f"{here / 'programs'}{os.pathsep}{os.environ['PATH']}"
    curl = shutil.which("curl") or "curl"
    return {**os.environ, **who, "GIT_CONFIG_GLOBAL": os.devnull, "PATH": path, "REAL_CURL": curl}


def test_every_example_of_the_docs_runs_and_does_what_the_page_says(tmp_path: Path) -> None:
    env = _prepare(tmp_path)
    with socket.socket() as free:
        free.bind(("localhost", 0))
        port = str(free.getsockname()[1])
    examples = [example.replace("8000", port) for example in _examples()]
    planned = [(one, [CHECKS[part] for part in CHECKS if part in one]) for one in examples]

    ended = subprocess.run(
        [sys.executable, "-c", PROGRAM, json.dumps(planned)],
        cwd=tmp_path / "work",
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert ended.returncode == 0, ended.stderr
    assert [part for part in CHECKS if not any(part in one for one in examples)] == []
    assert "served" in ended.stdout
