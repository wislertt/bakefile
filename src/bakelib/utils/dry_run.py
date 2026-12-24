import shutil
from pathlib import Path

from bake import console


def echo_would_remove(path: Path | str) -> None:
    if Path(path).exists():
        console.info(f"Would remove {Path(path).as_posix()}", stderr=False, **console.VERBATIM)


def echo_would_set_version(version: str, path: Path | str) -> None:
    console.info(
        f"Would set version {version} in {Path(path).as_posix()}", stderr=False, **console.VERBATIM
    )


def remove_tree(path: Path | str, *, dry_run: bool) -> None:
    if dry_run:
        echo_would_remove(path)
        return
    shutil.rmtree(path, ignore_errors=True)
