import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.utils.startup_e2e import BuiltBakefile

REPO_ROOT = Path(__file__).parents[3]


@pytest.fixture(scope="session", autouse=True)
def pin_brew_formulas_on_ci() -> None:
    if not (os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "darwin"):
        return
    # setup-dev runs `brew upgrade --yes` over the runner's ~100 preinstalled
    # formulas. One transient upstream download failure (e.g. a deleted release
    # asset) fails the whole test. Pinned formulas are skipped by brew upgrade
    # natively, so the real brew chain still runs but upgrades nothing.
    result = subprocess.run(
        ["brew", "list", "--formula"], capture_output=True, text=True, check=True
    )
    formulas = result.stdout.split()
    if formulas:
        subprocess.run(["brew", "pin", *formulas], check=True)


@pytest.fixture
def python_package_copy(
    tmp_path: Path, examples_python_package_dir: Path, built_bakefile: BuiltBakefile
) -> Path:
    # bake update rewrites uv.lock; run in a copy so the checked-in example stays clean
    dest = tmp_path / "python-package"
    shutil.copytree(
        examples_python_package_dir,
        dest,
        ignore=shutil.ignore_patterns(
            ".venv", "htmlcov", "__pycache__", ".coverage", "coverage.xml"
        ),
    )
    # the built wheel in place of the editable checkout the example points at
    subprocess.run(
        ["uv", "add", "--no-sync", f"bakefile[lib] @ {built_bakefile.wheel.as_posix()}"],
        cwd=dest,
        capture_output=True,
        check=True,
    )
    shutil.copy(REPO_ROOT / ".pre-commit-config.yaml", dest)
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
    return dest
