import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from bake.ui.look import MARKS
from tests.e2e.examples.conftest import copy_python_package
from tests.utils.startup_e2e import BUILT_VERSION, BuiltBakefile

DOCKERFILE = Path(__file__).with_name("clean_machine.Dockerfile")
NOT_INSTALLED = ("bake", "brew", "bun", "cargo", "cc", "docker", "node", "python3", "uv")
PLATFORM_STEPS = ("brew-update", "brew-upgrade", "brew-cleanup")
# what a repo lists: mise installs bakefile with uv, and [settings] is what makes it ask for trust
MISE_CONFIG = f"""\
[settings]
pipx.uvx = true

[tools]
"pipx:bakefile" = {{ version = "{BUILT_VERSION}", extras = "locked" }}
uv = "latest"
"""
NO_SHIMS = "PATH=/root/.local/bin:/usr/bin:/bin"

InContainer = Callable[[str], str]


def _docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["docker", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if check:
        assert result.returncode == 0, f"docker {args[0]} failed:\n{result.stdout}"
    return result


def _runs_linux_containers() -> bool:
    if shutil.which("docker") is None:
        return False
    info = _docker("info", "--format", "{{.OSType}}", check=False)
    return info.returncode == 0 and info.stdout.strip() == "linux"


@pytest.fixture
def clean_machine(
    tmp_path: Path, examples_python_package_dir: Path, built_bakefile: BuiltBakefile
) -> Iterator[InContainer]:
    if not _runs_linux_containers():
        pytest.skip("needs Docker with Linux containers")
    work = tmp_path / "work"
    wheel = work / "dist" / built_bakefile.wheel.name
    wheel.parent.mkdir(parents=True)
    shutil.copy2(built_bakefile.wheel, wheel)
    # a relative path, so the lock file still finds the wheel inside the container
    copy_python_package(
        examples_python_package_dir, work / "python-package", f"../dist/{wheel.name}"
    )
    (work / "python-package" / ".mise.toml").write_text(MISE_CONFIG, encoding="utf-8")
    name = f"bakefile-clean-machine-{uuid4().hex}"
    try:
        _docker("build", "--tag", name, "--file", str(DOCKERFILE), str(work))
        _docker(
            "run",
            "--detach",
            "--name",
            name,
            "--env",
            "UV_FIND_LINKS=/work/dist",
            # `mise lock` asks PyPI for each version, and PyPI has no built wheel's version
            "--env",
            "MISE_LOCKFILE=false",
            name,
            "sleep",
            "infinity",
        )
        yield lambda command: _docker("exec", name, "sh", "-c", command).stdout
    finally:
        _docker("rm", "--force", name, check=False)
        _docker("rmi", "--force", name, check=False)


def test_a_clean_machine_needs_only_mise_for_setup_dev(clean_machine: InContainer) -> None:
    for tool in NOT_INSTALLED:
        clean_machine(f"! command -v {tool}")

    clean_machine("mise trust")
    clean_machine("mise install")
    assert f"bake {BUILT_VERSION} from " in clean_machine("bake --version")

    plain = clean_machine("bake setup-dev")
    assert f"{MARKS.ok} mise-tools" in plain
    assert f"{MARKS.ok} install-dependencies" in plain
    assert "is not officially supported" not in plain
    assert not [step for step in PLATFORM_STEPS if step in plain]

    fast = clean_machine("bake setup-dev -f")
    assert f"{MARKS.ok} install-dependencies" in fast
    assert "mise-tools" not in fast

    without_shims = clean_machine(f"env {NO_SHIMS} mise exec -- bake setup-dev")
    assert f"{MARKS.ok} mise-tools" in without_shims

    checked = clean_machine("bake check-setup-dev")
    assert f"{MARKS.ok} ruff-check" in checked
    assert f"{MARKS.ok} pytest-unit" in checked
