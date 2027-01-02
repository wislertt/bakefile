import hashlib
import time
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from enum import Enum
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
NPM_REVIEW_ADVICE = (
    'While npm reviews a version, its Versions page on npmjs.com shows "Validating" when you are '
    "signed in. After an hour, contact npm Support or release a new version."
)
# a Registry's API can serve a stale copy for a while after an upload
RETRY_SECONDS = 15
RETRY_LIMIT_SECONDS = 180
_sleep = time.sleep


@dataclass
class Retry:
    seconds: int
    limit_seconds: int
    waited: float = field(default=0, init=False)
    _counted_until: float | None = field(default=None, init=False)

    @contextmanager
    def waiting(self) -> Generator[None]:
        self._counted_until = time.monotonic()
        try:
            yield
        finally:
            self._count_lookups()
            self._counted_until = None

    def _count_lookups(self) -> None:
        if self._counted_until is not None:
            now = time.monotonic()
            self.waited += now - self._counted_until
            self._counted_until = now

    def again(self, notice: str = "", *, cause: str = "") -> bool:
        self._count_lookups()
        if self.waited >= self.limit_seconds:
            return False
        if notice:
            console.info(notice, markup=False)
        console.details(cause)
        _sleep(self.seconds)
        self.waited += self.seconds
        if self._counted_until is not None:
            self._counted_until = time.monotonic()
        return True


@dataclass(frozen=True)
class RegistryRelease:
    # None: the Registry lists no files to compare, so only the version is checked
    files: dict[str, str] | None


def _get_json(url: str) -> dict[str, object] | None:
    # pre-3.15-lazy
    import http.client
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
    except (http.client.IncompleteRead, http.client.BadStatusLine) as e:
        raise ConnectionError(str(e)) from e


def _may_pass(error: OSError) -> bool:
    # pre-3.15-lazy
    import urllib.error

    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500 or error.code == 429
    return True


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


def _ask(registry: str, package: str, version: str) -> RegistryRelease | OSError | None:
    try:
        return lookup_release(registry, package, version)
    except OSError as error:
        return error


def _release_after_retries(
    registry: str, package: str, version: str, local: dict[str, str], retry: Retry | None
) -> RegistryRelease | None:
    failed = f"Lookup of {package} {version} on {registry} failed"

    def cause(answer: RegistryRelease | OSError | None) -> str:
        return str(answer) if isinstance(answer, OSError) else ""

    def retry_reason(answer: RegistryRelease | OSError | None) -> str:
        if isinstance(answer, OSError):
            return f"{failed}." if _may_pass(answer) else ""
        missing = _missing_on_registry(answer, local, package, version)
        return f"Not on {registry} yet: {', '.join(missing)}." if missing else ""

    with nullcontext() if retry is None else retry.waiting():
        answer = _ask(registry, package, version)
        while (
            (reason := retry_reason(answer))
            and retry is not None
            and retry.again(f"{reason} Retrying in {retry.seconds}s.", cause=cause(answer))
        ):
            answer = _ask(registry, package, version)
    if isinstance(answer, OSError):
        console.error(failed, cause=cause(answer))
        raise typer.Exit(1)
    return answer


def check_registry_has_version(
    ctx: Context,
    registry: str,
    package: str,
    version: str,
    dist: Path | None = None,
    *,
    retry: Retry | None = None,
) -> None:
    if ctx.dry_run:
        console.info(f"Would check {registry} for {package} {version}", markup=False)
        return
    local = _dist_files(dist)
    release = _release_after_retries(registry, package, version, local, retry)
    if release is None:
        console.error(f"{package} {version} is not on {registry}.", markup=False)
        raise typer.Exit(1)
    if release.files is None:
        console.info(
            f"{registry} lists no files to compare: checked the version only.", markup=False
        )
        return
    if not local:
        console.info("No files in dist/: checked the version only.")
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


class _State(Enum):
    PRESENT = "present"
    MISSING = "missing"
    LOOKUP_FAILED = "lookup failed"


@dataclass(frozen=True)
class _Lookup:
    state: _State
    error: str = ""

    def echo(self, package: str, version: str) -> None:
        name = f"{package}@{version}"
        if self.state is _State.PRESENT:
            console.row(name, self.state.value, stderr=False)
        else:
            console.row(name, status="failed", state=self.state.value, stderr=False)
        console.details(self.error, stderr=False)


_PRESENT = _Lookup(_State.PRESENT)


def _unconfirmed(registry: str, packages: Iterable[str], version: str) -> dict[str, _Lookup]:
    lookups = {package: _lookup(registry, package, version) for package in packages}
    return {package: lookup for package, lookup in lookups.items() if lookup != _PRESENT}


def _lookup(registry: str, package: str, version: str) -> _Lookup:
    try:
        release = lookup_release(registry, package, version)
    except OSError as error:
        return _Lookup(_State.LOOKUP_FAILED, str(error))
    return _Lookup(_State.MISSING) if release is None else _PRESENT


def _wait_for_packages(
    registry: str, packages: Sequence[str], version: str, retry: Retry
) -> dict[str, _Lookup]:
    shown: dict[str, str] = {}
    with retry.waiting():
        unconfirmed = _unconfirmed(registry, packages, version)
        for package in unconfirmed:
            console.info(f"waiting for {registry} to serve {package}@{version}", markup=False)
        while unconfirmed:
            errors = {name: lookup.error for name, lookup in unconfirmed.items() if lookup.error}
            for package, error in errors.items():
                if error != shown.get(package):
                    console.warning(
                        f"lookup of {package}@{version} on {registry} failed: {error}", markup=False
                    )
            shown |= errors
            if not retry.again():
                break
            unconfirmed = _unconfirmed(registry, unconfirmed, version)
    return unconfirmed


def check_registry_has_packages(
    ctx: Context,
    registry: str,
    packages: Sequence[str],
    version: str,
    *,
    retry: Retry | None = None,
) -> None:
    if ctx.dry_run:
        for package in packages:
            console.info(f"Would check {registry} for {package} {version}", markup=False)
        return
    if retry is None:
        unconfirmed = _unconfirmed(registry, packages, version)
    else:
        unconfirmed = _wait_for_packages(registry, packages, version, retry)
    for package in packages:
        unconfirmed.get(package, _PRESENT).echo(package, version)
    if unconfirmed:
        console.error(
            f"{len(unconfirmed)} of {len(packages)} packages are unconfirmed on {registry} "
            f"at {version}.",
            markup=False,
        )
        if registry == "npm":
            console.details(NPM_REVIEW_ADVICE)
        raise typer.Exit(1)
