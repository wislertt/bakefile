import email.message
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import NodeLibSpace
from bakelib.spaces.lib import registry
from bakelib.spaces.lib.registry import RegistryRelease
from tests.unit.bakelib.spaces.lib.conftest import FakeRegistry
from tests.unit.bakelib.spaces.lib.test_check_deploy import FakeUrlopen
from tests.utils.stepped import invoke

PLATFORMS = ["@demo/cli-linux-x64", "@demo/cli-darwin-arm64"]
MAIN = "demo-cli"
PACKAGES = [*PLATFORMS, MAIN]


class DemoNodeLibSpace(NodeLibSpace):
    def _npm_packages(self) -> list[list[str]]:
        return [PLATFORMS, [MAIN]]

    def _npm_publish_phases(self, version: str) -> list[list[Path]]:
        raise AssertionError(f"check-deploy packed {version}")


@pytest.fixture
def npm(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeRegistry:
    fake = FakeRegistry()
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)
    monkeypatch.setattr(registry, "_sleep", fake.slept.append)
    monkeypatch.chdir(tmp_path)
    return fake


def publish(fake: FakeRegistry, version: str, packages: list[str] = PACKAGES) -> None:
    for package in packages:
        fake.releases[("npm", package, version)] = RegistryRelease(files=None)


def check(ctx: Context, version: str) -> tuple[int, list[str]]:
    args = ["check-deploy", "--registry", "npm", "--version", version]
    result: Any = invoke(DemoNodeLibSpace(), args, ctx)
    return result.exit_code, [line.strip() for line in strip_ansi(result.output).splitlines()]


def ending(lines: list[str], suffix: str) -> list[str]:
    return [line for line in lines if line.endswith(suffix)]


def starting(lines: list[str], prefix: str) -> list[str]:
    return [line for line in lines if line.startswith(prefix)]


def test_every_package_present_passes_without_packing_or_waiting(
    real_ctx: Context, npm: FakeRegistry
) -> None:
    publish(npm, "1.2.3")

    code, lines = check(real_ctx, "1.2.3")

    assert code == 0, lines
    assert ending(lines, "  present") == [f"✓ {name}@1.2.3  present" for name in PACKAGES]
    assert npm.slept == []


def test_a_package_npm_serves_late_passes_after_a_retry(
    real_ctx: Context, npm: FakeRegistry
) -> None:
    publish(npm, "1.2.3")
    npm.stale[MAIN] = 1

    code, lines = check(real_ctx, "1.2.3")

    assert code == 0, lines
    assert ending(lines, "  present") == [f"✓ {name}@1.2.3  present" for name in PACKAGES]
    assert npm.asked.count(("npm", MAIN, "1.2.3")) == 2
    assert npm.slept == [15]


def test_missing_packages_are_reported_and_fail_after_three_minutes_of_retries(
    real_ctx: Context, npm: FakeRegistry
) -> None:
    publish(npm, "1.2.3", [MAIN])

    code, lines = check(real_ctx, "1.2.3")

    assert code == 1
    assert ending(lines, "  present") == [f"✓ {MAIN}@1.2.3  present"]
    assert ending(lines, "  missing") == [f"✗ {name}@1.2.3  missing" for name in PLATFORMS]
    assert npm.asked.count(("npm", MAIN, "1.2.3")) == 1
    assert [npm.asked.count(("npm", name, "1.2.3")) for name in PLATFORMS] == [13, 13]
    assert npm.slept == [15] * 12


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (
            urllib.error.HTTPError("url", 503, "Unavailable", email.message.Message(), None),
            "HTTP Error 503: Unavailable",
        ),
        (urllib.error.URLError("network unreachable"), "<urlopen error network unreachable>"),
    ],
)
def test_a_lookup_that_keeps_failing_fails_with_its_error_after_three_minutes(
    real_ctx: Context, npm: FakeRegistry, failure: OSError, error: str
) -> None:
    publish(npm, "1.2.3")
    npm.failures[MAIN] = 13
    npm.failure = failure

    code, lines = check(real_ctx, "1.2.3")

    assert code == 1
    assert len(ending(lines, "  present")) == 2
    row = lines.index(f"✗ {MAIN}@1.2.3  lookup failed")
    assert lines[row + 1] == f"│ {error}"
    assert npm.slept == [15] * 12


