import re
import subprocess
from datetime import date
from pathlib import Path
from typing import Unpack

import typer
from pydantic import SecretStr

from bake import Context, Step, SteppedOptions, Steps, console, stepped_command
from bake.ui.logger.capsys import strip_ansi
from bake.utils.settings import bake_settings
from bakelib._params import (
    BdVersionOption,
    CheckDeployVersionOption,
    DeployVersionOption,
    PublishTokenOption,
    RegistryDryRunOption,
    RegistryOption,
)
from bakelib.spaces.base import Migration
from bakelib.spaces.base.deployable import BaseVersionedDeployableSpace

from .publisher import Publisher, PublishResult, PublishStatus

NO_TOKEN = "No token: deploy runs from CI by trusted publishing, or pass --token."
PUBLISH_DEPRECATED = "'bake publish' is deprecated: run 'bake bd', which takes the same options."
WORKFLOWS = Path(".github/workflows")
_BAKE_PUBLISH = re.compile(r"\bbake publish\b")


def _workflows_running_publish() -> list[Path]:
    if not WORKFLOWS.is_dir():
        return []
    return [
        path
        for path in sorted(WORKFLOWS.iterdir())
        if path.suffix in (".yml", ".yaml")
        and _BAKE_PUBLISH.search(path.read_text(encoding="utf-8"))
    ]


class ReplaceBakePublish(Migration):
    expires = date(2027, 3, 12)
    description = "Replace 'bake publish', a deprecated alias, with 'bake bd' in GitHub workflows"

    def check(self, ctx: Context) -> bool:
        _ = ctx
        return bool(_workflows_running_publish())

    def apply(self, ctx: Context) -> None:
        for path in _workflows_running_publish():
            console.info(f"Replacing 'bake publish' with 'bake bd' in {path}", markup=False)
            if not ctx.dry_run:
                text = path.read_text(encoding="utf-8")
                path.write_text(_BAKE_PUBLISH.sub("bake bd", text), encoding="utf-8")


def print_subprocess_output(result: subprocess.CompletedProcess[str]) -> None:
    if result.stdout:
        console.err.print(f"[dim]stdout:[/dim] {strip_ansi(result.stdout)}")

    if result.stderr:
        console.err.print(f"[dim]stderr:[/dim] {strip_ansi(result.stderr)}")


