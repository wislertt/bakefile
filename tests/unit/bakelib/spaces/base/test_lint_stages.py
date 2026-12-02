from pathlib import Path

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseSpace,
    DvcSpace,
    GitHubActionsSpace,
    LintStage,
    LintStep,
    LintSteps,
    ManagedContentSpace,
    MintlifySpace,
    NpmSpace,
    PythonSpace,
    RustSpace,
)

OXFMT_CMD = 'oxfmt "**/'
RUFF_FORMAT_CMD = "ruff format"
RUFF_CHECK_CMD = "ruff check --fix"
TY_CMD = "ty check"


class MarkerSpace(BaseSpace):
    def _echo_step(self, spot: str, priority: int | None = None) -> LintStep:
        return LintStep(lambda: self.ctx.run(f"echo {spot}"), tier="fast", priority=priority)

    def _get_lint_steps(self) -> LintSteps:
        return (
            super()
            ._get_lint_steps()
            .add(
                {
                    "marker-check": self._echo_step("check"),
                    "marker-after-format": self._echo_step("after-format", LintStage.FORMAT + 5),
                    "marker-pre-format": self._echo_step("pre-format", LintStage.PRE_FORMAT),
                }
            )
        )


class MarkerFirst(MarkerSpace, PythonSpace): ...


class MarkerAfterStack(PythonSpace, MarkerSpace): ...


BOTH_ORDERS = pytest.mark.parametrize(
    "space", [MarkerFirst, MarkerAfterStack], ids=["marker-first", "marker-after-stack"]
)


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
def test_lint_runs_a_step_without_a_priority_after_every_formatter(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(space(), mock_ctx, capsys)

    assert err.index(OXFMT_CMD) < err.index(RUFF_CHECK_CMD) < err.index("echo check")


@BOTH_ORDERS
def test_lint_runs_a_step_placed_past_a_stage_between_that_stage_and_the_next(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(space(), mock_ctx, capsys)

    assert err.index(RUFF_CHECK_CMD) < err.index("echo after-format") < err.index(TY_CMD)
    assert err.index("echo after-format") < err.index("echo check")


def test_lint_runs_steps_of_one_priority_in_collection_order(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Placed(MarkerSpace):
        def _get_lint_steps(self) -> LintSteps:
            steps = super()._get_lint_steps()
            steps.add({"last": self._echo_step("last")})
            steps.add({"placed": self._echo_step("placed")}, before="marker-check")
            return steps

    err = _lint_err(Placed(), mock_ctx, capsys)

    assert err.index("echo placed") < err.index("echo check") < err.index("echo last")


def test_lint_runs_a_hook_that_returns_a_plain_dict(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class PlainDict(MarkerSpace):
        def _get_lint_steps(self) -> LintSteps:
            return {  # ty: ignore[invalid-explicit-return]
                "late": self._echo_step("late"),
                "early": self._echo_step("early", LintStage.PRE_FORMAT),
            }

    err = _lint_err(PlainDict(), mock_ctx, capsys)

    assert err.index("echo early") < err.index("echo late")


def test_base_space_has_no_before_format_hook() -> None:
    assert not hasattr(BaseSpace, "_get_lint_steps_before_format")


class ManagedFirst(ManagedContentSpace, PythonSpace): ...


class ManagedAfterStack(PythonSpace, ManagedContentSpace): ...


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


class ConfiguredDvcSpace(DvcSpace):
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"


FAST_PRE_FORMAT = ("fast", "PRE_FORMAT", "parallel")
FAST_FORMAT = ("fast", "FORMAT", "alone")
FAST_CHECK = ("fast", "CHECK", "parallel")
SLOW_CHECK = ("slow", "CHECK", "parallel")
BASE_STEPS = {
    "expired-migrations": FAST_PRE_FORMAT,
    "pending-migrations": FAST_PRE_FORMAT,
    "oxfmt": FAST_FORMAT,
    "toml-sort-mise": FAST_FORMAT,
    "bakefile-lint": FAST_FORMAT,
}
MANAGED_STEPS = {**BASE_STEPS, "managed-content-drift": FAST_PRE_FORMAT}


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
                "clippy": SLOW_CHECK,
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
        (MintlifySpace, {**BASE_STEPS, "docs-check": SLOW_CHECK}),
        (ConfiguredDvcSpace, {**MANAGED_STEPS, "dvc-check": FAST_CHECK}),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_built_in_lint_steps_have_the_audited_tier_stage_and_parallel_flag(
    space: type[BaseSpace],
    expected: dict[str, tuple[str, str, str]],
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space().lint(plan=True)
        # --plan has no column for the flag: it never changes the order
        steps = space()._get_lint_steps()

    rows = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert rows[0] == ["STEP", "TIER", "PRIORITY", "STAGE", "SELECTED"]
    assert {
        name: (tier, stage, "parallel" if steps[name].parallel else "alone")
        for name, tier, _, stage, _ in rows[1:]
    } == expected
