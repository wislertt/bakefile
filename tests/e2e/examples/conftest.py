import shutil
import subprocess
from pathlib import Path

import pytest

from tests.utils.startup_e2e import BuiltBakefile

REPO_ROOT = Path(__file__).parents[3]
CHECKOUT_SOURCE = 'bakefile = { path = "../../", editable = true }'


def copy_python_package(source: Path, dest: Path, wheel: str) -> None:
    shutil.copytree(
        source,
        dest,
        ignore=shutil.ignore_patterns(
            ".venv", "htmlcov", "__pycache__", ".coverage", "coverage.xml"
        ),
    )
    # the built wheel in place of the editable checkout the example points at
    pyproject = dest / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    assert text.count(CHECKOUT_SOURCE) == 1
    pyproject.write_text(
        text.replace(CHECKOUT_SOURCE, f'bakefile = {{ path = "{wheel}" }}'), encoding="utf-8"
    )
    subprocess.run(["uv", "lock"], cwd=dest, capture_output=True, check=True)
    # the hook config is formatted by this repo's oxfmt config, so `bake lint` needs both
    for name in (".pre-commit-config.yaml", "oxfmt.config.ts"):
        shutil.copy(REPO_ROOT / name, dest)
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)


@pytest.fixture
def python_package_copy(
    tmp_path: Path, examples_python_package_dir: Path, built_bakefile: BuiltBakefile
) -> Path:
    # bake update rewrites uv.lock; run in a copy so the checked-in example stays clean
    dest = tmp_path / "python-package"
    copy_python_package(examples_python_package_dir, dest, built_bakefile.wheel.as_posix())
    return dest
