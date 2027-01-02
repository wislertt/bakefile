import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, ClassVar

import typer

if TYPE_CHECKING:
    import zerv

    from bake.cli.common.context import Context


class PublishStatus(Enum):
    SUCCESS = "success"
    ALREADY_EXISTS = "already_exists"
    AUTH_FAILED = "auth_failed"
    ERROR = "error"


@dataclass
class PublishResult:
    result: subprocess.CompletedProcess[str]
    status: PublishStatus


class Publisher(ABC):
    """Abstract base class for platform-specific publishing logic."""

    valid_registries: tuple[str, ...]
    version_format: ClassVar["zerv.OutputFormat"] = "semver"
    needs_version: ClassVar[bool] = False
    # how publish_command fails on a version the Registry has; None when it skips one by itself
    already_exists_message: ClassVar[str | None] = None
    # how it fails on a version the Registry took and does not serve yet
    still_held_message: ClassVar[str | None] = None

    def __init__(self, registry: str) -> None:
        from bake import console

        super().__init__()
        if registry not in self.valid_registries:
            console.error(
                f"Invalid registry: {registry!r}. Expected one of {self.valid_registries}."
            )
            raise typer.Exit(1)
        self.registry = registry

    @property
    def publish_command(self) -> str | None:
        return None

    # the upload job's script, for a Registry that runs its publish line once per file
    def publish_script(self, publish: str) -> str:
        return publish

    @abstractmethod
    def _upload_command(self, *, check: bool) -> str: ...

    @abstractmethod
    def _token_env(self, token: str) -> dict[str, str]: ...

    @abstractmethod
    def _is_already_exists_error(self, result: subprocess.CompletedProcess[str]) -> bool: ...

    @abstractmethod
    def _is_auth_failure(self, result: subprocess.CompletedProcess[str]) -> bool: ...

    def upload(self, ctx: "Context", token: str | None, *, check: bool = False) -> PublishResult:
        env = self._token_env(token) if token else {}
        command = self._upload_command(check=check)
        result = ctx.run(command, stream=True, env=env, check=False, capture_output=True)
        return PublishResult(result=result, status=self._status(result))

    def print_upload(self, ctx: "Context", *, check: bool = False) -> None:
        ctx.run(self._upload_command(check=check))

    def _status(self, result: subprocess.CompletedProcess[str]) -> PublishStatus:
        if self._is_already_exists_error(result):
            return PublishStatus.ALREADY_EXISTS
        if self._is_auth_failure(result):
            return PublishStatus.AUTH_FAILED
        if result.returncode == 0:
            return PublishStatus.SUCCESS
        return PublishStatus.ERROR
