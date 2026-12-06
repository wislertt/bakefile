import importlib.metadata
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    RunCell,
    StartupSandbox,
    build_project_level,
    build_release_wrappers,
    ubuntu_only,
    wheel_version,
)

pytestmark = ubuntu_only

PAIR_BAKEFILE = """\
import importlib.metadata
import sys

import typer

from bake import Bakebook, console


class PairBakebook(Bakebook):
    greeting: str = "hi"


bakebook = PairBakebook()


@bakebook.command()
def where():
    console.echo(f"version={importlib.metadata.version('bakefile')}")
    console.echo(f"prefix={sys.prefix}")


@bakebook.command()
def fail():
    raise typer.Exit(code=3)
"""


@dataclass(frozen=True)
class Pair:
    project: Path
    env_version: str
    # None runs the checkout's wrappers
    release_wrappers: Path | None = None

    def command(self, name: str) -> str:
        return name if self.release_wrappers is None else str(self.release_wrappers / name)


@pytest.fixture(scope="module")
def new_first(sandbox: StartupSandbox, last_release_wheel: Path) -> Pair:
    project = build_project_level(
        sandbox, "new-first", bakefile=PAIR_BAKEFILE, requirement=last_release_wheel
    )
    return Pair(project=project, env_version=wheel_version(last_release_wheel))


@pytest.fixture(scope="module")
def old_first(sandbox: StartupSandbox, last_release_wheel: Path) -> Pair:
    project = build_project_level(sandbox, "old-first", bakefile=PAIR_BAKEFILE)
    wrappers = build_release_wrappers(sandbox, last_release_wheel)
    return Pair(
        project=project,
        env_version=importlib.metadata.version("bakefile"),
        release_wrappers=wrappers,
    )


@pytest.fixture(params=["new_first", "old_first"])
def pair(request: pytest.FixtureRequest) -> Pair:
    return request.getfixturevalue(request.param)


def _ran_in_script_env(stdout: str, pair: Pair) -> None:
    lines = dict(line.split("=", 1) for line in stdout.splitlines() if "=" in line)
    assert lines["version"] == pair.env_version
    assert Path(lines["prefix"]).resolve() == (pair.project / ".venv").resolve()


def test_bake_reinvokes_into_a_script_env_of_another_version(pair: Pair, run_cell: RunCell) -> None:
    run = run_cell([pair.command("bake"), "where"], cwd=pair.project)

    assert run.result.returncode == 0, run.result.stderr
    _ran_in_script_env(run.result.stdout, pair)
    # what a release writes to the trace varies by version, so assert only the checkout's side
    checkout = "first" if pair.release_wrappers is None else "reinvoked"
    assert checkout in run.roles
    if pair.release_wrappers is None:
        reinvoke = [
            line["argv"]
            for line in run.events("subprocess", "first")
            if line["purpose"] == "reinvoke"
        ]
        assert len(reinvoke) == 1
        assert Path(reinvoke[0][0]).parent.parent.resolve() == (pair.project / ".venv").resolve()
        assert not run.events("command_start", "first")
    else:
        assert len(run.events("command_start", "reinvoked")) == 1
        assert not run.events("command_start", "first")


def test_bake_passes_the_exit_code_through_a_version_pair(pair: Pair, run_cell: RunCell) -> None:
    run = run_cell([pair.command("bake"), "fail"], cwd=pair.project)

    assert run.result.returncode == 3, run.result.stderr


def test_bakefile_prints_using_once_across_a_version_pair(pair: Pair, run_cell: RunCell) -> None:
    run = run_cell([pair.command("bakefile"), "env", "greeting"], cwd=pair.project)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(f"Using: {pair.project / 'bakefile.py'}") == 1
