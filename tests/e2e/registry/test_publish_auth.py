import os
import py_compile
import re
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.utils.package_leaks import private_values, refuse_leaks
from tests.utils.startup_e2e import StartupSandbox, build_project_level, venv_command

AUTH_FAILED = "Authentication failed"

# WAITING(2027-01-22): drop this and its skip once https://test.pypi.org/legacy/ answers a bad token
EMPTY_406 = re.compile(r"status code 406 Not Acceptable\. Server says:\s*\n\S+ uv-publish ")

TEST_PYPI_INDEX = """
[[tool.uv.index]]
name = "test-pypi"
url = "https://test.pypi.org/simple/"
publish-url = "https://test.pypi.org/legacy/"
explicit = true
"""


def _bakefile(space: str) -> str:
    return f"from bakelib import {space}\n\nbakebook = {space}()\n"


def _probe_name() -> str:
    return f"bake-auth-probe-{secrets.token_hex(4)}"


def _wheel_from(project: Path, sandbox: StartupSandbox) -> Path:
    # the upload holds this path, and an absolute one names the machine's user
    return Path(os.path.relpath(sandbox.bakefile.wheel, project))


def _bake(sandbox: StartupSandbox, project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    # no credential but the rejected --token, so a real one on the machine can never publish
    hidden = {"BAKE_PUBLISH_TOKEN", "CARGO_REGISTRY_TOKEN", "GITHUB_ACTIONS", "VIRTUAL_ENV"}
    base = {
        k: v
        for k, v in os.environ.items()
        if k not in hidden and not k.startswith(("_BAKE_", "UV_PUBLISH_"))
    }
    return subprocess.run(
        [venv_command(project, "bake"), *args],
        cwd=project,
        env={**base, **sandbox.env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _test_pypi_probe(sandbox: StartupSandbox) -> Path:
    name = _probe_name()
    project = sandbox.root / name
    project.mkdir()
    # uv init would copy the git user's name and email into the uploaded metadata
    init = ["uv", "init", "--lib", "--no-workspace", "--author-from", "none", "--name", name]
    sandbox.run(init, cwd=project)
    assert "authors" not in (project / "pyproject.toml").read_text(encoding="utf-8")
    with (project / "pyproject.toml").open("a", encoding="utf-8") as pyproject:
        pyproject.write(TEST_PYPI_INDEX)
    (project / "bakefile.py").write_text(_bakefile("PythonLibSpace"), encoding="utf-8")
    wheel = _wheel_from(project, sandbox)
    sandbox.run(["uv", "add", "--dev", f"bakefile[lib] @ {wheel.as_posix()}"], cwd=project)
    # bd builds the same files again just before it uploads them
    built = _bake(sandbox, project, "build", "--version", "0.0.1")
    assert built.returncode == 0, built.stdout + built.stderr
    packages = [*(project / "dist").glob("*.whl"), *(project / "dist").glob("*.tar.gz")]
    assert len(packages) == 2, packages
    refuse_leaks(packages, private_values(sandbox.root, project, sandbox.bakefile.wheel))
    return project


def test_a_rejected_token_fails_a_test_pypi_deploy_as_an_auth_failure(
    sandbox: StartupSandbox,
) -> None:
    project = _test_pypi_probe(sandbox)
    token = f"pypi-AgEIcHlwaS5vcmc{secrets.token_urlsafe(48)}"

    result = _bake(
        sandbox, project, "bd", "--registry", "test-pypi", "--token", token, "--version", "0.0.1"
    )

    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    if EMPTY_406.search(output):
        assert AUTH_FAILED not in output, output
        pytest.skip("TestPyPI refused the upload with an empty 406, not an answer about the token")
    assert "403 Invalid or non-existent authentication information" in output, output
    assert AUTH_FAILED in output, output


def _crates_probe(sandbox: StartupSandbox) -> Path:
    name = _probe_name()
    project = build_project_level(
        sandbox,
        name,
        bakefile=_bakefile("RustLibSpace"),
        requirement=_wheel_from(sandbox.root / name, sandbox),
        extras=("lib",),
    )
    sandbox.run(["cargo", "init", "--lib", "--vcs", "git", "--name", name], cwd=project)
    # cargo follows .gitignore only once git tracks Cargo.toml, and a .pyc holds its absolute path
    with (project / ".gitignore").open("a", encoding="utf-8") as gitignore:
        gitignore.write(".venv/\n__pycache__/\n")
    sandbox.run(["git", "add", "Cargo.toml"], cwd=project)
    # the deploy compiles bakefile.py only after this check, so compile it now
    py_compile.compile(str(project / "bakefile.py"), doraise=True)
    crate = sandbox.run(["cargo", "package", "--list", "--allow-dirty"], cwd=project).stdout
    assert "bakefile.py" in crate, crate
    assert "__pycache__" not in crate, crate
    assert ".pyc" not in crate, crate
    sandbox.run(["cargo", "package", "--allow-dirty", "--no-verify"], cwd=project)
    packages = (project / "target" / "package").glob("*.crate")
    refuse_leaks(packages, private_values(sandbox.root, project, sandbox.bakefile.wheel))
    return project


def test_a_rejected_token_fails_a_crates_deploy_as_an_auth_failure(
    sandbox: StartupSandbox,
) -> None:
    if shutil.which("cargo") is None:
        pytest.skip("cargo is not installed")
    project = _crates_probe(sandbox)
    # crates.io rejects a malformed token before checking it; this one has the real format
    token = f"cio{secrets.token_hex(16)}"

    result = _bake(
        sandbox, project, "deploy", "--registry", "crates", "--token", token, "--version", "0.0.1"
    )

    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "status 403 Forbidden" in output, output
    assert AUTH_FAILED in output, output
