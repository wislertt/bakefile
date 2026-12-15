from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from bake import Step, Steps, console
from bake.ui.run.step import mark_step
from bake.utils.settings import bake_settings
from bakelib.spaces.base import RegistryJob, TokenPermission
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import (
    NPM_REGISTRY,
    NPM_RETRY_LIMIT_SECONDS,
    NPM_RETRY_SECONDS,
    check_registry_has_packages,
)

from .npm import (
    LOCAL_NPM,
    MIN_NPM_CLI_TEXT,
    NPM,
    NpmPublisher,
    PhaseReport,
    refuse_build_metadata,
    refuse_release_on_pull_request,
    require_npm_cli,
)
from .verdaccio import VERDACCIO_IMAGE, Verdaccio

if TYPE_CHECKING:
    from bake.cli.common.context import Context

# the release binaries come from each build leg's artifact
LOCAL_NPM_JOB = RegistryJob({}, publisher=NpmPublisher, dist="by-target")
NPM_JOB = RegistryJob(
    {"id-token": TokenPermission("write", "upload by trusted publishing")},
    publisher=NpmPublisher,
    dist="by-target",
    # npm trusted publishing checks only the calling workflow, so ci and cd share one upload
    reusable=True,
)
# a scoped package is private on its first publish unless told otherwise
NPM_ARGS = ("--registry", NPM_REGISTRY, "--access", "public")
NO_OIDC = (
    "npm uploads by trusted publishing, which needs the OIDC token only GitHub Actions gives "
    "a job. Pass --dry-run to see the publishes."
)
# where a real run's Verdaccio would listen, for the commands a dry run prints
VERDACCIO_DRY_RUN_URL = "http://127.0.0.1:<port>/"


@dataclass
class _Packed:
    phases: list[list[Path]] = field(default_factory=list)


def _publish(
    ctx: "Context",
    publisher: NpmPublisher,
    step: str,
    phases: Sequence[Sequence[Path]],
    version: str,
    npm_args: Sequence[str],
    *,
    dry_run: bool = False,
) -> PhaseReport:
    report = publisher.publish_phases(
        ctx, phases, version, npm_args, dry_run=dry_run or ctx.dry_run
    )
    console.info(f"{step}: {report.summary()}", markup=False)
    mark_step("passed", report.summary())
    return report


@dataclass
class Rehearsal:
    ctx: "Context"
    version: str
    verdaccio: Verdaccio
    _packed: _Packed

    @property
    def phases(self) -> list[list[Path]]:
        return self._packed.phases

    def publish(self, step: str, phases: Sequence[Sequence[Path]] | None = None) -> PhaseReport:
        return _publish(
            self.ctx,
            NpmPublisher(LOCAL_NPM),
            step,
            self.phases if phases is None else phases,
            self.version,
            self.verdaccio.npm_args,
        )


class NodeLibSpace(BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(NpmPublisher.valid_registries)

    def get_publisher(self, registry: str) -> Publisher:
        if registry in NpmPublisher.valid_registries:
            return NpmPublisher(registry)
        return super().get_publisher(registry)

    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        return {**super()._get_registry_jobs(), LOCAL_NPM: LOCAL_NPM_JOB, NPM: NPM_JOB}

    def _npm_packages(self) -> list[list[str]]:
        self._method_not_available("_npm_packages")

    def _npm_publish_phases(self, version: str) -> list[list[Path]]:
        _ = version
        self._method_not_available("_npm_publish_phases")

    def _npm_rehearse(self, registry_url: str, version: str) -> None:
        _ = registry_url, version
        self._method_not_available("_npm_rehearse")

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
        if version is None or registry not in NpmPublisher.valid_registries:
            return steps
        packed = _Packed()
        steps.add(self._npm_pack_steps(registry, version, packed))
        if registry == LOCAL_NPM and not dry_run:
            rehearsal = Rehearsal(self.ctx, version, Verdaccio(self.ctx), packed)
            return self._add_rehearsal_steps(steps, rehearsal).add_context(
                "verdaccio",
                rehearsal.verdaccio.removed_at_exit,
                help="Removes the Verdaccio container, even after a failed step",
            )
        # a local-npm dry run starts no container, so like npm's it only prints the publishes
        npm_args = NPM_ARGS if registry == NPM else ("--registry", VERDACCIO_DRY_RUN_URL)
        publisher = NpmPublisher(registry)

        def publish() -> None:
            if registry == NPM and not (
                dry_run or self.ctx.dry_run or bake_settings.github_actions
            ):
                console.error(NO_OIDC, markup=False)
                raise typer.Exit(1)
            _publish(
                self.ctx,
                publisher,
                "npm-publish",
                packed.phases,
                version,
                npm_args,
                dry_run=dry_run,
            )

        return steps.add(
            {
                "npm-publish": Step(
                    publish,
                    after="npm-pack",
                    help=f"Upload every Publish phase in order to {registry}, skipping what it has",
                )
            }
        )

    # a subclass adds steps around the Rehearsal publish here, then extends their waiters
    def _add_rehearsal_steps(self, steps: Steps[Step], rehearsal: Rehearsal) -> Steps[Step]:
        def publish() -> None:
            rehearsal.publish("npm-publish")

        return steps.add(
            {
                "verdaccio-start": Step(
                    rehearsal.verdaccio.start,
                    after="npm-pack",
                    help=f"Start Verdaccio from {VERDACCIO_IMAGE.split('@')[0]} at its digest",
                ),
                "npm-publish": Step(
                    publish,
                    after="verdaccio-start",
                    help="Upload every Publish phase in order to Verdaccio, skipping what it has",
                ),
                "npm-rehearse": Step(
                    lambda: self._npm_rehearse(rehearsal.verdaccio.url, rehearsal.version),
                    after="npm-publish",
                    help="Install from Verdaccio and run the package",
                ),
            }
        )

    def _get_check_deploy_steps(
        self, version: str, *, registry: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, registry=registry, **options)
        if registry != NPM:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: check_registry_has_packages(
                        self.ctx,
                        NPM,
                        [name for phase in self._npm_packages() for name in phase],
                        version,
                        retry_seconds=NPM_RETRY_SECONDS,
                        retry_limit_seconds=NPM_RETRY_LIMIT_SECONDS,
                    ),
                    help="Check that npm has every package of every Publish phase at the version",
                )
            }
        )

    def _npm_pack_steps(self, registry: str, version: str, packed: _Packed) -> dict[str, Step]:
        def check_version() -> None:
            refuse_build_metadata(version)
            # Verdaccio is a Test registry: a pull request rehearses `latest` there
            if registry == NPM:
                refuse_release_on_pull_request(version)

        def pack() -> None:
            packed.phases = self._npm_publish_phases(version)

        return {
            "npm-version-check": Step(
                check_version,
                help="Refuse + build metadata, which npm drops, and latest from a pull request",
            ),
            "npm-cli-check": Step(
                lambda: require_npm_cli(self.ctx),
                after="npm-version-check",
                help=f"Require npm {MIN_NPM_CLI_TEXT} or later, which trusted publishing needs",
            ),
            "npm-pack": Step(
                pack, after="npm-cli-check", help="Pack the tarballs of each Publish phase"
            ),
        }


__all__ = ["NodeLibSpace", "Rehearsal"]
