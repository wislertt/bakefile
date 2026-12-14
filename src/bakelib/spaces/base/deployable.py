from typing import Unpack

from bake import Step, SteppedOptions, Steps, command, console, stepped_command
from bakelib._params import (
    BdVersionOption,
    BuildVersionOption,
    CheckDeployVersionOption,
    DeployVersionOption,
)
from bakelib.spaces.base._build import _BuildSpace

NO_CHECKS = "No checks for this project."


# the two kinds share commands but not builder signatures, so neither subclasses the other
class _DeployableSpace(_BuildSpace):
    service_name: str | None = None

    @stepped_command(help="Deploy the project", fail_fast=True)
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps()

    @stepped_command(help="Build, then deploy the project", fail_fast=True)
    def bd(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.build(), self.deploy())

    @stepped_command(help="Check that the deployment succeeded and is healthy")
    def check_deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._or_no_checks(Steps())

    @command(help="Destroy the project")
    def destroy(self) -> None:
        self._command_not_available("destroy")

    def _or_no_checks(self, steps: Steps[Step]) -> Steps[Step]:
        # a step, not a print in the body: the body also runs at --plan and inside a join
        if steps:
            return steps
        return steps.add(
            {
                "no-checks": Step(
                    lambda: console.echo(NO_CHECKS), help="Stands in while there are no checks"
                )
            }
        )


class BaseDeployableSpace(_DeployableSpace):
    def build(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_build_steps()

    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_deploy_steps()

    def bd(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.build(), self.deploy())

    def check_deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._or_no_checks(self._get_check_deploy_steps())

    def _get_build_steps(self) -> Steps[Step]:
        return self._get_stack_build_steps()

    def _get_deploy_steps(self) -> Steps[Step]:
        return Steps()

    def _get_check_deploy_steps(self) -> Steps[Step]:
        return Steps()


def _no_steps(version: str | None) -> Steps[Step]:
    _ = version
    return Steps()


class BaseVersionedDeployableSpace(_DeployableSpace):
    def build(self, version: BuildVersionOption = None, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version))

    def deploy(
        self, version: DeployVersionOption = None, **_: Unpack[SteppedOptions]
    ) -> Steps[Step]:
        return self._get_deploy_steps(version=self._resolve_deploy_version(version))

    def bd(self, version: BdVersionOption = None, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        resolved = self._determine_new_version(version)
        return Steps.join(self.build(resolved), self.deploy(resolved))

    def check_deploy(
        self, version: CheckDeployVersionOption = None, **_: Unpack[SteppedOptions]
    ) -> Steps[Step]:
        return self._or_no_checks(
            self._get_check_deploy_steps(self._determine_new_version(version))
        )

    def _resolve_deploy_version(self, version: str | None) -> str | None:
        return None if version is None else self._determine_new_version(version)

    def _get_build_steps(self, version: str) -> Steps[Step]:
        _ = version
        return self._get_stack_build_steps()

    def _get_deploy_steps(self, *, version: str | None = None) -> Steps[Step]:
        return _no_steps(version)

    def _get_check_deploy_steps(self, version: str) -> Steps[Step]:
        return _no_steps(version)
