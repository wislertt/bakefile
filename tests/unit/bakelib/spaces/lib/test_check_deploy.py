import email.message
import hashlib
import io
import json
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from bake import Bakebook, Context
from bake.ui.logger import strip_ansi
from bakelib import PythonLibSpace
from bakelib.spaces.lib import registry
from bakelib.spaces.lib.registry import RegistryRelease
from bakelib.spaces.rust.lib import RustLibSpace
from tests.utils.stepped import invoke

WHEEL = "demo-1.2.3-py3-none-any.whl"
SDIST = "demo-1.2.3.tar.gz"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class FakeRegistry:
    def __init__(self) -> None:
        self.releases: dict[tuple[str, str, str], RegistryRelease] = {}
        self.asked: list[tuple[str, str, str]] = []

    def lookup(self, name: str, package: str, version: str) -> RegistryRelease | None:
        self.asked.append((name, package, version))
        return self.releases.get((name, package, version))


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeRegistry:
    fake = FakeRegistry()
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)

    def run(self: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = self, kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="demo 0.1.0", stderr="")

    monkeypatch.setattr(Context, "run", run)
    monkeypatch.chdir(tmp_path)
    return fake


def dist(**files: str) -> None:
    Path("dist").mkdir()
    Path("dist/.gitignore").write_text("*")
    for name, content in files.items():
        Path("dist", name).write_text(content)


def output(result: Any) -> str:
    return " ".join(strip_ansi(result.output).split())


def check(space: Bakebook, registry_name: str, ctx: Context) -> Any:
    return invoke(
        space,
        ["check-deploy", "--registry", registry_name, "--version", "1.2.3"],
        ctx,
    )


def test_a_version_missing_on_the_registry_fails(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 1
    assert "demo 1.2.3 is not on pypi." in output(result)
    assert fake_registry.asked == [("pypi", "demo", "1.2.3")]


def test_dist_matching_the_registry_passes(real_ctx: Context, fake_registry: FakeRegistry) -> None:
    dist(**{WHEEL: "wheel", SDIST: "sdist"})
    fake_registry.releases[("test-pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("wheel"), SDIST: sha256("sdist")}
    )

    result = check(PythonLibSpace(), "test-pypi", real_ctx)

    assert result.exit_code == 0, result.output
    assert "checked the version only" not in output(result)


def test_a_dist_file_missing_on_the_registry_fails_naming_it(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel", SDIST: "sdist"})
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("wheel")}
    )

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 1
    assert f"{SDIST} is in dist/ but not on pypi." in output(result)


def test_a_differing_sha256_fails_naming_the_file(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel"})
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("another wheel")}
    )

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 1
    assert f"{WHEEL} on pypi differs from dist/ (sha256)." in output(result)


def test_a_registry_file_not_in_dist_only_warns(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel"})
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("wheel"), SDIST: sha256("sdist")}
    )

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 0, result.output
    assert f"{SDIST} is on pypi but not in dist/." in output(result)


def test_without_dist_only_the_version_is_checked_and_a_line_says_so(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("wheel")}
    )

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 0, result.output
    assert "No files in dist/: checked the version only." in output(result)


def test_crates_is_always_version_only(real_ctx: Context, fake_registry: FakeRegistry) -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')
    dist(**{WHEEL: "wheel"})
    fake_registry.releases[("crates", "demo-crate", "1.2.3")] = RegistryRelease(files=None)

    result = check(RustLibSpace(), "crates", real_ctx)

    assert result.exit_code == 0, result.output
    assert "crates lists no files to compare: checked the version only." in output(result)


def test_a_crate_version_missing_on_crates_fails(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')

    result = check(RustLibSpace(), "crates", real_ctx)

    assert result.exit_code == 1
    assert "demo-crate 1.2.3 is not on crates." in output(result)
    assert fake_registry.asked == [("crates", "demo-crate", "1.2.3")]


def test_check_deploy_rejects_a_registry_no_space_owns(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    result = check(PythonLibSpace(), "crates", real_ctx)

    assert result.exit_code == 1
    assert "Invalid registry: 'crates'" in output(result)
    assert fake_registry.asked == []


def test_the_plan_has_one_step_registry_has_version(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    result = invoke(
        PythonLibSpace(),
        ["check-deploy", "--registry", "pypi", "--version", "1.2.3", "--plan"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert "registry-has-version" in output(result)
    assert fake_registry.asked == []


def test_a_dry_run_asks_no_registry(
    mock_ctx: Context, fake_registry: FakeRegistry, log_console: None
) -> None:
    _ = log_console
    result = check(PythonLibSpace(), "pypi", mock_ctx)

    assert result.exit_code == 0, result.output
    assert "Would check pypi for demo 1.2.3" in output(result)
    assert fake_registry.asked == []


class FakeUrlopen:
    def __init__(self, answers: dict[str, object]) -> None:
        self.answers = answers
        self.urls: list[str] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        _ = timeout
        url = request.full_url
        self.urls.append(url)
        if url not in self.answers:
            raise urllib.error.HTTPError(url, 404, "Not Found", email.message.Message(), None)
        return io.BytesIO(json.dumps(self.answers[url]).encode())


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("pypi", "https://pypi.org/pypi/demo/1.2.3/json"),
        ("test-pypi", "https://test.pypi.org/pypi/demo/1.2.3/json"),
    ],
)
def test_the_pypi_lookup_reads_file_names_and_sha256_from_the_json_api(
    monkeypatch: pytest.MonkeyPatch, name: str, url: str
) -> None:
    answer = {"urls": [{"filename": WHEEL, "digests": {"md5": "x", "sha256": "abc"}}]}
    monkeypatch.setattr(urllib.request, "urlopen", FakeUrlopen({url: answer}))

    assert registry.lookup_release(name, "demo", "1.2.3") == RegistryRelease(files={WHEEL: "abc"})


@pytest.mark.parametrize("name", ["pypi", "test-pypi", "crates"])
def test_a_lookup_answered_404_means_the_version_is_missing(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", FakeUrlopen({}))

    assert registry.lookup_release(name, "demo", "1.2.3") is None


def test_the_crates_lookup_asks_the_crates_api_and_checks_the_version_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeUrlopen({"https://crates.io/api/v1/crates/demo/1.2.3": {"version": {}}})
    monkeypatch.setattr(urllib.request, "urlopen", fake)

    assert registry.lookup_release("crates", "demo", "1.2.3") == RegistryRelease(files=None)


def test_a_lookup_answered_with_another_http_error_raises_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def server_error(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        _ = timeout
        raise urllib.error.HTTPError(
            request.full_url, 503, "Unavailable", email.message.Message(), None
        )

    monkeypatch.setattr(urllib.request, "urlopen", server_error)

    with pytest.raises(urllib.error.HTTPError) as error:
        registry.lookup_release("pypi", "demo", "1.2.3")

    assert error.value.code == 503


def test_a_lookup_on_a_registry_with_no_api_raises() -> None:
    with pytest.raises(ValueError, match="No lookup for registry 'internal'"):
        registry.lookup_release("internal", "demo", "1.2.3")
