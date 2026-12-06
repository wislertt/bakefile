import sys
from pathlib import Path

import pytest

from _bake_launcher import cli
from _bake_launcher.handover import Handover
from _bake_launcher.target_python import TargetPythonLookup


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Handover | None]:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "p"\nversion = "0"\n')
    (tmp_path / "bakefile.py").write_text("")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BAKE_SCRIPT_ENV_WARN_LIMIT", "35")
    other_python = tmp_path / ".venv" / "bin" / "python"
    lookup = TargetPythonLookup(standalone=False, python=other_python, project_root=tmp_path)
    monkeypatch.setattr(cli, "find_target_python", lambda *_: lookup)

    def no_reinvoke(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("reinvoked")

    monkeypatch.setattr(cli, "reinvoke", no_reinvoke)
    handovers: list[Handover | None] = []
    monkeypatch.setattr(cli, "_run_bake", handovers.append)
    monkeypatch.setattr(cli, "_run_bakefile", handovers.append)
    return handovers


def _boom(*_args: object, **_kwargs: object) -> None:
    raise OSError("boom")


def test_bake_runs_in_process_when_counting_script_envs_fails(
    ran: list[Handover | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["bake", "hello"])
    monkeypatch.setattr(cli, "count_script_envs", _boom)

    cli.bake()

    assert ran == [None]


def test_bakefile_runs_in_process_when_printing_using_fails(
    ran: list[Handover | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["bakefile", "env", "greeting"])
    monkeypatch.setattr(cli, "print_using", _boom)

    cli.bakefile()

    assert ran == [None]
