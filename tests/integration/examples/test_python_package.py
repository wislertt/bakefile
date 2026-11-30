import sys
from pathlib import Path

import pytest

from bake.ui import run
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from tests.utils.fixtures import get_project_env

BAKE = "bake"


@pytest.mark.skipif(sys.platform == "win32", reason="examples integration is untested on Windows")
def test_python_package(examples_python_package_dir: Path) -> None:
    env = get_project_env(examples_python_package_dir)

    result = run(
        [BAKE, "setup-dev"],
        cwd=examples_python_package_dir,
        env=env,
        check=False,
        capture_output=True,
    )
    stderr = strip_ansi(result.stderr).strip()
    assert result.returncode == 0
    # no assert on `uv python upgrade` output: fresh CI runners install Python
    # instead of printing the warm-machine "already on latest patch" message
    assert "Installed" in stderr
    assert "packages" in stderr

    result = run(
        [BAKE, "update"],
        cwd=examples_python_package_dir,
        env=env,
        capture_output=True,
    )
    stderr = strip_ansi(result.stderr).strip()
    assert result.returncode == 0
    assert "Resolved" in stderr
    assert "packages" in stderr

    result = run(
        [BAKE, "assert-setup-dev"],
        cwd=examples_python_package_dir,
        env=env,
        capture_output=True,
    )
    assert result.returncode == 0

    stdout = strip_ansi(result.stdout).strip()
    stderr = strip_ansi(result.stderr).strip()

    # Verify lint runs successfully
    assert "oxfmt" in stderr and "ruff" in stderr

    assert "Finished in" in stdout and "src/python_package/__init__.py" in stdout

    # assert tools
    assert f"{MARKS.ok} bun" in stderr
    assert f"{MARKS.ok} uv" in stderr
    assert f"{MARKS.ok} bakefile" in stderr
    assert f"{MARKS.ok} python" in stderr
    assert f"{MARKS.ok} pre-commit" in stderr

    # assert lint
    assert "All checks passed!" in stdout
    assert "No dependency issues found." in stderr

    # assert test
    assert "test session starts" in stdout
    assert "tests coverage" in stdout
    assert " passed in " in stdout
