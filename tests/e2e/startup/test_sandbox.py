import subprocess
from pathlib import Path

from tests.utils.startup_e2e import RunCell, StartupSandbox


def test_a_cell_never_sees_the_developer_uv_cache(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    developer = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True)
    cell = run_cell(["uv", "cache", "dir"], cwd=sandbox.root)

    cell_cache = Path(cell.result.stdout.strip()).resolve()
    assert cell_cache == sandbox.uv_cache.resolve()
    assert cell_cache != Path(developer.stdout.strip()).resolve()
