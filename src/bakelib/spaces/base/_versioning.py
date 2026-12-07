import subprocess
from collections.abc import Callable
from contextlib import contextmanager
from typing import TYPE_CHECKING, Annotated

import typer

from bake import command, console

from ._core import _CoreSpace

if TYPE_CHECKING:
    import zerv

_NOT_A_GIT_REPO = "Not in a git repository"
_NO_REACHABLE_TAG = "No version tags are reachable from HEAD"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


# No tag (new repo, or a shallow clone that cut history above it): count from 0.0.0.
def _untagged_flow(
    schema: "zerv.StandardSchema", output_format: "zerv.OutputFormat | None" = None
) -> str:
    # pre-3.15-lazy
    import zerv

    dirty = bool(_git("status", "--porcelain"))
    return zerv.flow(
        output_format=output_format,
        # zerv's Python Source type omits "none", which its CLI accepts.
        source="none",  # ty: ignore[invalid-argument-type]
        schema=schema,
        tag_version="0.0.0",
        distance=int(_git("rev-list", "--count", "HEAD")),
        bumped_branch=_git("branch", "--show-current") or None,
        bumped_commit_hash=_git("rev-parse", "HEAD"),
        dirty=dirty or None,
        no_dirty=not dirty or None,
    )


def _semver_normalize(value: str) -> str:
    # pre-3.15-lazy
    import zerv

    return zerv.render(version=value, output_format="semver")


# Normalized so pep440 1.0.0a1 and semver 1.0.0-alpha.1 agree; returns the first raw value.
def _agreed_version(
    values: dict[str, str], *, normalize: Callable[[str], str] = _semver_normalize
) -> str:
    if len({normalize(value) for value in values.values()}) > 1:
        listed = ", ".join(f"{name}: {value}" for name, value in values.items())
        raise ValueError(f"Version mismatch: {listed}")
    return next(iter(values.values()))


class _VersioningSpace(_CoreSpace):
    _version_schema: "zerv.StandardSchema" = "standard-base-prerelease-post-dev"

    @property
    def _package_name(self) -> str:
        return self._method_not_available("_package_name")

    @property
    def _version(self) -> str:
        return self._get_version()

    @_version.setter
    def _version(self, value: str) -> None:
        self._set_version(value)

    # Cooperative: put your own entry first so the first source in the MRO leads.
    def _get_version_sources(self) -> dict[str, Callable[[], str]]:
        return {}

    # Sources must agree; git is the fallback only when there are none.
    def _get_version(self) -> str:
        sources = self._get_version_sources()
        if not sources:
            return self._get_git_version()
        return _agreed_version({name: read() for name, read in sources.items()})

    def _get_git_version(self) -> str:
        return self._git_flow(self._version_schema)

    def _git_flow(
        self, schema: "zerv.StandardSchema", output_format: "zerv.OutputFormat | None" = None
    ) -> str:
        # pre-3.15-lazy
        import zerv

        try:
            return zerv.flow(schema=schema, output_format=output_format)
        except RuntimeError as e:
            if _NO_REACHABLE_TAG in str(e):
                return _untagged_flow(schema, output_format)
            if _NOT_A_GIT_REPO not in str(e):
                raise
            raise RuntimeError(
                f"{self.__class__.__name__} has no version: not in a git repository. "
                "Run inside a git repository or override _get_version()."
            ) from e

    # No-op terminal for cooperative super() calls.
    def _set_version(self, value: str) -> None:
        pass

    # Explicit source list, never super(): the base getter is git, not a source.
    def _get_consistent_version(
        self,
        sources: tuple[type["_VersioningSpace"], ...],
        *,
        normalize: Callable[[str], str] = _semver_normalize,
    ) -> str:
        if not sources:
            self._method_not_available("_version")
        values = {source.__name__: source._get_version(self) for source in sources}
        return _agreed_version(values, normalize=normalize)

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
        version_format: "zerv.OutputFormat" = "semver",
        schema: "zerv.StandardSchema | None" = None,
    ) -> str:
        # pre-3.15-lazy
        import zerv

        effective_schema = schema or self._version_schema
        return (
            zerv.render(version=version, output_format=version_format)
            if version
            else self._git_flow(effective_schema, output_format=version_format)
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
        version_format: "zerv.OutputFormat" = "semver",
        schema: "zerv.StandardSchema | None" = None,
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
