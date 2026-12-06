import subprocess
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).parents[3]


def test_the_launcher_module_ships_in_the_wheel(tmp_path: Path) -> None:
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)], cwd=REPO_ROOT, check=True
    )
    (wheel,) = tmp_path.glob("bakefile-*.whl")

    names = set(zipfile.ZipFile(wheel).namelist())

    for module in ("__init__", "inline", "resolution", "target_python", "trace"):
        assert f"_bake_launcher/{module}.py" in names
