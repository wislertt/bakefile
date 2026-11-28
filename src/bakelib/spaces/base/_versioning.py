from collections.abc import Callable
from contextlib import contextmanager
from typing import Annotated

import typer
import zerv

from bake import command, console

from ._core import _CoreSpace


def _semver_normalize(value: str) -> str:
    return zerv.render(version=value, output_format="semver")


class _VersioningSpace(_CoreSpace):
    _version_schema: zerv.StandardSchema = "standard-base-prerelease-post-dev"

    @property
    def _package_name(self) -> str:
        self._method_not_available("_package_name")

    @property
    def _version(self) -> str:
        return self._get_version()

    @_version.setter
    def _version(self, value: str) -> None:
        self._set_version(value)

    # Asymmetric by design: getter raises NIE (base has no version source, so
    # reaching it is a bug), setter no-ops as a cooperative-super terminal.
    def _get_version(self) -> str:
        self._method_not_available("_version")

    def _set_version(self, value: str) -> None:
        pass

    # Explicit source list, never super(): base has no getter value (NIE above).
    # Default normalizes to semver so raw format variants compare equal.
    # Returns first source's raw value: tuple order picks the returned format.
    def _get_consistent_version(
        self,
        sources: tuple[type["_VersioningSpace"], ...],
        *,
        normalize: Callable[[str], str] = _semver_normalize,
    ) -> str:
        values = [source._get_version(self) for source in sources]
        if not values:
            self._method_not_available("_version")
        keys = [normalize(value) for value in values]
        if len(set(keys)) > 1:
            names = [source.__name__ for source in sources]
            raise ValueError(f"Version mismatch: {dict(zip(names, values, strict=True))}")
        return values[0]

    @command(help="Show or set current version")
    def version(
        self,
        version: Annotated[
            str | None,
            typer.Argument(help="Version value to set"),
        ] = None,
    ) -> None:
        if version is None:
            console.echo(self._version)
        else:
            self._version = version

    def _determine_new_version(
        self,
        version: str | None,
        version_format: zerv.OutputFormat = "semver",
        schema: zerv.StandardSchema | None = None,
    ) -> str:
        effective_schema = schema or self._version_schema
        return (
            zerv.render(version=version, output_format=version_format)
            if version
            else zerv.flow(schema=effective_schema, output_format=version_format)
        )

    @contextmanager
    def _optional_version_context(
        self,
        version: str | None,
    ):
        original_version = self._version
        did_change = False
        if version is not None:
            self._version = version
            did_change = True
        try:
            yield
        finally:
            if did_change:
                self._version = original_version

    @contextmanager
    def _version_bump_context(
        self,
        version: str | None,
        version_format: zerv.OutputFormat = "semver",
        schema: zerv.StandardSchema | None = None,
    ):
        original_version = self._version
        new_version = self._determine_new_version(
            version=version, version_format=version_format, schema=schema
        )
        self._version = new_version
        try:
            yield
        finally:
            self._version = original_version
