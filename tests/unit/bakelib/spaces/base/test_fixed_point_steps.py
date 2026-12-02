from collections.abc import Callable
from pathlib import Path

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace, LintStep, ManagedContentSpace
from bakelib.spaces.python.space import PythonSpace

OXFMT_CMD = 'oxfmt "**/'


class MarkerSpace(BaseSpace):
    def _echo(self, spot: str) -> Callable[[], object]:
        return lambda: self.ctx.run(f"echo {spot}")

    def _get_lint_steps_before_format(self) -> dict[str, LintStep]:
        return {
            **super()._get_lint_steps_before_format(),
            "marker": LintStep(self._echo("before-format"), tier="fast"),
        }

    def _get_setup_dev_steps_before_clean(self) -> dict[str, Callable[[], object]]:
        return {**super()._get_setup_dev_steps_before_clean(), "marker": self._echo("before-clean")}

    def _get_update_steps_before_upgrade(self) -> dict[str, Callable[[], object]]:
        return {
            **super()._get_update_steps_before_upgrade(),
            "marker": self._echo("before-upgrade"),
        }

    def _get_update_steps_after_upgrade(self) -> dict[str, Callable[[], object]]:
        return {
            **super()._get_update_steps_after_upgrade(),
            "marker": self._echo("after-upgrade"),
        }


class MarkerFirst(MarkerSpace, PythonSpace): ...


class MarkerAfterStack(PythonSpace, MarkerSpace): ...


BOTH_ORDERS = pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)


@BOTH_ORDERS
def test_lint_runs_the_before_format_step_before_any_formatter(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        space().lint()

    err = strip_ansi(capsys.readouterr().err)
    assert err.index("echo before-format") < err.index(OXFMT_CMD) < err.index("ruff format")


@BOTH_ORDERS
def test_before_format_step_is_named_in_lint_steps(space: type[BaseSpace]) -> None:
    steps = list(space()._get_lint_steps())

    assert steps.index("marker") < steps.index("oxfmt")


@BOTH_ORDERS
def test_setup_dev_runs_the_before_clean_step_before_cleaning(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        space().setup_dev(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert err.index("echo before-clean") < err.index("Cleaning") < err.index("pre-commit install")


@BOTH_ORDERS
def test_update_runs_the_before_upgrade_step_before_any_upgrade(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        space().update(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert err.index("echo before-upgrade") < err.index("pre-commit autoupdate")
    assert "echo after-upgrade" not in err


@BOTH_ORDERS
def test_post_update_runs_the_after_upgrade_step(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        space().post_update()

    assert "echo after-upgrade" in strip_ansi(capsys.readouterr().err)


def test_bare_base_space_fills_no_spot() -> None:
    space = BaseSpace()

    assert space._get_lint_steps_before_format() == {}
    assert space._get_setup_dev_steps_before_clean() == {}
    assert space._get_update_steps_before_upgrade() == {}
    assert space._get_update_steps_after_upgrade() == {}


def test_managed_content_fills_every_spot() -> None:
    space = ManagedContentSpace()

    assert list(space._get_lint_steps_before_format()) == ["managed-content-drift"]
    assert list(space._get_setup_dev_steps_before_clean()) == ["managed-content-sync"]
    assert list(space._get_update_steps_before_upgrade()) == ["managed-content-lock"]
    assert list(space._get_update_steps_after_upgrade()) == ["managed-content-refresh"]


class ManagedFirst(ManagedContentSpace, PythonSpace): ...


class ManagedAfterStack(PythonSpace, ManagedContentSpace): ...


MANAGED_BOTH_ORDERS = pytest.mark.parametrize(
    "space", [ManagedFirst, ManagedAfterStack], ids=["managed-first", "managed-after-stack"]
)


@MANAGED_BOTH_ORDERS
def test_lint_checks_managed_content_drift_before_any_formatter(
    space: type[BaseSpace],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.chdir(tmp_path)
    with mock_ctx, pytest.raises(typer.Exit) as exc_info:
        space().lint()

    assert exc_info.value.exit_code == 1
    err = strip_ansi(capsys.readouterr().err)
    assert "oxfmt.config.ts: drift" in err
    assert OXFMT_CMD not in err


@MANAGED_BOTH_ORDERS
def test_setup_dev_syncs_managed_content_before_cleaning(
    space: type[BaseSpace],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.chdir(tmp_path)
    with mock_ctx:
        space().setup_dev(fast=2)

    err = strip_ansi(capsys.readouterr().err)
    assert err.index("would write oxfmt.config.ts") < err.index("Cleaning")
    assert list(tmp_path.iterdir()) == []
