from pathlib import Path

from bake.ui import run_uv
from bake.utils.constants import CMD_BAKEFILE, DEFAULT_FILE_NAME
from tests.conftest import RunCli


def test_find_python_cli_success_with_inline_metadata(
    empty_project_folder: Path,
    run_cli: RunCli,
) -> None:
    bakefile_path = empty_project_folder / DEFAULT_FILE_NAME
    dummy_test_package = "leetcode-py-sdk"

    # Add inline metadata and dependency
    run_uv(
        ["add", dummy_test_package, "--script", str(bakefile_path.name)], cwd=bakefile_path.parent
    )

    result = run_cli(command=CMD_BAKEFILE, dir_path=empty_project_folder, args=["find-python"])

    python_path = "".join(result.out.splitlines())

    assert result.exit_code == 0
    # The output should be a path to python
    uv_cache_dir_result = run_uv(["cache", "dir"])
    uv_cache_dir = Path(uv_cache_dir_result.stdout.strip())
    python_path_normalized = str(Path(python_path))
    assert str(uv_cache_dir) in python_path_normalized
    assert "python" in python_path


def test_find_python_cli_success_with_uv_project_with_lock_and_venv(
    uv_project_folder_without_dep: Path,
    run_cli: RunCli,
) -> None:
    dummy_test_package = "leetcode-py-sdk"

    # Add dependency to create lock and venv
    run_uv(["add", dummy_test_package], cwd=uv_project_folder_without_dep)

    result = run_cli(
        command=CMD_BAKEFILE, dir_path=uv_project_folder_without_dep, args=["find-python"]
    )

    assert result.exit_code == 0
    assert ".venv" in result.out
    assert "python" in result.out.lower()
