import re
import subprocess
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Unpack

import typer
from pydantic import SecretStr

from bake import Context, Step, SteppedOptions, Steps, console, stepped_command, unwrap
from bake.ui.logger.capsys import strip_ansi
from bakelib._params import (
    BdVersionOption,
    CheckDeployVersionOption,
    PublishTokenOption,
    RegistryOption,
)
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import FetchFn, RefreshableCache
from bakelib.spaces.base import Migration
from bakelib.spaces.misc.deployable import BaseVersionedDeployableSpace

from .publisher import PublishResult, PublishStatus

if TYPE_CHECKING:
    from .publisher import Publisher

PUBLISH_TOKEN_KEY_PREFIX = "publish-token-"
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


def print_subprocess_output(result: subprocess.CompletedProcess[str] | None) -> None:
    if not result:
        return

    if result.stdout:
        console.err.print(f"[dim]stdout:[/dim] {strip_ansi(result.stdout)}")

    if result.stderr:
        console.err.print(f"[dim]stderr:[/dim] {strip_ansi(result.stderr)}")


class BaseLibSpace(SecretUtils[str | None], BaseVersionedDeployableSpace):
    bake_publish_token: SecretStr | None = None
    _publisher: "Publisher | None" = None

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        local_token = self._local_publish_token()
        publish_fns = tuple(
            self.get_publisher(r).create_publish_token_fetch_fn(
                f"{PUBLISH_TOKEN_KEY_PREFIX}{r}", local_token=local_token
            )
            for r in sorted(self.get_publish_registries())
        )
        return (*super().get_secret_fetch_fns(), *publish_fns)

    def _local_publish_token(self) -> str | None:
        return self.bake_publish_token.get_secret_value() if self.bake_publish_token else None

    def get_secret_namespace(self) -> str:
        return self._package_name

    def get_publish_registries(self) -> set[str]:
        return set()

    def get_publisher(self, registry: str) -> "Publisher":
        registries = tuple(sorted(self.get_publish_registries()))
        console.error(f"Invalid registry: {registry!r}. Expected one of {registries}.")
        raise typer.Exit(1)

    def _get_cached_publish_token(
        self, token: str | None, registry: str
    ) -> RefreshableCache[str | None]:
        if token:
            self.bake_publish_token = SecretStr(token)
        publisher = unwrap(self._publisher)

        key = f"{PUBLISH_TOKEN_KEY_PREFIX}{registry}"
        local_token = self._local_publish_token()
        # pre-3.15-lazy
        from tenacity import stop_after_attempt

        stop = stop_after_attempt(1) if local_token else None

        vault = self.vault()
        vault.upsert_cache(
            key,
            fetch_fn=publisher.create_publish_token_fetch_fn(key, local_token=local_token),
            stop=stop,
        )

        return vault.get_cache(key)

    def deploy(  # ty: ignore[incompatible-method-override]
        self,
        *,
        registry: RegistryOption,
        token: PublishTokenOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        self.get_publisher(registry)
        return self._get_deploy_steps(None, registry=registry, token=token)

    def bd(  # ty: ignore[incompatible-method-override]
        self,
        *,
        registry: RegistryOption,
        token: PublishTokenOption = None,
        version: BdVersionOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        self.get_publisher(registry)
        resolved = self._determine_new_version(version)
        return Steps.join(self.build(resolved), self.deploy(registry=registry, token=token))

    @stepped_command(help="Deprecated: run bd, which takes the same options", fail_fast=True)
    def publish(
        self,
        *,
        registry: RegistryOption,
        token: PublishTokenOption = None,
        version: BdVersionOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        console.warning(PUBLISH_DEPRECATED)
        return self.bd(registry=registry, token=token, version=version)

    def check_deploy(  # ty: ignore[incompatible-method-override]
        self,
        *,
        registry: RegistryOption,
        version: CheckDeployVersionOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        self.get_publisher(registry)
        return self._or_no_checks(
            self._get_check_deploy_steps(self._determine_new_version(version), registry=registry)
        )

    def _get_check_deploy_steps(  # ty: ignore[incompatible-method-override]
        self, version: str, *, registry: str, **options: object
    ) -> Steps[Step]:
        _ = registry
        return super()._get_check_deploy_steps(version, **options)

    def _get_migrations(self) -> dict[str, Migration]:
        return {**super()._get_migrations(), "replace-bake-publish": ReplaceBakePublish()}

    def _get_deploy_steps(  # ty: ignore[incompatible-method-override]
        self, version: str | None, *, registry: str, token: str | None = None, **options: object
    ) -> Steps[Step]:
        _ = registry, token
        return super()._get_deploy_steps(version, **options)

    def _upload(self, registry: str, token: str | None) -> None:
        self._publisher = self.get_publisher(registry)
        cached_publish_token = self._get_cached_publish_token(token=token, registry=registry)
        publish_result = self._execute_publish(cached_publish_token=cached_publish_token)
        self._handle_publish_result(publish_result=publish_result)

    def _execute_publish(
        self,
        cached_publish_token: RefreshableCache[str | None],
    ) -> PublishResult:

        @cached_publish_token.catch_refresh
        def _publish() -> PublishResult:
            publisher = unwrap(self._publisher)
            token_value = cached_publish_token.get()
            publish_result = publisher._publish_with_token(self.ctx, token=token_value)

            if publish_result.status == PublishStatus.AUTH_FAILED:
                raise cached_publish_token.RefreshNeededError

            return publish_result

        try:
            return _publish()
        except cached_publish_token.RefreshNeededError:
            return PublishResult(result=None, status=PublishStatus.AUTH_FAILED)

    def _handle_publish_result(self, publish_result: PublishResult) -> None:
        if self.ctx.dry_run:
            return

        returncode_display = (
            publish_result.result.returncode if publish_result.result else "unknown"
        )

        match publish_result.status:
            case PublishStatus.SUCCESS:
                pass  # the step's result line reports it
            case PublishStatus.ALREADY_EXISTS:
                console.warning("Version already exists, skipping publish.")
            case PublishStatus.DRY_RUN:
                console.warning(
                    "This was a dry-run. To actually publish, "
                    "set the `BAKE_PUBLISH_TOKEN` environment variable"
                )
            case PublishStatus.AUTH_FAILED:
                console.error("Authentication failed. Please check your publish token.")
                raise typer.Exit(1)
            case PublishStatus.ERROR:
                console.error(
                    f"Publish failed with unexpected error. Return code: {returncode_display}"
                )
                print_subprocess_output(publish_result.result)
                raise typer.Exit(1)
            case _:
                console.error(
                    f"Unexpected publish status: {publish_result.status}. "
                    f"Return code: {returncode_display}"
                )
                print_subprocess_output(publish_result.result)
                raise typer.Exit(1)
