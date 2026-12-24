import email.message
import hashlib
import http.client
import io
import json
import re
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
from tests.unit.bakelib.spaces.lib.conftest import FakeRegistry
from tests.utils.stepped import invoke

WHEEL = "demo-1.2.3-py3-none-any.whl"
SDIST = "demo-1.2.3.tar.gz"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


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


def test_a_version_pypi_serves_late_passes_after_a_retry(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(files={})
    fake_registry.stale_lookups = 1

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 0, result.output
    assert output(result).count("● Not on pypi yet: demo 1.2.3. Retrying in 15s.") == 1
    assert fake_registry.slept == [15]


def test_a_version_missing_on_pypi_fails_after_three_minutes_of_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 1
    assert "demo 1.2.3 is not on pypi." in output(result)
    assert fake_registry.asked == [("pypi", "demo", "1.2.3")] * 13
    assert fake_registry.slept == [15] * 12


def http_error(code: int, reason: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("url", code, reason, email.message.Message(), None)


PASSING_FAILURES = [
    (http_error(503, "Unavailable"), "HTTP Error 503: Unavailable"),
    (http_error(429, "Too Many Requests"), "HTTP Error 429: Too Many Requests"),
    (urllib.error.URLError("network unreachable"), "<urlopen error network unreachable>"),
    (ConnectionResetError("connection reset"), "connection reset"),
    (TimeoutError("timed out"), "timed out"),
]


@pytest.mark.parametrize(("failure", "error"), PASSING_FAILURES)
def test_a_passing_lookup_failure_is_retried(
    real_ctx: Context, fake_registry: FakeRegistry, failure: OSError, error: str
) -> None:
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(files={})
    fake_registry.failures["demo"] = 1
    fake_registry.failure = failure

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 0, result.output
    notice = f"● Lookup of demo 1.2.3 on pypi failed. Retrying in 15s. │ {error}"
    assert output(result).count(notice) == 1
    assert fake_registry.slept == [15]


@pytest.mark.parametrize(
    ("space", "name", "package"),
    [
        (PythonLibSpace, "pypi", "demo"),
        (PythonLibSpace, "test-pypi", "demo"),
        (RustLibSpace, "crates", "demo-crate"),
    ],
)
def test_a_lookup_that_keeps_failing_fails_with_its_last_error_after_three_minutes(
    real_ctx: Context, fake_registry: FakeRegistry, space: type[Bakebook], name: str, package: str
) -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')
    fake_registry.failures[package] = 13
    fake_registry.failure = http_error(503, "Unavailable")

    result = check(space(), name, real_ctx)

    assert result.exit_code == 1
    text = output(result)
    assert text.count(f"Lookup of {package} 1.2.3 on {name} failed. Retrying") == 12
    said = f"✗ Lookup of {package} 1.2.3 on {name} failed: HTTP Error 503: Unavailable"
    assert text.count(said) == 1
    assert f"is not on {name}" not in text
    assert fake_registry.slept == [15] * 12


@pytest.mark.parametrize("code", [400, 403, 410])
def test_another_4xx_fails_after_one_lookup(
    real_ctx: Context, fake_registry: FakeRegistry, code: int
) -> None:
    fake_registry.failures["demo"] = 1
    fake_registry.failure = http_error(code, "Refused")

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 1
    text = output(result)
    assert text.count(f"✗ Lookup of demo 1.2.3 on pypi failed: HTTP Error {code}: Refused") == 1
    assert "│ HTTP Error" not in text
    assert "Retrying" not in text
    assert fake_registry.slept == []


def test_a_dist_file_the_registry_lists_late_passes_after_a_retry(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel", SDIST: "sdist"})
    fake_registry.releases[("pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("wheel")}
    )
    fake_registry.complete_after_lookups = 1
    fake_registry.complete_release = RegistryRelease(
        files={WHEEL: sha256("wheel"), SDIST: sha256("sdist")}
    )

    result = check(PythonLibSpace(), "pypi", real_ctx)

    assert result.exit_code == 0, result.output
    assert output(result).count(f"Not on pypi yet: {SDIST}. Retrying in 15s.") == 1
    assert fake_registry.slept == [15]


def test_dist_matching_the_registry_passes(real_ctx: Context, fake_registry: FakeRegistry) -> None:
    dist(**{WHEEL: "wheel", SDIST: "sdist"})
    fake_registry.releases[("test-pypi", "demo", "1.2.3")] = RegistryRelease(
        files={WHEEL: sha256("wheel"), SDIST: sha256("sdist")}
    )

    result = check(PythonLibSpace(), "test-pypi", real_ctx)

    assert result.exit_code == 0, result.output
    assert "checked the version only" not in output(result)
    assert fake_registry.asked == [("test-pypi", "demo", "1.2.3")]
    assert fake_registry.slept == []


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
    assert fake_registry.slept == []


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
    assert "● No files in dist/: checked the version only." in output(result)


def test_crates_is_always_version_only(real_ctx: Context, fake_registry: FakeRegistry) -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')
    dist(**{WHEEL: "wheel"})
    fake_registry.releases[("crates", "demo-crate", "1.2.3")] = RegistryRelease(files=None)

    result = check(RustLibSpace(), "crates", real_ctx)

    assert result.exit_code == 0, result.output
    assert "● crates lists no files to compare: checked the version only." in output(result)
    assert fake_registry.asked == [("crates", "demo-crate", "1.2.3")]
    assert fake_registry.slept == []


def test_a_crate_version_crates_serves_late_passes_after_a_retry(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')
    fake_registry.releases[("crates", "demo-crate", "1.2.3")] = RegistryRelease(files=None)
    fake_registry.stale_lookups = 1

    result = check(RustLibSpace(), "crates", real_ctx)

    assert result.exit_code == 0, result.output
    assert fake_registry.asked == [("crates", "demo-crate", "1.2.3")] * 2
    assert fake_registry.slept == [15]


def test_a_crate_version_missing_on_crates_fails_after_three_minutes_of_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')

    result = check(RustLibSpace(), "crates", real_ctx)

    assert result.exit_code == 1
    assert "demo-crate 1.2.3 is not on crates." in output(result)
    assert fake_registry.asked == [("crates", "demo-crate", "1.2.3")] * 13
    assert fake_registry.slept == [15] * 12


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
    assert "● Would check pypi for demo 1.2.3" in output(result)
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


@pytest.mark.parametrize(
    "dropped", [http.client.IncompleteRead(b"{"), http.client.BadStatusLine("garbled")]
)
def test_a_lookup_whose_answer_is_cut_off_raises_a_connection_error(
    monkeypatch: pytest.MonkeyPatch, dropped: http.client.HTTPException
) -> None:
    def cut_off(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        _ = request, timeout
        raise dropped

    monkeypatch.setattr(urllib.request, "urlopen", cut_off)

    with pytest.raises(ConnectionError, match=re.escape(str(dropped))):
        registry.lookup_release("pypi", "demo", "1.2.3")


def test_a_lookup_on_a_registry_with_no_api_raises() -> None:
    with pytest.raises(ValueError, match="No lookup for registry 'internal'"):
        registry.lookup_release("internal", "demo", "1.2.3")


def test_pypi_checks_a_pre_release_version_in_pep440(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    result = invoke(
        PythonLibSpace(),
        ["check-deploy", "--registry", "pypi", "--version", "0.0.111-beta.1.post.2"],
        real_ctx,
    )

    assert result.exit_code == 1
    assert fake_registry.asked[0] == ("pypi", "demo", "0.0.111b1.post2")
