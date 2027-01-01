import re
import time
from pathlib import Path
from typing import Any

import pytest

from bake import Bakebook, Context
from bakelib import PythonLibSpace
from bakelib.spaces.lib import registry
from bakelib.spaces.lib.registry import RegistryRelease, Retry
from bakelib.spaces.rust.lib import RustLibSpace
from tests.unit.bakelib.spaces.lib.conftest import FakeRegistry
from tests.unit.bakelib.spaces.lib.test_check_deploy import SDIST, WHEEL, dist, output, sha256
from tests.utils.stepped import invoke


def crate() -> None:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "1.0.0"\n')


def deploy(space: Bakebook, ctx: Context, *args: str) -> Any:
    return invoke(space, ["deploy", "--token", "t", *args], ctx)


def pypi_deploy(ctx: Context, *args: str) -> Any:
    return deploy(PythonLibSpace(), ctx, "--registry", "pypi", *args)


def on_pypi(fake_registry: FakeRegistry, **files: str) -> None:
    release = RegistryRelease(files={name: sha256(content) for name, content in files.items()})
    fake_registry.releases[("pypi", "demo", "1.2.3")] = release


@pytest.mark.parametrize(
    ("space", "args"),
    [
        (PythonLibSpace, ["--registry", "pypi"]),
        (PythonLibSpace, ["--registry", "test-pypi"]),
        (RustLibSpace, ["--registry", "crates"]),
    ],
)
def test_the_plan_waits_for_the_registry_after_the_upload(
    real_ctx: Context, fake_registry: FakeRegistry, space: type[Bakebook], args: list[str]
) -> None:
    crate()

    result = deploy(space(), real_ctx, "--version", "1.2.3", "--plan", *args)

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    waits = [index for index, line in enumerate(lines) if line.startswith("post-deploy")]
    assert len(waits) == 1
    assert re.match(r"post-deploy\s+registry-has-version\b", lines[waits[0]])
    assert not any("publish" in line for line in lines[waits[0] :])
    assert fake_registry.asked == []


def test_a_version_the_registry_serves_late_passes_after_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel"})
    on_pypi(fake_registry, **{WHEEL: "wheel"})
    fake_registry.stale_lookups = 2

    result = pypi_deploy(real_ctx, "--version", "1.2.3")

    assert result.exit_code == 0, result.output
    assert output(result).count("Not on pypi yet: demo 1.2.3. Retrying in 15s.") == 2
    assert fake_registry.slept == [15, 15]


def test_a_version_missing_on_the_registry_fails_the_deploy_after_three_minutes_of_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel"})

    result = pypi_deploy(real_ctx, "--version", "1.2.3")

    assert result.exit_code == 1
    assert "demo 1.2.3 is not on pypi." in output(result)
    assert fake_registry.slept == [15] * 12
    assert fake_registry.asked == [("pypi", "demo", "1.2.3")] * 13


def test_a_registry_that_fails_for_a_while_passes_the_deploy_after_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel"})
    on_pypi(fake_registry, **{WHEEL: "wheel"})
    fake_registry.failures["demo"] = 2

    result = pypi_deploy(real_ctx, "--version", "1.2.3")

    assert result.exit_code == 0, result.output
    notice = "● Lookup of demo 1.2.3 on pypi failed. Retrying in 15s. │ connection reset"
    assert output(result).count(notice) == 2
    assert fake_registry.slept == [15, 15]


