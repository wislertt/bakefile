import subprocess
from pathlib import Path
from typing import Any, get_args

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib.spaces.rust.crates import CratesRegistry
from bakelib.spaces.rust.lib import RustLibSpace
from tests.utils.stepped import invoke

_CARGO_TOML_CONTENT = """\
[package]
name = "test-package"
version = "1.0.0"
"""


class TestRustLibSpaceGetPublishRegistries:
    def test_get_publish_registries_returns_crates_registry(self) -> None:
        space = RustLibSpace()
        registries = space.get_publish_registries()
        assert "crates" in registries


class TestCratesPublisher:
    def test_validate_registry_returns_valid_indices(self, mock_ctx: Context):
        with mock_ctx:
            space = RustLibSpace()
            publisher = space.get_publisher("crates")
            assert publisher.registry == "crates"

    def test_validate_registry_raises_error_for_invalid_registry(self, mock_ctx: Context):
        with mock_ctx:
            space = RustLibSpace()
            with pytest.raises(typer.Exit):
                space.get_publisher("invalid")

    def test_is_auth_failure_detects_403_error(self, mock_ctx: Context):
        with mock_ctx:
            space = RustLibSpace()
            publisher = space.get_publisher("crates")
            result = subprocess.CompletedProcess(
                args=[],
                returncode=1,
                stderr="status 403 Forbidden",
            )
            assert publisher._is_auth_failure(result) is True

    def test_is_auth_failure_detects_401_error(self, mock_ctx: Context):
        with mock_ctx:
            space = RustLibSpace()
            publisher = space.get_publisher("crates")
            result = subprocess.CompletedProcess(
                args=[],
                returncode=1,
                stderr="status 401 Unauthorized",
            )
            assert publisher._is_auth_failure(result) is True

    def test_is_auth_failure_returns_false_for_non_auth_errors(self, mock_ctx: Context):
        with mock_ctx:
            space = RustLibSpace()
            publisher = space.get_publisher("crates")
            result = subprocess.CompletedProcess(
                args=[],
                returncode=1,
                stderr="Some other error",
            )
            assert publisher._is_auth_failure(result) is False

    def test_is_auth_failure_returns_false_for_success(self, mock_ctx: Context):
        with mock_ctx:
            space = RustLibSpace()
            publisher = space.get_publisher("crates")
            result = subprocess.CompletedProcess(args=[], returncode=0, stderr="")
            assert publisher._is_auth_failure(result) is False

    def test_publish_runs_cargo_publish(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text(_CARGO_TOML_CONTENT)
        monkeypatch.chdir(tmp_path)

        space = RustLibSpace()
        with mock_ctx:
            space.publish(registry="crates", token=None, version="1.0.0")
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "cargo publish" in capture_err

    def test_publish_with_token_runs_cargo_publish(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text(_CARGO_TOML_CONTENT)
        monkeypatch.chdir(tmp_path)

        space = RustLibSpace()
        with mock_ctx:
            space.publish(registry="crates", token="test-token", version="1.0.0")
        captured = capsys.readouterr()
        capture_err = strip_ansi(captured.err)
        assert "cargo publish" in capture_err


class TestCratesRegistry:
    def test_crates_registry_literal_contains_crates(self):
        valid_registries = tuple(get_args(CratesRegistry))
        assert "crates" in valid_registries


class Cargo:
    def __init__(self) -> None:
        self.ran: list[str] = []
        self.envs: list[dict[str, str]] = []
        self.stderr = ""
        self.returncode = 0

    def run(self, ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = ctx
        self.ran.append(str(cmd))
        self.envs.append(dict(kwargs.get("env") or {}))
        return subprocess.CompletedProcess(cmd, self.returncode, stdout="", stderr=self.stderr)


@pytest.fixture
def cargo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Cargo:
    fake = Cargo()
    monkeypatch.setattr(Context, "run", lambda self, cmd, **kwargs: fake.run(self, cmd, **kwargs))
    monkeypatch.chdir(tmp_path)
    return fake


@pytest.fixture
def in_ci(monkeypatch: pytest.MonkeyPatch, log_console: None) -> None:
    _ = log_console
    monkeypatch.setattr(bake_settings, "github_actions", True)


@pytest.mark.usefixtures("in_ci")
def test_deploy_without_a_token_in_ci_runs_cargo_publish_with_no_token(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == ["cargo publish --allow-dirty"]
    assert cargo.envs == [{}]


def test_deploy_without_a_token_outside_ci_fails_before_the_upload(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy"], real_ctx)

    assert result.exit_code == 1
    assert "No token: deploy runs from CI by trusted publishing, or pass --token." in " ".join(
        strip_ansi(result.output).split()
    )
    assert cargo.ran == []


def test_deploy_uploads_with_the_token_option(real_ctx: Context, cargo: Cargo) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.envs == [{"CARGO_REGISTRY_TOKEN": "t"}]


def test_deploy_dry_run_runs_cargo_publish_dry_run_without_a_token(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--dry-run"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == ["cargo publish --allow-dirty --dry-run"]
    assert cargo.envs == [{}]


def test_deploy_counts_a_crate_that_already_exists_as_success(
    real_ctx: Context, cargo: Cargo
) -> None:
    cargo.returncode = 101
    cargo.stderr = "error: crate version `test-package@1.0.0` already exists on crates.io index"

    result = invoke(RustLibSpace(), ["deploy", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "Version already exists" in strip_ansi(result.output)


def test_deploy_reports_an_auth_failure(real_ctx: Context, cargo: Cargo) -> None:
    cargo.returncode = 101
    cargo.stderr = "error: failed to publish: status 403 Forbidden"

    result = invoke(RustLibSpace(), ["deploy", "--token", "t"], real_ctx)

    assert result.exit_code == 1
    assert "Authentication failed" in strip_ansi(result.output)
