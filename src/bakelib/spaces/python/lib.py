from typing import Annotated

import typer

from bakelib._params import PublishTokenOption, PublishVersionOption
from bakelib.spaces.lib import BaseLibSpace

from .pypi import PyPIPublisher
from .space import PythonSpace


class PythonLibSpace(PythonSpace, BaseLibSpace):
    def _get_github_actions_jobs(self) -> set[str]:
        return super()._get_github_actions_jobs() | {"pypi-publish"}

    def get_publish_registries(self) -> set[str]:
        return set(PyPIPublisher.valid_registries)

    def get_publisher(self, registry: str) -> PyPIPublisher:
        """Return the PyPI publisher instance for the given registry."""
        return PyPIPublisher(registry)

    def publish(
        self,
        *,
        registry: Annotated[
            str, typer.Option(help="Publish registry (test-pypi or pypi)")
        ] = "test-pypi",
        token: PublishTokenOption = None,
        version: PublishVersionOption = None,
    ):
        return super().publish(registry=registry, token=token, version=version)
