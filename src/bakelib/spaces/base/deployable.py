import dataclasses
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, Self, Unpack

from bake import Step, SteppedOptions, Steps, command, console, stepped_command
from bake.steps.steps import StepsError
from bakelib._params import (
    BdVersionOption,
    BuildVersionOption,
    CheckDeployVersionOption,
    DeployVersionOption,
)
from bakelib.spaces.base._build import _BuildSpace
from bakelib.spaces.base.space import BaseSpace
from bakelib.utils.repo_root import folder_in_repo

NO_CHECKS = "No checks for this project."
NO_CHECKS_STEP = "no-checks"
PRE_DEPLOY_PHASE = "pre-deploy"
DEPLOY_PHASE = "deploy"
POST_DEPLOY_PHASE = "post-deploy"
# the tiers too, so a CI job runs one phase with --tier
DEPLOY_PHASES = (PRE_DEPLOY_PHASE, DEPLOY_PHASE, POST_DEPLOY_PHASE)
DEFAULT_ENV = "default"
DEFAULT_UNIT = "default"
ENV_UNIT = "env"
DeployCommand = Literal["deploy", "check-deploy"]


class _DeploySteps(Steps[Step]):
    def add(self, steps: Mapping[str, Step]) -> Self:
        return super().add({name: _placed(step) for name, step in steps.items()})

    def replace(self, name: str, step: Step | None = None, /, **changes: Any) -> Self:
        if step is None and changes:
            current = self._require(name)
            if "at" in changes and current.tier == current.at:
                changes = {"tier": None, **changes}
            step, changes = dataclasses.replace(current, **changes), {}
        return super().replace(name, _placed(step) if step else None, **changes)


def _placed(step: Step) -> Step:
    at = step.at or DEPLOY_PHASE
    fills_tier = step.tier is None and at in DEPLOY_PHASES and not step.companion
    return dataclasses.replace(step, at=at, tier=at if fills_tier else step.tier)


def _deploy_steps() -> Steps[Step]:
    return _DeploySteps(phases=DEPLOY_PHASES, tiers=DEPLOY_PHASES, default_tier=POST_DEPLOY_PHASE)


# where bake edits a builder's steps, before the stepped command checks what it returned
def require_steps(steps: object, command: DeployCommand) -> None:
    if not isinstance(steps, Steps):
        raise StepsError(
            f"The builder of {command!r} returned {type(steps).__name__}: it must return Steps."
        )


def deploy_unit(service_name: str | None, *, has_env: bool, folder: str = "") -> str:
    if service_name:
        return service_name
    if folder:
        return folder
    return ENV_UNIT if has_env else DEFAULT_UNIT


# no unit, Env, version, kind or Registry holds "~", so only the unit's "/" adds one
NAME_SEPARATOR = "~"


# a file or artifact name cannot hold "/"
def deploy_unit_in_name(unit: str) -> str:
    return unit.replace("/", NAME_SEPARATOR)


# a base of RootDeployEventsSpace and _DeployableSpace, so the deployable override wins in any order
class _DeployUnitSpace(BaseSpace):
    service_name: str | None = None

    # named_only: a root that only runs its SubBakebooks keeps just a unit it names
    def _get_own_deploy_units(self, *, named_only: bool = False) -> set[str]:
        if named_only and not self.service_name:
            return set()
        return {deploy_unit(self.service_name, has_env=False)}

    # here, not on the root's Space, so a deployable's check-deploy wins in any base order
    @stepped_command(help="Check that the deployed units are healthy")
    def check_deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._root_check_deploy()

    def _root_check_deploy(self) -> Steps[Step]:
        return self._or_no_checks(Steps())

    def _or_no_checks(self, steps: Steps[Step]) -> Steps[Step]:
        require_steps(steps, "check-deploy")
        # a step, not a print in the body: the body also runs at --plan and inside a join
        if steps:
            return steps
        return steps.add(
            {
                NO_CHECKS_STEP: Step(
                    lambda: console.echo(NO_CHECKS), help="Stands in while there are no checks"
                )
            }
        )


