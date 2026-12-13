from typing import Unpack

from bake import Step, SteppedOptions, Steps, stepped_command

from .space import BaseSpace


# a stack Space adds its build steps here, so they join every Deployable's build in any MRO order
class _BuildSpace(BaseSpace):
    @stepped_command(help="Build the project", fail_fast=True)
    def build(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_stack_build_steps()

    def _get_stack_build_steps(self) -> Steps[Step]:
        return Steps()
