import shutil
from typing import Annotated, Unpack

import typer

from bake import Step, SteppedOptions, Steps
from bakelib._params import (
    BdVersionOption,
    BuildTargetOption,
    BuildVersionOption,
    CheckDeployVersionOption,
    PublishTokenOption,
    RegistryDryRunOption,
)
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import check_registry_has_version
from bakelib.utils.dry_run import echo_would_remove

from .crates import TARGET_PACKAGE, CratesPublisher
from .space import RustSpace

CratesRegistryOption = Annotated[str, typer.Option(help="Registry to upload to (crates)")]
CrateVersionOption = Annotated[
    str | None, typer.Option(help="Version to upload the crate at (zerv flow when not given)")
]


class RustLibSpace(RustSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(CratesPublisher.valid_registries)

    def get_publisher(self, registry: str) -> Publisher:
        if registry in CratesPublisher.valid_registries:
            return CratesPublisher(registry)
        return super().get_publisher(registry)

    def build(  # ty: ignore[incompatible-method-override]
        self,
        version: BuildVersionOption = None,
        target: BuildTargetOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version), target=target)

    def deploy(  # ty: ignore[incompatible-method-override]
        self,
        *,
        registry: CratesRegistryOption = "crates",
        token: PublishTokenOption = None,
        version: CrateVersionOption = None,
        dry_run: RegistryDryRunOption = False,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        self.get_publisher(registry)
        return self._get_deploy_steps(
            self._determine_new_version(version), registry=registry, token=token, dry_run=dry_run
        )

    def bd(
        self,
        *,
        registry: CratesRegistryOption = "crates",
        token: PublishTokenOption = None,
        version: BdVersionOption = None,
        dry_run: RegistryDryRunOption = False,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        self.get_publisher(registry)
        resolved = self._determine_new_version(version)
        return Steps.join(
            self.build(resolved),
            self.deploy(registry=registry, token=token, version=resolved, dry_run=dry_run),
        )

    def publish(
        self,
        *,
        registry: CratesRegistryOption = "crates",
        token: PublishTokenOption = None,
        version: BdVersionOption = None,
        dry_run: RegistryDryRunOption = False,
        **options: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return super().publish(
            registry=registry, token=token, version=version, dry_run=dry_run, **options
        )

    def check_deploy(
        self,
        *,
        registry: CratesRegistryOption = "crates",
        version: CheckDeployVersionOption = None,
        **options: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return super().check_deploy(registry=registry, version=version, **options)

    def _get_check_deploy_steps(
        self, version: str, *, registry: str, **options: object
    ) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, registry=registry, **options)
        if registry not in CratesPublisher.valid_registries:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: check_registry_has_version(
                        self.ctx, registry, self._package_name, version
                    ),
                    help="Check that the Registry has the version",
                )
            }
        )

    def _get_deploy_steps(
        self,
        version: str | None,
        *,
        registry: str,
        token: str | None = None,
        dry_run: bool = False,
        **options: object,
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(
            version, registry=registry, token=token, dry_run=dry_run, **options
        )
        if registry not in CratesPublisher.valid_registries:
            return steps
        steps.add(
            {
                "clean-package": Step(
                    self._clean_package, help=f"Remove {TARGET_PACKAGE}/ from an earlier upload"
                ),
                "cargo-publish": Step(
                    lambda: self._upload(registry, token, check=dry_run),
                    help="Package and upload the crate",
                ),
            }
        )
        # cargo packs from source at upload time, so the version files hold V while it runs
        return steps.add_context(
            "deploy-version",
            lambda: self._version_bump_context(version),
            help="Sets the crate's version for the upload",
        )

    def _clean_package(self) -> None:
        if self.ctx.dry_run:
            echo_would_remove(TARGET_PACKAGE)
            return
        shutil.rmtree(TARGET_PACKAGE, ignore_errors=True)