def test_a_registry_that_keeps_failing_fails_the_deploy_with_its_error(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    crate()
    fake_registry.failures["demo-crate"] = 13

    result = deploy(RustLibSpace(), real_ctx, "--version", "1.2.3")

    assert result.exit_code == 1
    text = output(result)
    assert text.count("Lookup of demo-crate 1.2.3 on crates failed. Retrying") == 12
    assert "✗ Lookup of demo-crate 1.2.3 on crates failed: connection reset" in text
    assert "is not on crates" not in text
    assert fake_registry.slept == [15] * 12


def test_slow_lookups_count_towards_the_three_minutes(
    real_ctx: Context, fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 0.0

    def pass_time(seconds: float) -> None:
        nonlocal now
        now += seconds

    def slow_lookup(name: str, package: str, version: str) -> RegistryRelease | None:
        pass_time(60)
        return fake_registry.lookup(name, package, version)

    monkeypatch.setattr(time, "monotonic", lambda: now)
    monkeypatch.setattr(registry, "_sleep", pass_time)
    monkeypatch.setattr(registry, "lookup_release", slow_lookup)
    dist(**{WHEEL: "wheel"})

    result = pypi_deploy(real_ctx, "--version", "1.2.3")

    assert result.exit_code == 1
    assert len(fake_registry.asked) == 3


def test_a_retry_outside_waiting_counts_only_its_sleeps(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter(range(0, 10_000, 1_000))
    monkeypatch.setattr(time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(registry, "_sleep", lambda _: None)
    retry = Retry(10, 20)

    assert [retry.again("not yet") for _ in range(3)] == [True, True, False]
    assert retry.waited == 20


def test_a_dist_file_the_registry_lists_late_passes_after_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel", SDIST: "sdist"})
    on_pypi(fake_registry, **{WHEEL: "wheel"})
    fake_registry.complete_after_lookups = 2
    fake_registry.complete_release = RegistryRelease(
        files={WHEEL: sha256("wheel"), SDIST: sha256("sdist")}
    )

    result = pypi_deploy(real_ctx, "--version", "1.2.3")

    assert result.exit_code == 0, result.output
    assert output(result).count(f"Not on pypi yet: {SDIST}. Retrying in 15s.") == 2
    assert fake_registry.slept == [15, 15]


def test_without_a_version_it_waits_for_the_version_in_dist(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel", SDIST: "sdist"})
    on_pypi(fake_registry, **{WHEEL: "wheel", SDIST: "sdist"})

    result = pypi_deploy(real_ctx)

    assert result.exit_code == 0, result.output
    assert fake_registry.asked == [("pypi", "demo", "1.2.3")]


def test_without_a_version_a_dist_at_two_versions_fails_naming_them(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    dist(**{WHEEL: "wheel", "demo-1.2.4-py3-none-any.whl": "wheel"})

    result = pypi_deploy(real_ctx)

    assert result.exit_code == 1
    assert "dist/ holds 1.2.3, 1.2.4, not one version: pass --version." in output(result)
    assert fake_registry.asked == []


@pytest.mark.parametrize("make_dist", [dist, lambda: None], ids=["empty", "missing"])
def test_without_a_version_a_dist_with_no_files_fails_saying_build_first(
    real_ctx: Context, fake_registry: FakeRegistry, make_dist: Any
) -> None:
    make_dist()

    result = pypi_deploy(real_ctx, "--exclude", "uv-publish")

    assert result.exit_code == 1
    assert (
        "dist/ holds no wheel or sdist to take the version from: "
        "run 'bake build' first, or pass --version." in output(result)
    )
    assert fake_registry.asked == []


def test_a_crate_crates_serves_late_passes_after_retries(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    crate()
    fake_registry.releases[("crates", "demo-crate", "1.2.3")] = RegistryRelease(files=None)
    fake_registry.stale_lookups = 2

    result = deploy(RustLibSpace(), real_ctx, "--version", "1.2.3")

    assert result.exit_code == 0, result.output
    assert fake_registry.slept == [15, 15]
    assert fake_registry.asked == [("crates", "demo-crate", "1.2.3")] * 3


def test_a_crate_deploy_without_a_version_waits_for_the_version_it_resolves(
    real_ctx: Context, fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    crate()
    fake_registry.releases[("crates", "demo-crate", "1.2.3")] = RegistryRelease(files=None)
    monkeypatch.setattr(RustLibSpace, "_determine_new_version", lambda *_, **__: "1.2.3")

    result = deploy(RustLibSpace(), real_ctx, "--registry", "crates")

    assert result.exit_code == 0, result.output
    assert fake_registry.asked == [("crates", "demo-crate", "1.2.3")]


@pytest.mark.parametrize(
    ("space", "args"),
    [(PythonLibSpace, ["--registry", "pypi"]), (RustLibSpace, ["--registry", "crates"])],
)
def test_a_registry_dry_run_uploads_nothing_so_waits_for_nothing(
    real_ctx: Context, fake_registry: FakeRegistry, space: type[Bakebook], args: list[str]
) -> None:
    crate()
    dist(**{WHEEL: "wheel"})

    planned = deploy(space(), real_ctx, "--version", "1.2.3", "--dry-run", "--plan", *args)
    result = deploy(space(), real_ctx, "--version", "1.2.3", "--dry-run", *args)

    assert result.exit_code == 0, result.output
    assert "registry-has-version" not in planned.output
    assert fake_registry.asked == []


def test_bake_n_prints_what_the_wait_would_check_and_asks_nothing(
    mock_ctx: Context, fake_registry: FakeRegistry, log_console: None
) -> None:
    _ = log_console

    result = pypi_deploy(mock_ctx, "--version", "1.2.3")

    assert result.exit_code == 0, result.output
    assert "Would check pypi for demo 1.2.3" in output(result)
    assert fake_registry.asked == []


def test_bake_n_without_a_version_names_the_version_in_dist(
    mock_ctx: Context, fake_registry: FakeRegistry, log_console: None
) -> None:
    _ = log_console

    result = pypi_deploy(mock_ctx)

    assert result.exit_code == 0, result.output
    assert "● Would check pypi for demo at the version in dist/" in output(result)
    assert fake_registry.asked == []


def test_the_crate_version_is_restored_before_the_registry_wait(
    real_ctx: Context, fake_registry: FakeRegistry
) -> None:
    crate()

    result = deploy(RustLibSpace(), real_ctx, "--version", "1.2.3", "--plan")

    lines = result.output.splitlines()
    closed = next(index for index, line in enumerate(lines) if "close deploy-version" in line)
    waited = next(index for index, line in enumerate(lines) if "registry-has-version" in line)
    assert closed < waited
    assert fake_registry.asked == []


@pytest.mark.parametrize(
    ("args", "steps"),
    [
        ([], ["clean-package", "cargo-publish", "registry-has-version"]),
        (["-f"], ["clean-package", "cargo-publish"]),
        (["--tier", "pre-deploy"], []),
        (["--tier", "deploy"], ["clean-package", "cargo-publish"]),
        (["--tier", "post-deploy"], ["registry-has-version"]),
    ],
)
def test_each_tier_of_a_crate_deploy_runs_its_steps(
    mock_ctx: Context,
    fake_registry: FakeRegistry,
    log_console: None,
    args: list[str],
    steps: list[str],
) -> None:
    _ = fake_registry, log_console
    crate()

    result = deploy(RustLibSpace(), mock_ctx, "--version", "1.2.3", *args)

    assert result.exit_code == 0, result.output
    names = ["clean-package", "cargo-publish", "registry-has-version"]
    assert [name for name in names if f"● {name}" in output(result)] == steps
    assert ("Nothing to run" in result.output) is (not steps)