class BaseLibSpace(BaseVersionedDeployableSpace):
    bake_publish_token: SecretStr | None = None

    def get_publish_registries(self) -> set[str]:
        return set()

    def get_publisher(self, registry: str) -> Publisher:
        registries = tuple(sorted(self.get_publish_registries()))
        console.error(f"Invalid registry: {registry!r}. Expected one of {registries}.")
        raise typer.Exit(1)

    def _default_registry(self) -> str | None:
        return None

    def _resolve_registry(self, registry: str | None) -> str:
        resolved = registry or self._default_registry()
        if resolved is None:
            registries = tuple(sorted(self.get_publish_registries()))
            console.error(f"No default registry: pass --registry, one of {registries}.")
            raise typer.Exit(1)
        self.get_publisher(resolved)
        return resolved

    def _deploy_version(self, registry: str, version: str | None) -> str | None:
        publisher = self.get_publisher(registry)
        if version is None and not publisher.needs_version:
            return None
        return self._determine_new_version(version, version_format=publisher.version_format)

    def _records_registry_events(self, registry: str) -> bool:
        job = self._get_registry_jobs().get(registry)
        return job is None or job.records_events

    def deploy(
        self,
        version: DeployVersionOption = None,
        *,
        registry: RegistryOption = None,
        token: PublishTokenOption = None,
        dry_run: RegistryDryRunOption = False,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        registry = self._resolve_registry(registry)
        resolved = self._deploy_version(registry, version)
        steps = self._get_deploy_steps(
            version=resolved, registry=registry, token=token, dry_run=dry_run
        )
        if not self._records_registry_events(registry):
            return steps
        return self._with_deploy_event(steps, "deploy", registry, resolved, dry_run=dry_run)

    def bd(
        self,
        version: BdVersionOption = None,
        *,
        registry: RegistryOption = None,
        token: PublishTokenOption = None,
        dry_run: RegistryDryRunOption = False,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        registry = self._resolve_registry(registry)
        resolved = self._determine_new_version(version)
        return Steps.join(
            self.build(resolved),
            self.deploy(resolved, registry=registry, token=token, dry_run=dry_run),
        )

    @stepped_command(help="Deprecated: run bd, which takes the same options", fail_fast=True)
    def publish(
        self,
        version: BdVersionOption = None,
        *,
        registry: RegistryOption = None,
        token: PublishTokenOption = None,
        dry_run: RegistryDryRunOption = False,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        steps = self.bd(registry=registry, token=token, version=version, dry_run=dry_run)
        # a step, not a print in the body: the body also runs at --plan
        steps.add_phase("deprecation", before=steps.phases[0])
        return steps.add(
            {
                "publish-deprecated": Step(
                    lambda: console.warning(PUBLISH_DEPRECATED),
                    at="deprecation",
                    help="Warns that publish is an alias of bd",
                )
            }
        )

    def check_deploy(
        self,
        version: CheckDeployVersionOption = None,
        *,
        registry: RegistryOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        registry = self._resolve_registry(registry)
        version_format = self.get_publisher(registry).version_format
        resolved = self._determine_new_version(version, version_format=version_format)
        steps = self._or_no_checks(self._get_check_deploy_steps(resolved, registry=registry))
        if not self._records_registry_events(registry):
            return steps
        return self._with_deploy_event(steps, "check-deploy", registry, resolved)

    def _get_build_steps(
        self, version: str, *, target: str | None = None, **options: object
    ) -> Steps[Step]:
        _ = target
        return super()._get_build_steps(version, **options)

    def _get_check_deploy_steps(
        self, version: str, *, registry: str | None = None, **options: object
    ) -> Steps[Step]:
        _ = registry
        return super()._get_check_deploy_steps(version, **options)

    def _get_migrations(self) -> dict[str, Migration]:
        return {**super()._get_migrations(), "replace-bake-publish": ReplaceBakePublish()}

    def _get_deploy_steps(
        self,
        *,
        version: str | None = None,
        registry: str | None = None,
        token: str | None = None,
        dry_run: bool = False,
        **options: object,
    ) -> Steps[Step]:
        _ = registry, token, dry_run
        return super()._get_deploy_steps(version=version, **options)

    def _publish_token(self, token: str | None) -> str | None:
        if token:
            return token
        if self.bake_publish_token:
            return self.bake_publish_token.get_secret_value() or None
        return None

    def _upload(self, registry: str, token: str | None, *, check: bool = False) -> None:
        publisher = self.get_publisher(registry)
        if self.ctx.dry_run:
            given = not check and bool(token or self.bake_publish_token)
            publisher.print_upload(self.ctx, token=given, check=check)
            return
        resolved = None if check else self._publish_token(token)
        # trusted publishing needs the OIDC token only GitHub Actions gives a job
        if not (check or resolved or bake_settings.github_actions):
            console.error(NO_TOKEN, markup=False)
            raise typer.Exit(1)
        self._handle_publish_result(publisher.upload(self.ctx, resolved, check=check))

    def _handle_publish_result(self, publish_result: PublishResult) -> None:
        match publish_result.status:
            case PublishStatus.SUCCESS:
                pass  # the step's result line reports it
            case PublishStatus.ALREADY_EXISTS:
                console.warning("Version already exists, skipping publish.")
            case PublishStatus.AUTH_FAILED:
                console.error(
                    "Authentication failed. Check the token, "
                    "or the Registry's trusted publisher for this workflow."
                )
                print_subprocess_output(publish_result.result)
                raise typer.Exit(1)
            case PublishStatus.ERROR:
                console.error(
                    "Publish failed with unexpected error. "
                    f"Return code: {publish_result.result.returncode}"
                )
                print_subprocess_output(publish_result.result)
                raise typer.Exit(1)
