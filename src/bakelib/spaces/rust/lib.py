from typing import Annotated

import typer

from bakelib._params import PublishTokenOption, PublishVersionOption
from bakelib.spaces.lib import BaseLibSpace

from .crates import CratesPublisher
from .space import RustSpace


class RustLibSpace(RustSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return set(CratesPublisher.valid_registries)

    def get_publisher(self, registry: str) -> CratesPublisher:
        """Return the Crates publisher instance for the given registry."""
        return CratesPublisher(registry)

    def publish(
        self,
        *,
        registry: Annotated[str, typer.Option(help="Publish registry (crates)")] = "crates",
        token: PublishTokenOption = None,
        version: PublishVersionOption = None,
    ):
        return super().publish(registry=registry, token=token, version=version)
