from typing import Unpack

from bake import SteppedOptions, stepped_command
from bakelib._params import DurationsOption
from bakelib.spaces.base import BaseSpace, TestSteps

QUICK_TIER = "quick"
UNIT_TIER = "unit"


class QuickTestSpace(BaseSpace):
    @stepped_command(
        help="Run tests (quick by default; -s runs all unit, -ss adds integration, -a runs all)",
        fail_fast=True,
    )
    def test(self, durations: DurationsOption = None, **_: Unpack[SteppedOptions]) -> TestSteps:
        steps = super().test(durations=durations)
        steps.add_tier(QUICK_TIER, before=UNIT_TIER).set_default_tier(QUICK_TIER)
        for name, step in list(steps.items()):
            if UNIT_TIER in step.tiers:
                steps.replace(name, tier=(QUICK_TIER, *step.tiers))
        for name, run in self._get_quick_tests(durations=durations).items():
            # replace names a step that is not there
            own = steps[name].run_by_tier if name in steps else {}
            steps.replace(name, run_by_tier={**own, QUICK_TIER: run})
        return steps
