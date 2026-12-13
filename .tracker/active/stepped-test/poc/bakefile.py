# PROTOTYPE, throwaway: compares CLI shapes for a stepped `test`. Not production code.
# Shape A: `bake test` + stepped flags (-s, -a, --tier).
# Shape B: shortcuts test-integration / test-e2e / test-all over the same collection.
# `interactive=True` on the test steps stands in for Q3's "show output on pass" field.
# ---- PROTOTYPE monkeypatch: lets Step(tier=...) take a tuple of tiers (Q7) ----
import dataclasses
from typing import Unpack

import bake.steps.runner as _runner
import bake.steps.steps as _steps
from bake import Bakebook, Step, SteppedOptions, Steps, command, stepped_command
from bake._params import PlanOption

_orig_check, _orig_plan, _orig_row = (
    _steps._check_setting,
    _runner._plan_by_phase,
    _runner._plan_row,
)


def _check_setting(kind, step, value, names, **kw):
    for one in value if isinstance(value, tuple) else (value,):
        _orig_check(kind, step, one, names, **kw)


def _plan_by_phase(steps, *, tiers=None, include=None, exclude=None):
    planned = _orig_plan(steps, tiers=tiers, include=include, exclude=exclude)
    out = []
    for item in planned:
        if isinstance(item.step.tier, tuple):
            kept = (
                tiers is None
                or any(t in tiers for t in item.step.tier)
                or _runner._matches(item.name, include or [])
            )
            item = dataclasses.replace(
                item,
                selected=kept and not _runner._matches(item.name, exclude or []),
                tier_left_out=not kept,
            )
        out.append(item)
    return out


def _plan_row(item, *args):
    if isinstance(item.step.tier, tuple):
        item = dataclasses.replace(
            item, step=dataclasses.replace(item.step, tier=", ".join(item.step.tier))
        )
    return _orig_row(item, *args)


_steps._check_setting = _check_setting  # ty: ignore[invalid-assignment]  # PoC: untyped stand-ins for bake internals
_runner._plan_by_phase = _plan_by_phase  # ty: ignore[invalid-assignment]  # PoC: untyped stand-ins for bake internals
_runner._plan_row = _plan_row  # ty: ignore[invalid-assignment]  # PoC: untyped stand-ins for bake internals
# ---- end monkeypatch ----

TIERS = ("unit", "integration", "e2e")


def fake(runner: str, tests: list[str], cov: bool = True) -> str:
    return " ".join(["./fake.sh", f"'{runner}'", *(["--cov"] if cov else []), *tests])


class Poc(Bakebook):
    def _get_test_steps(self) -> Steps[Step]:
        run = self.ctx.run
        return Steps(
            {
                "maturin-develop": Step(
                    lambda: run(
                        "sleep 0.5 && echo 'Compiling zerv v0.1.0 ... (200 lines of cargo log)'"
                    ),
                    at="prepare",
                    tier=("unit", "integration", "e2e"),  # ty: ignore[invalid-argument-type]  # PoC: the monkeypatch above accepts a tuple
                    help="Build the python extension the python tests import",
                ),
                "rust-unit": Step(
                    lambda: run(fake("cargo test", ["tests::parse", "tests::bump"], cov=False)),
                    at="test",
                    tier="unit",
                    interactive=True,
                ),
                "py-unit": Step(
                    lambda: run(
                        fake(
                            "pytest tests/unit",
                            ["test_cli.py::test_version", "test_cli.py::test_flow"],
                        )
                    ),
                    at="test",
                    tier="unit",
                    interactive=True,
                ),
                "py-integration": Step(
                    lambda: run(
                        "./needs-build.sh && "
                        + fake("pytest tests/integration", ["test_git.py::test_real_repo"])
                    ),
                    at="test",
                    tier="integration",
                    interactive=True,
                ),
                "e2e": Step(
                    lambda: run(
                        fake("pytest tests/e2e", ["test_publish.py::test_dry_run"], cov=False)
                    ),
                    at="test",
                    tier="e2e",
                    interactive=True,
                ),
            },
            phases=("prepare", "test"),
            tiers=TIERS,
            default_tier="unit",
        )

    def _build_marks_built(self, steps: Steps[Step]) -> Steps[Step]:
        # the fake build leaves a marker the fake integration test checks
        return steps.replace(
            "maturin-develop",
            run=lambda: self.ctx.run("./fake-build.sh"),
        )

    # Shape A
    @stepped_command(
        help="Run tests (unit by default; -s adds integration, -a runs all)", fail_fast=True
    )
    def test(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._build_marks_built(self._get_test_steps())

    # Shape B: plain aliases for `test --tier X` / `test -a`
    @command(name="test-integration", help="Run integration tests (= test --tier integration)")
    def test_integration(self, plan: PlanOption = False) -> None:
        self.test(tier=["integration"], plan=plan)

    @command(name="test-e2e", help="Run end-to-end tests (= test --tier e2e)")
    def test_e2e(self) -> None:
        self.test(tier=["e2e"])

    @command(name="test-all", help="Run every test tier (= test -a)")
    def test_all(self) -> None:
        self.test(all_tiers=True)


bakebook = Poc()