def test_the_rows_are_the_answer_on_stdout_and_the_rest_goes_to_stderr(
    real_ctx: Context, npm: FakeRegistry, capsys: pytest.CaptureFixture[str]
) -> None:
    publish(npm, "1.2.3", [MAIN])
    npm.failures[PLATFORMS[0]] = 2

    with pytest.raises(typer.Exit):
        registry.check_registry_has_packages(
            real_ctx, "npm", PACKAGES, "1.2.3", retry=registry.Retry(15, 15)
        )

    captured = capsys.readouterr()
    assert strip_ansi(captured.out).splitlines() == [
        f"✗ {PLATFORMS[0]}@1.2.3  lookup failed",
        "  │ connection reset",
        f"✗ {PLATFORMS[1]}@1.2.3  missing",
        f"✓ {MAIN}@1.2.3  present",
    ]
    assert strip_ansi(captured.err).splitlines() == [
        *[f"● waiting for npm to serve {name}@1.2.3" for name in PLATFORMS],
        f"! lookup of {PLATFORMS[0]}@1.2.3 on npm failed: connection reset",
        "✗ 2 of 3 packages are unconfirmed on npm at 1.2.3.",
        f"  │ {registry.NPM_REVIEW_ADVICE}",
    ]


def test_an_error_that_stays_shows_when_it_first_comes_and_when_it_changes(
    real_ctx: Context, npm: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    publish(npm, "1.2.3")
    answers = iter(["403 Forbidden"] * 3 + [""] * 2 + ["403 Forbidden"] * 2 + ["503 Busy"] * 2)

    def lookup(name: str, package: str, version: str) -> RegistryRelease | None:
        answer = next(answers, None) if package == MAIN else None
        if answer:
            raise OSError(answer)
        return None if answer == "" else npm.lookup(name, package, version)

    monkeypatch.setattr(registry, "lookup_release", lookup)

    code, lines = check(real_ctx, "1.2.3")

    assert code == 0, lines
    assert [line for line in lines if "lookup of" in line] == [
        f"! lookup of {MAIN}@1.2.3 on npm failed: 403 Forbidden",
        f"! lookup of {MAIN}@1.2.3 on npm failed: 503 Busy",
    ]


def test_checks_the_semver_version_npm_publishes(real_ctx: Context, npm: FakeRegistry) -> None:
    publish(npm, "1.2.3-rc.1")

    code, lines = check(real_ctx, "1.2.3rc1")

    assert code == 0, lines
    assert {version for _, _, version in npm.asked} == {"1.2.3-rc.1"}


def test_a_dry_run_prints_each_package_it_would_check_and_asks_nothing(
    mock_ctx: Context, npm: FakeRegistry, log_console: None
) -> None:
    _ = log_console

    code, lines = check(mock_ctx, "1.2.3")

    assert code == 0, lines
    assert starting(lines, "● Would check ") == [
        f"● Would check npm for {name} 1.2.3" for name in PACKAGES
    ]
    assert npm.asked == []


@pytest.mark.parametrize(
    ("package", "url"),
    [
        ("demo-cli", "https://registry.npmjs.org/demo-cli/1.2.3"),
        ("@demo/cli-linux-x64", "https://registry.npmjs.org/@demo%2Fcli-linux-x64/1.2.3"),
    ],
)
def test_the_npm_lookup_keeps_a_scope_and_encodes_its_slash(
    monkeypatch: pytest.MonkeyPatch, package: str, url: str
) -> None:
    fake = FakeUrlopen({url: {"name": package, "version": "1.2.3"}})
    monkeypatch.setattr(urllib.request, "urlopen", fake)

    assert registry.lookup_release("npm", package, "1.2.3") == RegistryRelease(files=None)
    assert fake.urls == [url]


def test_an_npm_lookup_answered_404_means_the_version_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", FakeUrlopen({}))

    assert registry.lookup_release("npm", MAIN, "1.2.3") is None


def test_check_deploy_on_local_npm_has_nothing_to_check(
    real_ctx: Context, npm: FakeRegistry
) -> None:
    args = ["check-deploy", "--registry", "local-npm", "--version", "1.2.3"]
    result: Any = invoke(DemoNodeLibSpace(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert npm.asked == []
