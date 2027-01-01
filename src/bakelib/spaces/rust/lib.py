from typing import Unpack

from bake import Step, SteppedOptions, Steps
from bakelib._params import BuildTargetOption, BuildVersionOption
from bakelib.spaces.base import RegistryJob, TokenPermission
from bakelib.spaces.base.deployable import DEPLOY_PHASE, POST_DEPLOY_PHASE
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import (
    RETRY_LIMIT_SECONDS,
    RETRY_SECONDS,
    Retry,
    check_registry_has_version,
)
from bakelib.utils.dry_run import remove_tree

from .crates import TARGET_PACKAGE, CratesPublisher
from .space import RustSpace

CRATES_AUTH = """\
- name: crates-io-auth
  id: crates-io-auth
  uses: rust-lang/crates-io-auth-action@3268eb413133e2960fa4ae0e963ca76380c54cd9 # v1.0.6

"""
# crates.io checks only the calling workflow, so ci and cd can share one reusable upload
CRATES_JOB = RegistryJob(
    {"id-token": TokenPermission("write", "upload by trusted publishing")},
    publisher=CratesPublisher,
    dist=None,
    auth=CRATES_AUTH,
    token="${{ steps.crates-io-auth.outputs.token }}",
    reusable=True,
)


class RustLibSpace(RustSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(CratesPublisher.valid_registries)

    def _get_production_envs(self) -> set[str]:
        return super()._get_production_envs() | {"crates"}

    def get_publisher(self, registry: str) -> Publisher:
        if registry in CratesPublisher.valid_registries:
            return CratesPublisher(registry)
        return super().get_publisher(registry)

    def _default_registry(self) -> str:
        return "crates"

    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        registries = dict.fromkeys(CratesPublisher.valid_registries, CRATES_JOB)
        return {**super()._get_registry_jobs(), **registries}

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
                        self.ctx,
                        registry,
                        self._get_package_name_from_cargo_toml(),
                        version,
                        retry=Retry(RETRY_SECONDS, RETRY_LIMIT_SECONDS),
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
        if not dry_run and version is not None:
            steps.add(
                {
                    "registry-has-version": Step(
                        lambda: check_registry_has_version(
                            self.ctx,
                            registry,
                            self._get_package_name_from_cargo_toml(),
                            version,
                            retry=Retry(RETRY_SECONDS, RETRY_LIMIT_SECONDS),
                        ),
                        at=POST_DEPLOY_PHASE,
                        help="Wait until the Registry has the version",
                    )
                }
            )
        # cargo packs from source at upload time, so the version files hold V while it runs
        return steps.add_context(
            "deploy-version",
            lambda: self._version_bump_context(version),
            phases=(DEPLOY_PHASE,),
            help="Sets the crate's version for the upload",
        )
