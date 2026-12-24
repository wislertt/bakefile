import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed

from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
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

# read at import: the isolate_github_actions fixture turns the setting off inside every test
ON_LINUX_CI = sys.platform == "linux" and bake_settings.ci
NETWORK_TIMEOUT_SECONDS = 240

InContainer = Callable[[str], str]

retry_network = retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(10),
    retry=retry_if_exception_type((AssertionError, subprocess.TimeoutExpired)),
    reraise=True,
)


def _docker(
    *args: str, check: bool = True, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["docker", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=timeout,
    )
    if check:
        assert result.returncode == 0, f"docker {args[0]} failed:\n{result.stdout}"
    return result


def _require_linux_containers() -> None:
    if shutil.which("docker") is None:
        problem = "docker is not on PATH"
    else:
        info = _docker("info", "--format", "{{.OSType}}", check=False)
        if info.returncode == 0 and info.stdout.strip() == "linux":
            return
        problem = f"docker info gave:\n{info.stdout}"
    reason = f"needs Docker with Linux containers: {problem}"
    if ON_LINUX_CI:
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def clean_machine(
    tmp_path: Path, examples_python_package_dir: Path, built_bakefile: BuiltBakefile
) -> Iterator[InContainer]:
    _require_linux_containers()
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
        retry_network(_docker)(
            "build",
            "--tag",
            name,
            "--file",
            str(DOCKERFILE),
            str(work),
            timeout=NETWORK_TIMEOUT_SECONDS,
        )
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
            # uv.lock records the cutoff it was made with, and lint's `uv lock --check` compares it
            "--env",
            f"UV_EXCLUDE_NEWER={os.environ['UV_EXCLUDE_NEWER']}",
            name,
            "sleep",
            "infinity",
        )
        yield lambda command: _docker("exec", name, "sh", "-c", command).stdout
    finally:
        _docker("rm", "--force", name, check=False)
        _docker("rmi", "--force", name, check=False)


def test_a_clean_machine_needs_only_mise_for_setup_dev_and_update(
    clean_machine: InContainer,
) -> None:
    for tool in NOT_INSTALLED:
        clean_machine(f"! command -v {tool}")

    clean_machine("mise trust")
    # the container's own timeout: killing `docker exec` would leave mise running in there
    retry_network(clean_machine)(f"timeout {NETWORK_TIMEOUT_SECONDS} mise install")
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

    updated = retry_network(clean_machine)(f"timeout {NETWORK_TIMEOUT_SECONDS} bake update")
    for step in ("mise-upgrade", "uv-python-upgrade", "uv-tool-upgrade", "uv-upgrade"):
        assert f"{MARKS.ok} {step}" in updated
    assert not [step for step in PLATFORM_STEPS if step in updated]
