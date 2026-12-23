import shutil
import subprocess
from pathlib import Path

import pytest

from tests.utils.startup_e2e import BuiltBakefile

REPO_ROOT = Path(__file__).parents[3]


def copy_python_package(source: Path, dest: Path, wheel: str) -> None:
    shutil.copytree(
        source,
        dest,
        ignore=shutil.ignore_patterns(
            ".venv", "htmlcov", "__pycache__", ".coverage", "coverage.xml"
        ),
    )
    # the built wheel in place of the editable checkout the example points at
    subprocess.run(
        ["uv", "add", "--no-sync", f"bakefile[lib] @ {wheel}"],
        cwd=dest,
        capture_output=True,
        check=True,
    )
    shutil.copy(REPO_ROOT / ".pre-commit-config.yaml", dest)
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)


@pytest.fixture
def python_package_copy(
    tmp_path: Path, examples_python_package_dir: Path, built_bakefile: BuiltBakefile
) -> Path:
    # bake update rewrites uv.lock; run in a copy so the checked-in example stays clean
    dest = tmp_path / "python-package"
    copy_python_package(examples_python_package_dir, dest, built_bakefile.wheel.as_posix())
    return dest
