import inspect
import re
from datetime import date
from pathlib import Path
from typing import Unpack

from bake import Context, Step, SteppedOptions, Steps, command, console, stepped_command
from bakelib._params import (
    BdVersionOption,
    BuildVersionOption,
    CheckDeployVersionOption,
    DeployVersionOption,
)
from bakelib.spaces.base import BaseSpace, Migration

NO_CHECKS = "No checks for this project."
_ALIAS = re.compile(r"\bBaseServiceUtils\b")
_OLD_PATH = re.compile(r"\bbakelib\.bakebooks\.misc\b(?!\.)")


def _project_files_using_alias(cls: type) -> tuple[Path, ...]:
    cwd = Path.cwd().resolve()
    files: list[Path] = []
    for klass in cls.__mro__:
        if BaseServiceUtils not in klass.__bases__:
            continue
        try:
            source = inspect.getsourcefile(klass)
        except TypeError:
            source = None
        if source is None:
            continue
        path = Path(source).resolve()
        # a Space installed from a package is its author's to rename, not this project's
        if path.is_relative_to(cwd) and "site-packages" not in path.parts and path not in files:
            files.append(path)
    return tuple(files)


class RenameBaseServiceUtils(Migration):
    expires = date(2027, 3, 12)
    description = "Rename BaseServiceUtils, a deprecated alias, to BaseDeployableSpace"

    def __init__(self, files: tuple[Path, ...]) -> None:
        self.files = files

    def _using(self) -> list[Path]:
        return [path for path in self.files if _ALIAS.search(path.read_text(encoding="utf-8"))]

    def check(self, ctx: Context) -> bool:
        _ = ctx
        return bool(self._using())

    def apply(self, ctx: Context) -> None:
        for path in self._using():
            console.info(
                f"Renaming BaseServiceUtils to BaseDeployableSpace in {path}", markup=False
            )
            if not ctx.dry_run:
                text = path.read_text(encoding="utf-8")
                # bakelib exports all of bakebooks.misc, so the import keeps its other names
                text = _OLD_PATH.sub("bakelib", text)
                path.write_text(_ALIAS.sub("BaseDeployableSpace", text), encoding="utf-8")


# the two kinds share commands but not builder signatures, so neither subclasses the other
class _DeployableSpace(BaseSpace):
    service_name: str | None = None

    @stepped_command(help="Build the project", fail_fast=True)
    def build(self, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return Steps()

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

    def _get_migrations(self) -> dict[str, Migration]:
        return {
            **super()._get_migrations(),
            "rename-base-service-utils": RenameBaseServiceUtils(
                _project_files_using_alias(type(self))
            ),
        }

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
        return Steps()

    def _get_deploy_steps(self) -> Steps[Step]:
        return Steps()

    def _get_check_deploy_steps(self) -> Steps[Step]:
        return Steps()


class BaseVersionedDeployableSpace(_DeployableSpace):
    def build(self, version: BuildVersionOption = None, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version))

    def deploy(
        self, version: DeployVersionOption = None, **_: Unpack[SteppedOptions]
    ) -> Steps[Step]:
        return self._get_deploy_steps(version=version)

    def bd(self, version: BdVersionOption = None, **_: Unpack[SteppedOptions]) -> Steps[Step]:
        resolved = self._determine_new_version(version)
        return Steps.join(self.build(resolved), self.deploy(resolved))

    def check_deploy(
        self, version: CheckDeployVersionOption = None, **_: Unpack[SteppedOptions]
    ) -> Steps[Step]:
        return self._or_no_checks(
            self._get_check_deploy_steps(self._determine_new_version(version))
        )

    def _get_build_steps(self, version: str) -> Steps[Step]:
        _ = version
        return Steps()

    def _get_deploy_steps(self, *, version: str | None = None) -> Steps[Step]:
        _ = version
        return Steps()

    def _get_check_deploy_steps(self, version: str) -> Steps[Step]:
        _ = version
        return Steps()


# deprecated: RenameBaseServiceUtils moves projects off it, and it goes when that expires
class BaseServiceUtils(BaseDeployableSpace):
    pass
