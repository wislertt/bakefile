import sys

import pytest

from tests.utils.startup_trace import (
    EAGER_IMPORTS,
    REPO_ROOT,
    TracedRun,
    installed_command,
    run_traced,
)


@pytest.fixture(scope="module")
def bake_help() -> TracedRun:
    run = run_traced([str(installed_command("bake")), "--help"], cwd=REPO_ROOT, env=EAGER_IMPORTS)
    assert run.result.returncode == 0, run.result.stderr
    return run


def test_bake_help_resolves_the_repo_bakefile(bake_help: TracedRun) -> None:
    resolved = bake_help.one("resolved")
    assert resolved["bakefile"] == str(REPO_ROOT / "bakefile.py")
    assert resolved["book"] == "bakebook"
    assert resolved["invocation_dir"] == str(REPO_ROOT)


def test_bake_help_runs_in_one_process(bake_help: TracedRun) -> None:
    assert bake_help.roles == {"first"}
    assert bake_help.subprocesses("reinvoke") == []
    assert bake_help.one("handover")["mode"] == "in_process"


def test_bake_help_runs_uv_python_find_once(bake_help: TracedRun) -> None:
    assert len(bake_help.uv_python_finds) == 1


def test_bake_help_runs_under_the_repo_interpreter(bake_help: TracedRun) -> None:
    command_start = bake_help.one("command_start")
    assert command_start["prefix"] == sys.prefix
    assert "bake.cli.bake" in command_start["modules"]


def test_bake_help_takes_the_launcher_fast_path(bake_help: TracedRun) -> None:
    assert bake_help.one("launcher")["path"] == "fast"


# loaded only once needed: an exception to render, a log record that passes the level
DEFERRED_MODULES = ["rich.traceback", "loguru"]


@pytest.mark.parametrize("module", DEFERRED_MODULES)
def test_bake_help_defers_module_until_needed(bake_help: TracedRun, module: str) -> None:
    assert module not in bake_help.one("command_start")["modules"]
