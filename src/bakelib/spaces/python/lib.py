from pathlib import Path
from typing import Annotated, Unpack

import typer

from bake import Step, SteppedOptions, Steps, console
from bakelib._params import (
    BdVersionOption,
    CheckDeployVersionOption,
    PublishTokenOption,
    RegistryDryRunOption,
)
from bakelib.spaces.base import DeployJob
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import check_registry_has_version
from bakelib.utils.dry_run import remove_tree

from .pypi import DIST, PyPIPublisher
from .space import PythonSpace

NO_WHEEL = f"{DIST}/ has no wheel. Run 'bake build' first."
DISTRIBUTIONS = (".whl", ".tar.gz")

PyPIRegistryOption = Annotated[
    str | None, typer.Option(help="Registry to upload to: test-pypi (default) or pypi")
]
DistVersionOption = Annotated[
    str | None,
    typer.Option(help=f"Version every file in {DIST}/ must have (not checked when not given)"),
]


class PythonLibSpace(PythonSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(PyPIPublisher.valid_registries)

    def get_publisher(self, registry: str) -> Publisher:
        if registry in PyPIPublisher.valid_registries:
            return PyPIPublisher(registry)
        return super().get_publisher(registry)

    def _default_registry(self) -> str:
        return "test-pypi"

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [*super()._get_deploy_jobs(), DeployJob("cd", "pypi")]

    def deploy(
        self,
        version: DistVersionOption = None,
        *,
        registry: PyPIRegistryOption = None,
        token: PublishTokenOption = None,
        dry_run: RegistryDryRunOption = False,
        **options: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return super().deploy(version, registry=registry, token=token, dry_run=dry_run, **options)

    def bd(
        self,
        version: BdVersionOption = None,
        *,
        registry: PyPIRegistryOption = None,
        token: PublishTokenOption = None,
        dry_run: RegistryDryRunOption = False,
        **options: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return super().bd(
            registry=registry, token=token, version=version, dry_run=dry_run, **options
        )

    def publish(
        self,
        version: BdVersionOption = None,
        *,
        registry: PyPIRegistryOption = None,
        token: PublishTokenOption = None,
        dry_run: RegistryDryRunOption = False,
        **options: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return super().publish(
            registry=registry, token=token, version=version, dry_run=dry_run, **options
        )

    def check_deploy(
        self,
        version: CheckDeployVersionOption = None,
        *,
        registry: PyPIRegistryOption = None,
        **options: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return super().check_deploy(registry=registry, version=version, **options)

    def _get_check_deploy_steps(
        self, version: str, *, registry: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, registry=registry, **options)
        if registry not in PyPIPublisher.valid_registries:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: check_registry_has_version(
                        self.ctx, registry, self._package_name, version, Path(DIST)
                    ),
                    help=f"Check that the Registry has the version and every file in {DIST}/",
                )
            }
        )

    def _get_build_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = (
            super()
            ._get_build_steps(version, **options)
            .add(
                {
                    "clean-dist": Step(
                        lambda: remove_tree(DIST, dry_run=self.ctx.dry_run),
                        help=f"Remove {DIST}/ from an earlier build",
                    ),
                    "uv-build": Step(lambda: self.ctx.run("uv build"), help=f"Build into {DIST}/"),
                }
            )
        )
        return steps.add_context(
            "build-version",
            lambda: self._version_bump_context(version),
            help="Sets the project's version for the build",
        )

    def _get_deploy_steps(
        self,
        *,
        version: str | None = None,
        registry: str | None = None,
        token: str | None = None,
        dry_run: bool = False,
        **options: object,
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(
            version=version, registry=registry, token=token, dry_run=dry_run, **options
        )
        if registry not in PyPIPublisher.valid_registries:
            return steps
        if dry_run:
            steps.add(
                {
                    "build-if-needed": Step(
                        lambda: self._build_if_no_wheel(version),
                        help=f"Build when {DIST}/ has no wheel",
                    )
                }
            )
        if version is not None:
            steps.add(
                {
                    "dist-has-version": Step(
                        lambda: self._check_dist_version(version),
                        help=f"Check that every file in {DIST}/ has the version",
                    )
                }
            )
        return steps.add(
            {
                "uv-publish": Step(
                    lambda: self._upload_dist(registry, token, check=dry_run),
                    help=f"Upload {DIST}/ to the Registry",
                )
            }
        )

    def _build_if_no_wheel(self, version: str | None) -> None:
        if any(Path(DIST).glob("*.whl")):
            console.echo(f"{DIST}/ has a wheel: no build needed", highlight=False)
            return
        self.build(version)

    def _check_dist_version(self, version: str) -> None:
        # a dry run's build only printed, so dist/ may hold nothing yet
        if self.ctx.dry_run or not Path(DIST).is_dir():
            return
        # wheel and sdist names are {name}-{version}..., with '-' escaped in both parts
        others = sorted(
            path.name
            for path in Path(DIST).iterdir()
            if path.name.endswith(DISTRIBUTIONS)
            and path.name.removesuffix(".tar.gz").split("-")[1] != version
        )
        if others:
            console.error(
                f"{DIST}/ has files at another version than {version}: {', '.join(others)}. "
                f"Run 'bake build --version {version}' first.",
                markup=False,
            )
            raise typer.Exit(1)

    def _upload_dist(self, registry: str, token: str | None, *, check: bool) -> None:
        # a dry run's build only printed, so dist/ may hold nothing yet
        if not self.ctx.dry_run and not any(Path(DIST).glob("*.whl")):
            console.error(NO_WHEEL, markup=False)
            raise typer.Exit(1)
        self._upload(registry, token, check=check)
