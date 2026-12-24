import os
from pathlib import Path

import pytest

from bake import context
from tests.utils.machine_guard import MISE_FOLDERS

MISE_TRUST_ALLOWED = pytest.mark.parametrize("allowed_machine_commands", [("mise trust",)])


# every command here is harmless if the guard ever lets it through
@pytest.mark.parametrize("cmd", ["brew --version", "rustup --version", "mise trust --help"])
def test_a_machine_changing_command_is_refused_in_integration_tests(
    cmd: str, no_real_platform_tools: list[str]
) -> None:
    with pytest.raises(AssertionError, match="outside a dry run"):
        context(dry_run=False).run(cmd)
    assert no_real_platform_tools == [f"`{cmd}`"]
    # checked above, so the fixture's own teardown check has nothing left to raise
    no_real_platform_tools.clear()


@pytest.fixture
def mise_in_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in MISE_FOLDERS:
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.chdir(tmp_path)


@MISE_TRUST_ALLOWED
@pytest.mark.usefixtures("allowed_machine_commands", "mise_in_tmp_path")
def test_an_allowed_command_runs_with_its_mise_folders_in_tmp_path() -> None:
    result = context(dry_run=False).run(
        "mise trust --help", capture_output=True, stream=False, echo=False
    )
    assert "Usage: mise trust" in result.stdout


@MISE_TRUST_ALLOWED
@pytest.mark.parametrize("outside", [*MISE_FOLDERS, "current folder", "cwd"])
@pytest.mark.usefixtures("allowed_machine_commands", "mise_in_tmp_path")
def test_an_allowed_command_is_refused_when_a_folder_is_outside_tmp_path(
    outside: str, monkeypatch: pytest.MonkeyPatch, no_real_platform_tools: list[str]
) -> None:
    if outside == "current folder":
        monkeypatch.chdir(os.sep)
    elif outside in MISE_FOLDERS:
        monkeypatch.delenv(outside)
    with pytest.raises(AssertionError, match="outside a dry run"):
        context(dry_run=False).run("mise trust --help", cwd=os.sep if outside == "cwd" else None)
    no_real_platform_tools.clear()


@MISE_TRUST_ALLOWED
@pytest.mark.usefixtures("allowed_machine_commands", "mise_in_tmp_path")
def test_a_command_beside_the_allowed_ones_is_still_refused(
    no_real_platform_tools: list[str],
) -> None:
    with pytest.raises(AssertionError, match="outside a dry run"):
        context(dry_run=False).run("mise upgrade --help")
    no_real_platform_tools.clear()
