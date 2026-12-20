import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[3]


@pytest.fixture
def python_package_copy(tmp_path: Path, examples_python_package_dir: Path) -> Path:
    # bake update rewrites uv.lock; run in a copy so the checked-in example stays clean
    dest = tmp_path / "python-package"
    shutil.copytree(
        examples_python_package_dir,
        dest,
        ignore=shutil.ignore_patterns(
            ".venv", "htmlcov", "__pycache__", ".coverage", "coverage.xml"
        ),
    )
    for name in ("pyproject.toml", "uv.lock"):
        path = dest / name
        path.write_text(path.read_text().replace('"../../"', f'"{REPO_ROOT}"'))
    shutil.copy(REPO_ROOT / ".pre-commit-config.yaml", dest)
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
    return dest
