import shutil
from pathlib import Path

from bake import console


def echo_would_remove(path: Path | str) -> None:
    if Path(path).exists():
        console.echo(f"Would remove {Path(path).as_posix()}", highlight=False)


def echo_would_set_version(version: str, path: Path | str) -> None:
    console.echo(f"Would set version {version} in {Path(path).as_posix()}", highlight=False)


def remove_tree(path: Path | str, *, dry_run: bool) -> None:
    if dry_run:
        echo_would_remove(path)
        return
    shutil.rmtree(path, ignore_errors=True)
