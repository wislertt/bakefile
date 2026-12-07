import subprocess
from abc import abstractmethod
from typing import TYPE_CHECKING, Annotated

import typer
from pydantic import SecretStr

from bake import command, console, unwrap
from bake.ui.logger.capsys import strip_ansi
from bakelib._params import PublishTokenOption, PublishVersionOption
from bakelib.bakebooks.secret import SecretUtils
from bakelib.refreshable_cache import FetchFn, RefreshableCache
from bakelib.spaces.base import BaseSpace

from .publisher import PublishResult, PublishStatus

if TYPE_CHECKING:
    from .publisher import Publisher

PUBLISH_TOKEN_KEY_PREFIX = "publish-token-"


def print_subprocess_output(result: subprocess.CompletedProcess[str] | None) -> None:
    if not result:
        return

    if result.stdout:
        console.err.print(f"[dim]stdout:[/dim] {strip_ansi(result.stdout)}")

    if result.stderr:
        console.err.print(f"[dim]stderr:[/dim] {strip_ansi(result.stderr)}")


class BaseLibSpace(SecretUtils[str | None], BaseSpace):
    bake_publish_token: SecretStr | None = None
    _publisher: "Publisher | None" = None

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        local_token = self._local_publish_token()
        publish_fns = tuple(
            self.get_publisher(r).create_publish_token_fetch_fn(
                f"{PUBLISH_TOKEN_KEY_PREFIX}{r}", local_token=local_token
            )
            for r in self.get_publish_registries()
        )
        return (*super().get_secret_fetch_fns(), *publish_fns)

    def _local_publish_token(self) -> str | None:
        return self.bake_publish_token.get_secret_value() if self.bake_publish_token else None

    def get_secret_namespace(self) -> str:
        return self._package_name

    @abstractmethod
    def get_publish_registries(self) -> set[str]:
        """Return the set of valid publish registries for this library."""
        ...

    @abstractmethod
    def get_publisher(self, registry: str) -> "Publisher":
        """Return the Publisher instance for the given registry after validation."""
        ...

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

    @command(help="Build and publish the package")
    def publish(
        self,
        *,
        registry: Annotated[str, typer.Option(help="Publish registry")] = "default",
        token: PublishTokenOption = None,
        version: PublishVersionOption = None,
    ):
        self._publisher = self.get_publisher(registry)
        cached_publish_token = self._get_cached_publish_token(token=token, registry=registry)

        with self.ctx.step(f"Publishing to {registry}"):
            self._pre_publish_setup()
            with self._version_bump_context(version):
                self._publisher._build_for_publish(self.ctx)
                publish_result = self._execute_publish(cached_publish_token=cached_publish_token)
            self._handle_publish_result(publish_result=publish_result)

    def _pre_publish_setup(self) -> None:
        """Default pre-publish setup - delegates to publisher class method.

        Subclasses can override this to add custom setup before/after
        calling the publisher's setup.
        """
        unwrap(self._publisher)._pre_publish_setup(self.ctx)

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
