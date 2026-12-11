import os
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[4]

# Runs against the wheel only: it goes first on sys.path, ahead of the editable install
RESOLVE_TEMPLATES = textwrap.dedent(
    """
    import inspect
    import sys
    import bakelib

    assert bakelib.__file__.startswith(sys.argv[1]), bakelib.__file__
    from bakelib.spaces.base import BaseSpace

    for name in bakelib.__all__:
        space_cls = getattr(bakelib, name)
        if (
            isinstance(space_cls, type)
            and issubclass(space_cls, BaseSpace)
            and not inspect.isabstract(space_cls)
        ):
            for path, managed_file in space_cls.__new__(space_cls)._get_managed_files().items():
                assert managed_file.text is not None or managed_file.read_template(), path
                print(path)
    """
)


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out_dir = tmp_path_factory.mktemp("wheel")
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(out_dir)], cwd=REPO_ROOT, check=True)
    (built,) = out_dir.glob("bakefile-*.whl")
    return built


def test_every_declared_template_resolves_from_the_built_wheel(wheel: Path, tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c", RESOLVE_TEMPLATES, str(wheel)],
        cwd=tmp_path,
        # Windows needs SYSTEMROOT and friends to import asyncio, so extend the env, not replace it
        env={**os.environ, "PYTHONPATH": str(wheel)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "oxfmt.config.ts" in result.stdout.splitlines()


def test_the_built_wheel_ships_no_maintainer_docs(wheel: Path) -> None:
    names = zipfile.ZipFile(wheel).namelist()

    assert [name for name in names if name.endswith("README.md") or "/_docs/" in name] == []
