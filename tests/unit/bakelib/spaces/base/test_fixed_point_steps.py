from collections.abc import Callable

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace, ManagedContentSpace
from bakelib.spaces.python.space import PythonSpace


class MarkerSpace(BaseSpace):
    def _echo(self, spot: str) -> Callable[[], object]:
        return lambda: self.ctx.run(f"echo {spot}")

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

    assert space._get_update_steps_before_upgrade() == {}
    assert space._get_update_steps_after_upgrade() == {}


def test_managed_content_fills_every_spot() -> None:
    space = ManagedContentSpace()

    assert list(space._get_update_steps_before_upgrade()) == ["managed-content-lock"]
    assert list(space._get_update_steps_after_upgrade()) == ["managed-content-refresh"]
