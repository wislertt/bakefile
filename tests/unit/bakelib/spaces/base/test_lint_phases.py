from pathlib import Path

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseSpace,
    GitHubActionsSpace,
    LintSteps,
    MintlifySpace,
    NpmSpace,
    PreCommitSpace,
    PythonSpace,
    RustSpace,
)
from tests.utils.misc import write_pyproject
from tests.utils.stepped import (
    BOTH_ORDERS,
    ConfiguredDvcSpace,
    ManagedPythonSpace,
    ManagedSpace,
    MarkerSpace,
    documented_lint_steps,
    plan_rows,
    standalone_bakefile,
)

OXFMT_CMD = 'oxfmt --no-error-on-unmatched-pattern "**/'
RUFF_FORMAT_CMD = "ruff format"
RUFF_CHECK_CMD = "ruff check --no-fix"
TY_CMD = "ty check"
DOC = "docs/site/bakelib/spaces.mdx"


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


def test_oxfmt_leaves_the_mise_lock_dependency_folders_alone(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(BaseSpace(), mock_ctx, capsys)

    oxfmt_line = next(line for line in err.splitlines() if OXFMT_CMD in line)
    assert oxfmt_line.rstrip().endswith('"!**/.mise/locks/**" --check')


@BOTH_ORDERS
def test_lint_runs_a_step_at_an_added_phase_between_its_neighbours(
    space: type[BaseSpace], mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    err = _lint_err(space(), mock_ctx, capsys)

    assert err.index(RUFF_CHECK_CMD) < err.index("echo after-format") < err.index(TY_CMD)
    assert err.index("echo after-format") < err.index("echo check")


def test_lint_runs_steps_of_one_phase_in_declared_order_unless_one_waits(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class Placed(MarkerSpace):
        def _get_lint_steps(self, **options: object) -> LintSteps:
            steps = super()._get_lint_steps(**options)
            steps.add({"last": self._echo_step("last"), "placed": self._echo_step("placed")})
            return steps.extend("marker-check", after="placed")

    err = _lint_err(Placed(), mock_ctx, capsys)

    assert err.index("echo placed") < err.index("echo check") < err.index("echo last")


def test_base_space_has_no_before_format_hook() -> None:
    assert not hasattr(BaseSpace, "_get_lint_steps_before_format")


def test_lint_checks_managed_content_drift_before_any_formatter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    with mock_ctx, pytest.raises(typer.Exit) as exc_info:
        ManagedPythonSpace().lint()

    assert exc_info.value.exit_code == 1
    err = strip_ansi(capsys.readouterr().err)
    assert err.index("oxfmt.config.ts: drift") < err.index(OXFMT_CMD)


FAST_PRE_FORMAT = ("pre-format", "fast", "batch")
FAST_FORMAT = ("format", "fast", "alone")
FAST_CHECK = ("check", "fast", "batch")
SLOW_CHECK = ("check", "slow", "batch")
# alone: git hooks write files
HOOKS_STEP = {"pre-commit": ("format", "slow", "alone")}
BASE_STEPS = {
    "expired-migrations": FAST_PRE_FORMAT,
    "pending-migrations": FAST_PRE_FORMAT,
    "uv-lock": FAST_FORMAT,
    "oxfmt": FAST_FORMAT,
    "toml-sort-mise": FAST_FORMAT,
    "release-age": FAST_CHECK,
}
# alone: it rewrites bake.lock, which pending-migrations reads beside it
MANAGED_STEPS = {**BASE_STEPS, "managed-content-drift": ("pre-format", "fast", "alone")}
# parallel, but alone in its phase, so it has no bracket
LONE_CHECK = {"release-age": ("check", "fast", "alone")}
AUDITED_SPACES = [
    (BaseSpace, {**BASE_STEPS, **LONE_CHECK}),
    (ManagedSpace, {**MANAGED_STEPS, **LONE_CHECK}),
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
        {**BASE_STEPS, "arbitre": FAST_CHECK, "arbitre-online": SLOW_CHECK},
    ),
    (MintlifySpace, {**BASE_STEPS, "docs-check": SLOW_CHECK}),
    (PreCommitSpace, {**BASE_STEPS, **LONE_CHECK, **HOOKS_STEP}),
    (ConfiguredDvcSpace, {**MANAGED_STEPS, **HOOKS_STEP, "dvc-check": SLOW_CHECK}),
]
AUDITED = pytest.mark.parametrize(
    ("space", "expected"),
    AUDITED_SPACES,
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)


@AUDITED
def test_built_in_lint_steps_have_the_audited_phase_tier_and_batch(
    space: type[BaseSpace],
    expected: dict[str, tuple[str, str, str]],
    mock_ctx: Context,
    capsys: pytest.CaptureFixture,
) -> None:
    with mock_ctx:
        space().lint(plan=True)

    out = capsys.readouterr().out
    assert plan_rows(out) == expected
    assert "LOCK" not in out


@AUDITED
def test_built_in_lint_steps_are_listed_in_the_spaces_doc_tables(
    space: type[BaseSpace], expected: dict[str, tuple[str, str, str]]
) -> None:
    documented = documented_lint_steps()
    for name, (phase, tier, _) in expected.items():
        doc_phase, doc_tiers = documented.get(name, (None, set()))
        assert doc_phase == phase, f"{name}: add it to the {phase} row in {DOC}"
        assert tier in doc_tiers, f"{name}: add it to the {tier} steps of {space.__name__} in {DOC}"


@pytest.mark.parametrize("standalone", [True, False])
def test_the_pep723_bakefile_step_is_planned_only_for_a_bakefile_with_pep723_metadata(
    standalone: bool, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx, standalone_bakefile(mock_ctx, standalone):
        BaseSpace().lint(plan=True)

    assert ("pep723-bakefile-lint" in capsys.readouterr().out) is standalone
