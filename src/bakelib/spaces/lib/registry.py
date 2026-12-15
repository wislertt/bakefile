import hashlib
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import typer

from bake import Context, console

USER_AGENT = "bakefile check-deploy"
PYPI_JSON = {
    "pypi": "https://pypi.org/pypi/{package}/{version}/json",
    "test-pypi": "https://test.pypi.org/pypi/{package}/{version}/json",
}
CRATES_VERSION = "https://crates.io/api/v1/crates/{package}/{version}"
NPM_REGISTRY = "https://registry.npmjs.org/"
NPM_VERSION = NPM_REGISTRY + "{package}/{version}"
# a Registry's API can serve a stale copy for a while after an upload
RETRY_SECONDS = 15
RETRY_LIMIT_SECONDS = 180
# npm serves a new version minutes after it accepts the upload
NPM_RETRY_SECONDS = 10
NPM_RETRY_LIMIT_SECONDS = 600
PRESENT, MISSING, LOOKUP_FAILED = "Present", "Missing", "Lookup failed"
_sleep = time.sleep


@dataclass(frozen=True)
class RegistryRelease:
    # None: the Registry lists no files to compare, so only the version is checked
    files: dict[str, str] | None


def _get_json(url: str) -> dict[str, object] | None:
    # pre-3.15-lazy
    import json
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def lookup_release(registry: str, package: str, version: str) -> RegistryRelease | None:
    if registry in PYPI_JSON:
        data = _get_json(PYPI_JSON[registry].format(package=package, version=version))
        if data is None:
            return None
        urls = data.get("urls")
        assert isinstance(urls, list)
        return RegistryRelease(files={file["filename"]: file["digests"]["sha256"] for file in urls})
    if registry == "crates":
        data = _get_json(CRATES_VERSION.format(package=package, version=version))
        return None if data is None else RegistryRelease(files=None)
    if registry == "npm":
        # pre-3.15-lazy
        import urllib.parse

        # a scoped name keeps its @ and sends its / encoded, as the npm CLI does
        package = urllib.parse.quote(package, safe="@")
        data = _get_json(NPM_VERSION.format(package=package, version=version))
        return None if data is None else RegistryRelease(files=None)
    raise ValueError(f"No lookup for registry {registry!r}")


def _dist_files(dist: Path | None) -> dict[str, str]:
    if dist is None or not dist.is_dir():
        return {}
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(dist.iterdir())
        if path.is_file() and not path.name.startswith(".")
    }


def _missing_on_registry(
    release: RegistryRelease | None, local: dict[str, str], package: str, version: str
) -> list[str]:
    if release is None:
        return [f"{package} {version}"]
    if release.files is None:
        return []
    return sorted(local.keys() - release.files.keys())


def check_registry_has_version(
    ctx: Context, registry: str, package: str, version: str, dist: Path | None = None
) -> None:
    if ctx.dry_run:
        console.echo(f"Would check {registry} for {package} {version}", highlight=False)
        return
    local = _dist_files(dist)
    release = lookup_release(registry, package, version)
    waited = 0
    while waited < RETRY_LIMIT_SECONDS and (
        missing := _missing_on_registry(release, local, package, version)
    ):
        console.info(
            f"Not on {registry} yet: {', '.join(missing)}. Retrying in {RETRY_SECONDS}s.",
            markup=False,
        )
        _sleep(RETRY_SECONDS)
        waited += RETRY_SECONDS
        release = lookup_release(registry, package, version)
    if release is None:
        console.error(f"{package} {version} is not on {registry}.", markup=False)
        raise typer.Exit(1)
    if release.files is None:
        console.echo(
            f"{registry} lists no files to compare: checked the version only.", highlight=False
        )
        return
    if not local:
        console.echo("No files in dist/: checked the version only.", highlight=False)
        return

    failed = False
    for name, digest in local.items():
        if name not in release.files:
            console.error(f"{name} is in dist/ but not on {registry}.", markup=False)
            failed = True
        elif release.files[name] != digest:
            console.error(f"{name} on {registry} differs from dist/ (sha256).", markup=False)
            failed = True
    for name in sorted(release.files.keys() - local.keys()):
        console.warning(f"{name} is on {registry} but not in dist/.", markup=False)
    if failed:
        raise typer.Exit(1)


def _unconfirmed(registry: str, packages: Iterable[str], version: str) -> dict[str, str]:
    states = {package: _lookup_state(registry, package, version) for package in packages}
    return {package: state for package, state in states.items() if state != PRESENT}


def _lookup_state(registry: str, package: str, version: str) -> str:
    try:
        return MISSING if lookup_release(registry, package, version) is None else PRESENT
    except OSError as error:
        # a 5xx or a dropped connection says nothing about the package: ask again
        return f"{LOOKUP_FAILED}: {error}"


def check_registry_has_packages(
    ctx: Context,
    registry: str,
    packages: Sequence[str],
    version: str,
    *,
    retry_seconds: int = RETRY_SECONDS,
    retry_limit_seconds: int = RETRY_LIMIT_SECONDS,
) -> None:
    if ctx.dry_run:
        for package in packages:
            console.echo(f"Would check {registry} for {package} {version}", highlight=False)
        return
    unconfirmed = _unconfirmed(registry, packages, version)
    waited = 0
    while unconfirmed and waited < retry_limit_seconds:
        console.info(
            f"Not on {registry} yet: {len(unconfirmed)} of {len(packages)} packages. "
            f"Retrying in {retry_seconds}s.",
            markup=False,
        )
        _sleep(retry_seconds)
        waited += retry_seconds
        unconfirmed = _unconfirmed(registry, unconfirmed, version)
    for package in packages:
        label, _, error = unconfirmed.get(package, PRESENT).partition(": ")
        detail = f": {error}" if error else ""
        console.echo(f"{label} {package}@{version}{detail}", highlight=False)
    if unconfirmed:
        console.error(
            f"{len(unconfirmed)} of {len(packages)} packages are unconfirmed on {registry} "
            f"at {version}.",
            markup=False,
        )
        raise typer.Exit(1)
