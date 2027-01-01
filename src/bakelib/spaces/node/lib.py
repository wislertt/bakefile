from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

import typer

from bake import Step, Steps, console
from bake.ui.run.step import mark_step
from bake.utils.settings import bake_settings
from bakelib.spaces.base import RegistryJob, TokenPermission
from bakelib.spaces.base.deployable import POST_DEPLOY_PHASE, PRE_DEPLOY_PHASE
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import (
    RETRY_LIMIT_SECONDS,
    RETRY_SECONDS,
    Retry,
    check_registry_has_packages,
)

from .npm import (
    LOCAL_NPM,
    MIN_NPM_CLI_TEXT,
    NPM,
    NPM_ARGS,
    NPM_DIR,
    NpmPublisher,
    PhaseReport,
    clear_staged,
    npm_retry,
    refuse_build_metadata,
    refuse_release_on_pull_request,
    require_npm_cli,
    stage_tarballs,
)
from .verdaccio import VERDACCIO_IMAGE, Verdaccio

if TYPE_CHECKING:
    from bake.cli.common.context import Context

PUBLISH_STEP = "npm-publish"
# a Rehearsal reaches no user, so its job needs no write token to record it
LOCAL_NPM_JOB = RegistryJob({}, publisher=NpmPublisher, dist="by-target", records_events=False)
NPM_JOB = RegistryJob(
    {"id-token": TokenPermission("write", "upload by trusted publishing")},
    publisher=NpmPublisher,
    publish_step=PUBLISH_STEP,
    # check-deploy-npm needs the most: setup, 13 minutes of npm waits and 5 of recording the event
    timeout_minutes=25,
)
NO_OIDC = (
    "npm uploads by trusted publishing, which needs the OIDC token only GitHub Actions gives "
    "a job. Pass --dry-run to see the publishes."
)
NOT_PACKED = (
    "Nothing is packed to publish: run npm-pack in the same run, "
    "as with --tier pre-deploy --tier deploy."
)
DRY_RUN_VERDACCIO_PLACEHOLDER_URL = "http://127.0.0.1:<port>/"
UPLOAD_NPM_ARGS = {NPM: NPM_ARGS, LOCAL_NPM: ("--registry", DRY_RUN_VERDACCIO_PLACEHOLDER_URL)}


@dataclass
class _Upload:
    space: BaseLibSpace
    registry: str
    version: str
    dry_run: bool = False
    phases: list[list[Path]] = field(default_factory=list)
    packed: bool = field(default=False, init=False)
    retry: Retry = field(default_factory=npm_retry, init=False)

    @property
    def ctx(self) -> "Context":
        # read when a step runs: rendering the workflows builds the steps outside a command
        return self.space.ctx

    @property
    def npm_args(self) -> Sequence[str]:
        return UPLOAD_NPM_ARGS[self.registry]

    def publish(self, step: str, phases: Sequence[Sequence[Path]] | None = None) -> PhaseReport:
        dry_run = self.dry_run or self.ctx.dry_run
        if self.registry == NPM and not (dry_run or bake_settings.github_actions):
            console.error(NO_OIDC, markup=False)
            raise typer.Exit(1)
        # phases too: a Rehearsal step may set them without npm-pack
        if phases is None and not (self.packed or self.phases or self.ctx.dry_run):
            console.error(NOT_PACKED, markup=False)
            raise typer.Exit(1)
        publisher = cast("NpmPublisher", self.space.get_publisher(self.registry))
        report = publisher.publish_phases(
            self.ctx,
            self.phases if phases is None else phases,
            self.version,
            self.npm_args,
            dry_run=dry_run,
            retry=self.retry,
        )
        say = console.info if report.planned else console.success
        say(f"{step}: {report.summary()}", markup=False)
        mark_step("passed", report.summary())
        return report


@dataclass
class Rehearsal(_Upload):
    verdaccio: Verdaccio = field(kw_only=True)

    @property
    def npm_args(self) -> Sequence[str]:
        return self.verdaccio.npm_args


def _npm_publish_step(upload: _Upload, *, after: str, target: str) -> Step:
    def publish() -> None:
        upload.publish("npm-publish")

    return Step(
        publish,
        after=after,
        help=f"Upload every Publish phase in order to {target}, skipping what it has",
    )


class NodeLibSpace(BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(NpmPublisher.valid_registries)

    def _get_production_envs(self) -> set[str]:
        return super()._get_production_envs() | {"npm"}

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
        if registry == LOCAL_NPM and not dry_run:
            rehearsal = Rehearsal(self, LOCAL_NPM, version, verdaccio=Verdaccio(self.ctx))
            steps.add(self._npm_pack_steps(rehearsal))
            return self._add_rehearsal_steps(steps, rehearsal).add_context(
                "verdaccio",
                rehearsal.verdaccio.removed_at_exit,
                help="Removes the Verdaccio container, even after a failed step",
            )
        upload = _Upload(self, registry, version, dry_run)
        steps.add(self._npm_pack_steps(upload))
        steps.add({PUBLISH_STEP: _npm_publish_step(upload, after="npm-pack", target=registry)})
        if dry_run:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: check_registry_has_packages(
                        self.ctx,
                        NPM,
                        [name for phase in self._npm_packages()[-1:] for name in phase],
                        version,
                        retry=upload.retry,
                    ),
                    at=POST_DEPLOY_PHASE,
                    help="Wait until npm has every package of the last Publish phase",
                )
            }
        )

    def _add_rehearsal_steps(self, steps: Steps[Step], rehearsal: Rehearsal) -> Steps[Step]:
        return steps.add(
            {
                "verdaccio-start": Step(
                    rehearsal.verdaccio.start,
                    after="npm-pack",
                    help=f"Start Verdaccio from {VERDACCIO_IMAGE.split('@')[0]} at its digest",
                ),
                "npm-publish": _npm_publish_step(
                    rehearsal, after="verdaccio-start", target="Verdaccio"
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
                        retry=Retry(RETRY_SECONDS, RETRY_LIMIT_SECONDS),
                    ),
                    help="Check that npm has every package of every Publish phase at the version",
                )
            }
        )

    def _npm_pack_steps(self, upload: _Upload) -> dict[str, Step]:
        def check_version() -> None:
            refuse_build_metadata(upload.version)
            if upload.registry == NPM:
                refuse_release_on_pull_request(upload.version)

        def pack() -> None:
            # only npm's upload job takes its tarballs from dist/
            if upload.registry == NPM:
                clear_staged(self.ctx)
            upload.phases = self._npm_publish_phases(upload.version)
            if upload.registry == NPM and not self.ctx.dry_run:
                upload.phases = stage_tarballs(upload.phases, upload.version)
            upload.packed = True

        return {
            "npm-version-check": Step(
                check_version,
                at=PRE_DEPLOY_PHASE,
                help="Refuse + build metadata, which npm drops, and latest from a pull request",
            ),
            "npm-cli-check": Step(
                lambda: require_npm_cli(self.ctx),
                at=PRE_DEPLOY_PHASE,
                after="npm-version-check",
                help=f"Require npm {MIN_NPM_CLI_TEXT} or later, which trusted publishing needs",
            ),
            "npm-pack": Step(
                pack,
                at=PRE_DEPLOY_PHASE,
                after="npm-cli-check",
                help="Pack the tarballs of each Publish phase"
                + (f" into {NPM_DIR}/" if upload.registry == NPM else ""),
            ),
        }


__all__ = ["NodeLibSpace", "Rehearsal"]
