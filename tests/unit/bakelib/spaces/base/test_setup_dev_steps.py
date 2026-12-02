from collections.abc import Callable
from pathlib import Path
from unittest.mock import PropertyMock, patch

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace, ManagedContentSpace
from bakelib.spaces.python.space import PythonSpace

UV_SYNC = "uv sync --all-extras --all-groups --frozen"


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _setup_dev_err(
    space: BaseSpace, mock_ctx: Context, capsys: pytest.CaptureFixture, *, standalone: bool = False
) -> str:
    with (
        mock_ctx,
        patch.object(
            type(mock_ctx.obj),
            "is_standalone_bakefile",
            new_callable=PropertyMock,
            return_value=standalone,
        ),
    ):
        space.setup_dev(fast=2)
    return strip_ansi(capsys.readouterr().err)


def test_setup_dev_steps_are_named_in_run_order() -> None:
    assert list(PythonSpace()._get_setup_dev_steps()) == [
        "clean",
        "pre-commit-install",
        "bakefile-sync",
        "install-dependencies",
    ]


def test_before_clean_steps_come_first_in_setup_dev_steps() -> None:
    class Managed(PythonSpace, ManagedContentSpace): ...

    steps = list(Managed()._get_setup_dev_steps())
    assert steps.index("managed-content-sync") < steps.index("clean")


def test_setup_dev_runs_its_steps_in_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _setup_dev_err(PythonSpace(), mock_ctx, capsys, standalone=True)
    assert (
        err.index("Cleaning")
        < err.index("pre-commit install")
        < err.index("bakefile sync --frozen")
        < err.index(UV_SYNC)
    )


def test_bakefile_sync_step_skips_a_bakefile_that_is_not_standalone(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    assert "bakefile sync" not in _setup_dev_err(PythonSpace(), mock_ctx, capsys)


class NoPreCommitSpace(PythonSpace):
    def _get_setup_dev_steps(self) -> dict[str, Callable[[], object]]:
        steps = super()._get_setup_dev_steps()
        del steps["pre-commit-install"]
        return steps


def test_a_repo_drops_a_setup_dev_step_by_name(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _setup_dev_err(NoPreCommitSpace(), mock_ctx, capsys)
    assert "pre-commit install" not in err
    assert "Cleaning" in err
    assert UV_SYNC in err


class OwnCleanSpace(PythonSpace):
    def _get_setup_dev_steps(self) -> dict[str, Callable[[], object]]:
        return {**super()._get_setup_dev_steps(), "clean": lambda: self.ctx.run("echo own-clean")}


def test_a_repo_replaces_a_setup_dev_step_by_name_in_place(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _setup_dev_err(OwnCleanSpace(), mock_ctx, capsys)
    assert "Cleaning" not in err
    assert err.index("echo own-clean") < err.index("pre-commit install")
