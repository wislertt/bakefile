from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import OptIn, SetupDevStep, SetupDevSteps
from tests.utils.stepped import SteppedSpace, plain_text, step_rows


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


class AccessSpace(SteppedSpace):
    access: bool = True
    acted: int = 0

    def _act(self) -> None:
        self.acted += 1

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return (
            super()
            ._get_setup_dev_steps(**options)
            .add(
                {
                    "access-a": SetupDevStep(
                        OptIn(check=lambda: self.access, action=self._act, command="setup-access"),
                        at="project",
                    )
                }
            )
        )


def _row(err: str, name: str) -> str:
    [row] = [row for row in step_rows(err) if row.split()[1] == name]
    return " ".join(row.split())


@pytest.mark.parametrize(
    ("access", "row"),
    [(True, "✓ access-a ready"), (False, "✓ access-a not set up, run `bake setup-access`")],
    ids=["present", "missing"],
)
def test_setup_dev_reports_an_opt_in_step_and_the_tally_passes(
    access: bool, row: str, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    space = AccessSpace(access=access)
    with real_ctx:
        space.setup_dev()

    assert _row(capsys.readouterr().err, "access-a") == row
    [entry] = real_ctx.summary.entries
    assert entry.severity == "success"
    assert plain_text(entry).startswith("setup-dev  6 passed, 1 not run  ")
    assert space.acted == 0


def test_setup_dev_dry_run_shows_what_an_opt_in_step_would_report(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    space = AccessSpace(access=False)
    with mock_ctx:
        space.setup_dev()

    err = strip_ansi(capsys.readouterr().err).splitlines()
    assert err[-2:] == ["● access-a", "● not set up, run `bake setup-access`"]
    assert space.acted == 0
    assert mock_ctx.summary.entries == ()


class DroppedSpace(AccessSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return super()._get_setup_dev_steps(**options).remove("access-a")


class ReplacedSpace(AccessSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        opt_in = OptIn(check=lambda: True, action=self._act, command="setup-access")
        return super()._get_setup_dev_steps(**options).replace("access-a", run=opt_in)


class PlainSpace(AccessSpace):
    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        return super()._get_setup_dev_steps(**options).replace("access-a", run=self._act)


def test_a_project_drops_an_opt_in_step_by_name(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        DroppedSpace().setup_dev()

    assert "access-a" not in capsys.readouterr().err
    [entry] = real_ctx.summary.entries
    assert plain_text(entry).startswith("setup-dev  5 passed, 1 not run  ")


def test_a_project_replaces_an_opt_in_steps_check_by_name(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with real_ctx:
        ReplacedSpace(access=False).setup_dev()

    assert _row(capsys.readouterr().err, "access-a") == "✓ access-a ready"


def test_replacing_an_opt_in_steps_run_with_a_function_makes_it_a_normal_step(
    real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    space = PlainSpace(access=False)
    with real_ctx:
        space.setup_dev()

    assert _row(capsys.readouterr().err, "access-a") == "✓ access-a"
    assert space.acted == 1


@pytest.mark.parametrize(
    ("access", "line"),
    [(True, "✓ access-a  ready"), (False, "- access-a  not set up, run `bake setup-access`")],
    ids=["present", "missing"],
)
def test_check_setup_dev_reports_an_opt_in_step_without_failing(
    access: bool, line: str, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    space = AccessSpace(access=access)
    with mock_ctx:
        space.check_setup_dev(fast=2)

    assert line in strip_ansi(capsys.readouterr().err).splitlines()
    assert space.acted == 0
