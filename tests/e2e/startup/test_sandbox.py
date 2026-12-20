import re
import subprocess
from pathlib import Path

import pytest

from tests.utils.startup_e2e import BUILT_VERSION, RunCell, StartupSandbox, build_project_level
from tests.utils.startup_trace import REPO_ROOT

VERSION_LINE = re.compile(
    r"^bake (?P<version>\S+) from (?P<path>.+) \(python [^)]+\)$", re.MULTILINE
)


def test_a_cell_never_sees_the_developer_uv_cache(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    developer = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True)
    cell = run_cell(["uv", "cache", "dir"], cwd=sandbox.root)

    cell_cache = Path(cell.result.stdout.strip()).resolve()
    assert cell_cache == sandbox.uv_cache.resolve()
    assert cell_cache != Path(developer.stdout.strip()).resolve()


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project")


@pytest.mark.parametrize("where", ["no_bakefile", "project"])
def test_a_cell_drives_the_built_wheel_from_outside_the_checkout(
    sandbox: StartupSandbox, project: Path, run_cell: RunCell, where: str
) -> None:
    cwd = project if where == "project" else sandbox.root
    # wide, so rich never wraps the path
    run = run_cell(["bake", "--version"], cwd=cwd, env={"COLUMNS": "1000"})

    assert run.result.returncode == 0, run.result.stderr
    assert sandbox.bakefile.version == BUILT_VERSION
    assert not sandbox.bakefile.command("bake").resolve().is_relative_to(REPO_ROOT)
    # with no bakefile.py, bake prints that it found none before the version line
    match = VERSION_LINE.search(run.result.stdout)
    assert match, run.result.stdout
    assert match["version"] == BUILT_VERSION
    assert not Path(match["path"]).resolve().is_relative_to(REPO_ROOT)
