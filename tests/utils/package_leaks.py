import subprocess
import tarfile
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

import pytest


def _path_forms(path: Path) -> set[str]:
    forms = set()
    for spelling in (path, path.resolve()):
        posix = spelling.as_posix()
        # JSON and TOML double each \ of a Windows path
        forms |= {str(spelling), posix, str(spelling).replace("\\", "\\\\")}
        # a member name drops the drive, and macOS also writes /private/var/... as /var/...
        forms.add(posix.removeprefix(spelling.drive).removeprefix("/private"))
    return forms


def _git_value(key: str, folder: Path) -> set[str]:
    result = subprocess.run(
        ["git", "config", "--get", key],
        cwd=folder,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return {result.stdout.strip()} - {""}


def private_values(sandbox: Path, project: Path, wheel: Path) -> dict[str, set[str]]:
    return {
        "sandbox path": _path_forms(sandbox),
        "wheel folder": _path_forms(wheel.parent),
        "home folder": _path_forms(Path.home()),
        "git name": _git_value("user.name", project),
        "git email": _git_value("user.email", project),
    }


def _members(archive: Path) -> Iterator[tuple[str, bytes]]:
    # an archive drops the leading / of an absolute path, so each name gets one back
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as wheel:
            for name in wheel.namelist():
                yield f"/{name}", wheel.read(name)
        return
    with tarfile.open(archive) as tar:
        for member in tar:
            file = tar.extractfile(member) if member.isfile() else None
            yield f"/{member.name}", file.read() if file else member.linkname.encode()


def _without_values(name: str, private: Mapping[str, set[str]]) -> str:
    masks = [(value, kind) for kind, values in private.items() for value in values]
    for value, kind in sorted(masks, key=lambda mask: len(mask[0]), reverse=True):
        name = name.replace(value, f"<{kind}>")
    return name.removeprefix("/")


def refuse_leaks(archives: Iterable[Path], private: Mapping[str, set[str]]) -> None:
    archives = list(archives)
    if not archives:
        pytest.fail("no package to check before the upload", pytrace=False)
    leaks = [
        f"{archive.name}: {_without_values(name, private)} holds the {kind}"
        for archive in archives
        for name, content in _members(archive)
        for kind, values in private.items()
        if any(value in name or value.encode() in content for value in values)
    ]
    if leaks:
        # no traceback: it would print the arguments, which hold the private values
        pytest.fail("\n".join(["not uploaded:", *leaks]), pytrace=False)