# the two kinds share commands but not builder signatures, so neither subclasses the other
class _DeployableSpace(_BuildSpace, _DeployUnitSpace):
    @stepped_command(help="Deploy the project", fail_fast=True)
    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return _deploy_steps()

    @stepped_command(help="Build, then deploy the project", fail_fast=True)
    def bd(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.build(), self.deploy())

    @stepped_command(help="Check that the deployment succeeded and is healthy")
    def check_deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._or_no_checks(Steps())

    @command(help="Destroy the project")
    def destroy(self) -> None:
        self._command_not_available("destroy")

    def _with_deploy_event(
        self,
        steps: Steps[Step],
        command: DeployCommand,
        env: str,
        version: str | None,
        *,
        dry_run: bool = False,
    ) -> Steps[Step]:
        _ = command, env, version, dry_run
        return steps

    def _get_production_envs(self) -> set[str]:
        return {DEFAULT_ENV, "prod"}

    def _get_deploy_unit(self) -> str:
        # Env "default" is the no-Env deploy, as _deploy_event_env records it
        has_env = self._deploy_event_env() != DEFAULT_ENV
        # bake runs from the bakefile's folder
        return deploy_unit(self.service_name, has_env=has_env, folder=folder_in_repo(Path.cwd()))

    def _get_own_deploy_units(self, *, named_only: bool = False) -> set[str]:
        if type(self)._get_deploy_unit is not _DeployableSpace._get_deploy_unit:
            return {self._get_deploy_unit()}
        if named_only and not self.service_name:
            return set()
        folder = folder_in_repo(Path.cwd())
        return {
            deploy_unit(self.service_name, has_env=has_env, folder=folder)
            for has_env in self._deploy_env_kinds()
        }

    def _deploy_env_kinds(self) -> set[bool]:
        from bakelib.bakebooks.environ.base import BaseEnv, BaseSubEnv  # pre-3.15-lazy

        # every Env the Env type allows, not only the one the CLI built this bakebook with
        env = getattr(self, "env", None)
        if not isinstance(env, BaseEnv):
            return {self._deploy_event_env() != DEFAULT_ENV}
        kinds = {code != DEFAULT_ENV for code in env.flattened_envs}
        return kinds | {True} if isinstance(env, BaseSubEnv) else kinds

    def _deploy_event_env(self) -> str:
        env = getattr(self, "env", None)
        return DEFAULT_ENV if env is None else str(env)


class BaseDeployableSpace(_DeployableSpace):
    def build(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_build_steps()

    def deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        env = self._deploy_event_env()
        return self._with_deploy_event(self._get_deploy_steps(), "deploy", env, None)

    def bd(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps.join(self.build(), self.deploy())

    def check_deploy(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        steps = self._or_no_checks(self._get_check_deploy_steps())
        return self._with_deploy_event(steps, "check-deploy", self._deploy_event_env(), None)

    def _get_build_steps(self) -> Steps[Step]:
        return self._get_stack_build_steps()

    def _get_deploy_steps(self) -> Steps[Step]:
        return _deploy_steps()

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
        resolved = self._resolve_deploy_version(version)
        steps = self._get_deploy_steps(version=resolved)
        return self._with_deploy_event(steps, "deploy", self._deploy_event_env(), resolved)

    def bd(self, version: BdVersionOption = None, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        resolved = self._determine_new_version(version)
        return Steps.join(self.build(resolved), self.deploy(resolved))

    def check_deploy(
        self, version: CheckDeployVersionOption = None, **_: Unpack[SteppedOptions]
    ) -> Steps[Step]:
        resolved = self._determine_new_version(version)
        steps = self._or_no_checks(self._get_check_deploy_steps(resolved))
        return self._with_deploy_event(steps, "check-deploy", self._deploy_event_env(), resolved)

    def _resolve_deploy_version(self, version: str | None) -> str | None:
        return None if version is None else self._determine_new_version(version)

    def _get_build_steps(self, version: str) -> Steps[Step]:
        _ = version
        return self._get_stack_build_steps()

    def _get_deploy_steps(self, *, version: str | None = None) -> Steps[Step]:
        _ = version
        return _deploy_steps()

    def _get_check_deploy_steps(self, version: str) -> Steps[Step]:
        return _no_steps(version)
