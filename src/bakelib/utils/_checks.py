import subprocess
from collections.abc import Iterable
from pathlib import Path

import typer

from bake import console
from bakelib.managed_content import EXIT_ERROR


def report_problems(problems: Iterable[str]) -> None:
    found = list(problems)
    if not found:
        return
    for problem in found:
        console.error(problem, markup=False, fold=True)
    raise typer.Exit(EXIT_ERROR)


def tracked(root: Path, pathspec: str) -> list[str]:
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--", pathspec],
            capture_output=True,
            text=True,
            cwd=root,
            check=False,
        )
    except OSError:
        return []
    # outside a git repo the output is empty, and an unmerged path is listed once per side
    return list(dict.fromkeys(name for name in result.stdout.split("\0") if name))


def gitignored(root: Path, paths: Iterable[str]) -> set[str]:
    names = list(paths)
    # git runs only when something needs checking, so a clean repo costs no subprocess
    if not names:
        return set()
    try:
        result = subprocess.run(
            ["git", "check-ignore", "--stdin", "-z"],
            input="\0".join(names),
            capture_output=True,
            text=True,
            cwd=root,
            check=False,
        )
    except OSError:
        return set()
    return {name for name in result.stdout.split("\0") if name}
