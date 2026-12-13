from typing import Unpack

from bake import Step, SteppedOptions, Steps
from bakelib._params import BuildTargetOption, BuildVersionOption
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import check_registry_has_version
from bakelib.utils.dry_run import remove_tree

from .crates import TARGET_PACKAGE, CratesPublisher
from .space import RustSpace


class RustLibSpace(RustSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(CratesPublisher.valid_registries)

    def get_publisher(self, registry: str) -> Publisher:
        if registry in CratesPublisher.valid_registries:
            return CratesPublisher(registry)
        return super().get_publisher(registry)

    def _default_registry(self) -> str:
        return "crates"

    def build(
        self,
        version: BuildVersionOption = None,
        target: BuildTargetOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version), target=target)

    def _get_build_steps(
        self, version: str, *, target: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_build_steps(version, target=target, **options)
        return self._with_rust_target(steps, target)

    def _get_check_deploy_steps(
        self, version: str, *, registry: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, registry=registry, **options)
        if registry not in CratesPublisher.valid_registries:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: check_registry_has_version(
                        self.ctx, registry, self._get_package_name_from_cargo_toml(), version
                    ),
                    help="Check that the Registry has the version",
                )
            }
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
        if registry not in CratesPublisher.valid_registries:
            return steps
        steps.add(
            {
                "clean-package": Step(
                    lambda: remove_tree(TARGET_PACKAGE, dry_run=self.ctx.dry_run),
                    help=f"Remove {TARGET_PACKAGE}/ from an earlier upload",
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
