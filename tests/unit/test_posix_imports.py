import runpy
import sys
from pathlib import Path

import pytest

from tests.utils.posix_imports import fail_on_windows

REPO = Path(__file__).parents[2]
TESTS = REPO / "tests"


def _name(path: Path, base: Path) -> str:
    return ".".join(path.relative_to(base).with_suffix("").parts).removesuffix(".__init__")


def _failing(root: Path, base: Path) -> set[str]:
    return fail_on_windows(
        {_name(path, base): path.read_text(encoding="utf-8") for path in root.rglob("*.py")}
    )


def _ignored_on_windows(monkeypatch: pytest.MonkeyPatch) -> set[Path]:
    found: set[Path] = set()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", "win32")
        for path in TESTS.rglob("conftest.py"):
            if "collect_ignore" in path.read_text(encoding="utf-8"):
                told = runpy.run_path(str(path))
                names = [*told.get("collect_ignore", ()), *told.get("collect_ignore_glob", ())]
                found.update(file for name in names for file in path.parent.glob(name))
    return found


def test_every_module_of_src_can_be_imported_on_windows() -> None:
    assert not _failing(REPO / "src", REPO / "src")


@pytest.mark.slow
def test_every_test_module_can_be_collected_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    collected = {*TESTS.rglob("test_*.py"), *TESTS.rglob("conftest.py")}
    collected -= _ignored_on_windows(monkeypatch)

    found = _failing(TESTS, REPO) & {_name(path, REPO) for path in collected}

    assert not found, "skip the module on win32 before it imports what only POSIX has"


@pytest.mark.parametrize(
    ("source", "fails"),
    [
        ("import termios", True),
        ("from pty import openpty", True),
        ("import helper", True),
        ("from helper import on_a_terminal", True),
        ("import termios\nif sys.platform == 'win32':\n    skip(allow_module_level=True)", True),
        ("if sys.platform == 'win32':\n    skip(allow_module_level=True)\nimport termios", False),
        ("if sys.platform != 'win32':\n    import termios", False),
        ("def ask():\n    import termios", False),
    ],
)
def test_a_posix_import_that_windows_reaches_is_found(source: str, fails: bool) -> None:
    sources = {"module": source, "helper": "import os\nimport pty"}

    assert ("module" in fail_on_windows(sources)) is fails
