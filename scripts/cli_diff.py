import difflib
import os
import subprocess
import tempfile
from pathlib import Path

PLAIN_ENV = {"NO_COLOR": "1", "COLUMNS": "120", "TERMINAL_WIDTH": "120"}


def plain_env() -> dict[str, str]:
    env = {**os.environ, **PLAIN_ENV}
    # a VIRTUAL_ENV from this checkout would make the ref's run use this checkout's bake
    env.pop("VIRTUAL_ENV", None)
    return env


def bake_output(cwd: Path, args: list[str]) -> list[str]:
    result = subprocess.run(
        ["uv", "run", "--quiet", "--frozen", "bake", *args],
        cwd=cwd,
        env=plain_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    return [*result.stdout.splitlines(keepends=True), *result.stderr.splitlines(keepends=True)]


def diff_lines(ref: str, before: list[str], after: list[str]) -> list[str]:
    return list(difflib.unified_diff(before, after, fromfile=ref, tofile="working tree"))


def cli_diff(repo: Path, ref: str, args: list[str]) -> list[str]:
    with tempfile.TemporaryDirectory() as parent:
        worktree = Path(parent) / "ref"
        subprocess.run(
            ["git", "worktree", "add", "--detach", "--quiet", str(worktree), ref],
            cwd=repo,
            check=True,
        )
        try:
            before = bake_output(worktree, args)
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(worktree)], cwd=repo, check=True
            )
    return diff_lines(ref, before, bake_output(repo, args))
