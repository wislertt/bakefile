import os
import re
import sys
from pathlib import Path

import pytest

from bake.ui import run
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from tests.utils.fixtures import get_project_env
from tests.utils.misc import flaky_on_macos_ci
from tests.utils.startup_e2e import BUILT_VERSION, VERSION_LINE, BuiltBakefile
from tests.utils.startup_trace import REPO_ROOT


def shadow_node_outside_mise(env: dict[str, str], fake_bin: Path) -> None:
    # runner images ship node, which hid npm tools set up without mise's node
    fake_bin.mkdir()
    fake_node = fake_bin / "node"
    fake_node.write_text('#!/bin/sh\necho "node: not found" >&2\nexit 127\n')
    fake_node.chmod(0o755)
    entries = env["PATH"].split(os.pathsep)
    for index, entry in enumerate(entries):
        if "mise" not in Path(entry).parts and (Path(entry) / "node").exists():
            entries.insert(index, str(fake_bin))
            break
    env["PATH"] = os.pathsep.join(entries)


@pytest.mark.skipif(sys.platform == "win32", reason="examples integration is untested on Windows")
@flaky_on_macos_ci(max_retries=3)
def test_python_package(python_package_copy: Path, built_bakefile: BuiltBakefile) -> None:
    env = get_project_env(python_package_copy)
    bake = str(built_bakefile.command("bake"))
    # the uv tool bin folder ahead of the checkout's venv, so a bake a step starts by name is built
    project_bin, rest = env["PATH"].split(os.pathsep, 1)
    env["PATH"] = os.pathsep.join([project_bin, str(built_bakefile.bin_dir), rest])
    # setup-dev's `uv python upgrade` must not replace the interpreter the parallel tests run on
    env["UV_PYTHON_INSTALL_DIR"] = str(python_package_copy.parent / "uv-python")
    env["UV_PYTHON_BIN_DIR"] = str(python_package_copy.parent / "uv-python-bin")
    shadow_node_outside_mise(env, python_package_copy.parent / "no-node-bin")
    # -v: a passing step's output is shown only on request, and the asserts below read it

    result = run(
        [bake, "setup-dev", "-v"],
        cwd=python_package_copy,
        env=env,
        check=False,
        capture_output=True,
    )
    stderr = strip_ansi(result.stderr).strip()
    assert result.returncode == 0
    # no assert on `uv python upgrade` output: fresh CI runners install Python
    # instead of printing the warm-machine "already on latest patch" message
    # setup-dev keeps the venv bake runs from, so uv sync may only check it
    assert re.search(r"(Installed|Checked) \d+ packages", stderr)

    # wide, so rich never wraps the path
    result = run(
        [bake, "--version"],
        cwd=python_package_copy,
        env={**env, "COLUMNS": "1000"},
        capture_output=True,
    )
    assert built_bakefile.version == BUILT_VERSION
    assert not Path(bake).resolve().is_relative_to(REPO_ROOT)
    match = VERSION_LINE.search(strip_ansi(result.stdout))
    assert match, result.stdout
    assert match["version"] == BUILT_VERSION
    assert Path(match["path"]).resolve().is_relative_to((python_package_copy / ".venv").resolve())

    result = run(
        [bake, "update", "-v"],
        cwd=python_package_copy,
        env=env,
        capture_output=True,
    )
    stderr = strip_ansi(result.stderr).strip()
    assert result.returncode == 0
    assert "Resolved" in stderr
    assert "packages" in stderr

    result = run(
        [bake, "check-setup-dev"],
        cwd=python_package_copy,
        env=env,
        capture_output=True,
    )
    assert result.returncode == 0

    stdout = strip_ansi(result.stdout).strip()
    stderr = strip_ansi(result.stderr).strip()

    # Verify lint runs successfully
    assert "oxfmt" in stderr and "ruff" in stderr

    assert "src/python_package/__init__.py" in stdout

    # assert tools
    assert f"{MARKS.ok} bun" in stderr
    assert f"{MARKS.ok} uv" in stderr
    assert f"{MARKS.ok} bakefile" in stderr
    assert f"{MARKS.ok} python" in stderr

    # assert lint: a passing step's output is hidden, so its row is what shows it passed
    assert f"{MARKS.ok} ruff-check" in stderr
    assert f"{MARKS.ok} deptry" in stderr

    # assert test
    assert "test session starts" in stdout
    assert "tests coverage" in stdout
    assert " passed in " in stdout
