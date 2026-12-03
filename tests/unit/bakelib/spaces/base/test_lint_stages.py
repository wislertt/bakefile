from pathlib import Path

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseSpace,
    GitHubActionsSpace,
    LintSteps,
    ManagedContentSpace,
    MintlifySpace,
    NpmSpace,
    PythonSpace,
    RustSpace,
)
from tests.utils.stepped import (
    BOTH_ORDERS,
    ConfiguredDvcSpace,
    ManagedAfterStack,
    ManagedFirst,
    MarkerSpace,
    standalone_bakefile,
)

OXFMT_CMD = 'oxfmt "**/'
RUFF_FORMAT_CMD = "ruff format"
RUFF_CHECK_CMD = "ruff check --fix"
TY_CMD = "ty check"


def _lint_err(space: BaseSpace, mock_ctx: Context, capsys: pytest.CaptureFixture) -> str:
    with mock_ctx:
        space.lint()
    return strip_ansi(capsys.readouterr().err)


@BOTH_ORDERS
def test_lint_runs_a_pre_format_step_before_any_formatter(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(space(), mock_ctx, capsys)

    assert err.index("echo pre-format") < err.index(OXFMT_CMD) < err.index(RUFF_FORMAT_CMD)


@BOTH_ORDERS
def test_lint_runs_a_check_step_after_every_formatter(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(space(), mock_ctx, capsys)

    assert err.index(OXFMT_CMD) < err.index(RUFF_CHECK_CMD) < err.index("echo check")


@BOTH_ORDERS
def test_lint_runs_a_step_at_an_added_checkpoint_between_its_neighbours(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(space(), mock_ctx, capsys)

    assert err.index(RUFF_CHECK_CMD) < err.index("echo after-format") < err.index(TY_CMD)
    assert err.index("echo after-format") < err.index("echo check")


def test_lint_runs_steps_of_one_checkpoint_in_declared_order_unless_one_waits(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Placed(MarkerSpace):
        def _get_lint_steps(self) -> LintSteps:
            steps = super()._get_lint_steps()
            steps.add({"last": self._echo_step("last"), "placed": self._echo_step("placed")})
            return steps.extend("marker-check", after="placed")

    err = _lint_err(Placed(), mock_ctx, capsys)

    assert err.index("echo placed") < err.index("echo check") < err.index("echo last")


def test_base_space_has_no_before_format_hook() -> None:
    assert not hasattr(BaseSpace, "_get_lint_steps_before_format")


@pytest.mark.parametrize(
    "space", [ManagedFirst, ManagedAfterStack], ids=["managed-first", "managed-after-stack"]
)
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
    assert err.index("oxfmt.config.ts: drift") < err.index(OXFMT_CMD)


FAST_PRE_FORMAT = ("pre-format", "fast", "batch")
FAST_FORMAT = ("format", "fast", "alone")
FAST_CHECK = ("check", "fast", "batch")
SLOW_CHECK = ("check", "slow", "batch")
BASE_STEPS = {
    "expired-migrations": FAST_PRE_FORMAT,
    "pending-migrations": FAST_PRE_FORMAT,
    "oxfmt": FAST_FORMAT,
    "toml-sort-mise": FAST_FORMAT,
}
MANAGED_STEPS = {**BASE_STEPS, "managed-content-drift": FAST_PRE_FORMAT}
BRACKETS = {"\u250c", "\u2502", "\u2514", "/", "|", "\\"}


def _plan_rows(out: str) -> dict[str, tuple[str, str, str]]:
    lines = strip_ansi(out).splitlines()
    assert lines[0].split() == ["TIERS", "\u25cf", "fast", "\u25cb", "slow"]
    assert lines[2].split() == ["CHECKPOINT", "STEP", "TIER", "WAITS", "FOR", "SELECTED"]
    rows: dict[str, tuple[str, str, str]] = {}
    checkpoint = ""
    for line in lines[3:]:
        cells = line.split()
        if not line.startswith(" "):
            checkpoint, *cells = cells
        runs = "batch" if cells[0] in BRACKETS else "alone"
        name, tier, waits, _ = cells[1:] if runs == "batch" else cells
        assert waits == "-"
        rows[name] = (checkpoint, tier, runs)
    return rows


@pytest.mark.parametrize(
    ("space", "expected"),
    [
        (BaseSpace, BASE_STEPS),
        (ManagedContentSpace, MANAGED_STEPS),
        (
            PythonSpace,
            {
                **BASE_STEPS,
                "toml-sort-pyproject": FAST_FORMAT,
                "ruff-format": FAST_FORMAT,
                "ruff-check": FAST_FORMAT,
                "ty": FAST_CHECK,
                "deptry": FAST_CHECK,
            },
        ),
        (
            RustSpace,
            {
                **BASE_STEPS,
                "cargo-sort": FAST_FORMAT,
                "cargo-fmt": FAST_FORMAT,
                # parallel, but alone in its checkpoint, so it has no bracket
                "clippy": ("check", "slow", "alone"),
            },
        ),
        (
            NpmSpace,
            {
                **BASE_STEPS,
                "stray-lockfiles": FAST_CHECK,
                "lint-script": FAST_FORMAT,
                "typecheck-script": FAST_CHECK,
            },
        ),
        (
            GitHubActionsSpace,
            {**MANAGED_STEPS, "jactionlint": FAST_CHECK, "jactionlint-online": SLOW_CHECK},
        ),
        (MintlifySpace, {**BASE_STEPS, "docs-check": ("check", "slow", "alone")}),
        (ConfiguredDvcSpace, {**MANAGED_STEPS, "dvc-check": ("check", "fast", "alone")}),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_built_in_lint_steps_have_the_audited_checkpoint_tier_and_batch(
    space: type[BaseSpace],
    expected: dict[str, tuple[str, str, str]],
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space().lint(plan=True)

    out = capsys.readouterr().out
    assert _plan_rows(out) == expected
    assert "LOCK" not in out


@pytest.mark.parametrize("standalone", [True, False])
def test_the_pep723_bakefile_step_is_planned_only_for_a_bakefile_with_pep723_metadata(
    standalone: bool, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, standalone_bakefile(mock_ctx, standalone):
        BaseSpace().lint(plan=True)

    assert ("pep723-bakefile-lint" in capsys.readouterr().out) is standalone
