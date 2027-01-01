import subprocess
import tomllib
from collections.abc import Generator
from pathlib import Path
from typing import Any, Unpack, get_args
from unittest.mock import MagicMock, patch

import pytest
import typer

from bake import Context, Step, SteppedOptions, Steps
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import PythonLibSpace, RustSpace, params
from bakelib.spaces.lib import registry
from bakelib.spaces.lib.registry import RegistryRelease
from bakelib.spaces.rust.crates import CratesRegistry
from bakelib.spaces.rust.lib import RustLibSpace
from tests.utils.cargo import write_packed_crate
from tests.utils.misc import write_pyproject
from tests.utils.stepped import invoke

FLOW_VERSION = "1.3.0-alpha.2"
STAGE = "cargo package --no-verify --allow-dirty --manifest-path Cargo.toml --target-dir target"
VERIFY = (
    "cargo package --locked --allow-dirty --manifest-path dist/crate/Cargo.toml --target-dir target"
)
PUBLISH = "cargo publish --no-verify --locked --allow-dirty --manifest-path dist/crate/Cargo.toml"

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
        self.printed: list[str] = []
        self.envs: list[dict[str, str]] = []
        self.versions_at_publish: list[str] = []
        self.source_versions_at_publish: list[str] = []
        self.packs_too: list[str] = []
        self.stderr = ""
        self.returncode = 0
        self.looked_up: list[tuple[str, str, str]] = []

    def lookup(self, registry_name: str, package: str, version: str) -> RegistryRelease:
        self.looked_up.append((registry_name, package, version))
        return RegistryRelease(files=None)

    def run(self, ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if ctx.obj.dry_run:
            self.printed.append(str(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if str(cmd) == STAGE:
            write_packed_crate(self.packs_too)
        if str(cmd).startswith("cargo publish"):
            self.versions_at_publish.append(cargo_version(Path("dist/crate/Cargo.toml")))
            self.source_versions_at_publish.append(cargo_version())
        if str(cmd) == "uv version":
            return subprocess.CompletedProcess(cmd, 0, stdout="test-package 1.0.0", stderr="")
        self.ran.append(str(cmd))
        self.envs.append(dict(kwargs.get("env") or {}))
        returncode = self.returncode if str(cmd).startswith("cargo publish") else 0
        return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr=self.stderr)


def cargo_version(cargo_toml: Path = Path("Cargo.toml")) -> str:
    return tomllib.loads(cargo_toml.read_text())["package"]["version"]


@pytest.fixture
def cargo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Cargo:
    fake = Cargo()
    monkeypatch.setattr(Context, "run", lambda self, cmd, **kwargs: fake.run(self, cmd, **kwargs))
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    Path("Cargo.toml").write_text(_CARGO_TOML_CONTENT)
    return fake


@pytest.fixture
def in_ci(monkeypatch: pytest.MonkeyPatch, log_console: None) -> None:
    _ = log_console
    monkeypatch.setattr(bake_settings, "github_actions", True)


@pytest.fixture
def zerv_flow() -> Generator[MagicMock]:
    with patch("zerv.flow", return_value=FLOW_VERSION) as flow:
        yield flow


def test_deploy_uploads_the_crate_at_the_version_and_restores_cargo_toml(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == [STAGE, VERIFY, PUBLISH]
    assert cargo.versions_at_publish == ["1.2.3"]
    assert cargo_version() == "1.0.0"


def test_deploy_restores_cargo_toml_before_the_upload_so_a_failed_restore_loses_no_event(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.source_versions_at_publish == ["1.0.0"]


def test_pre_deploy_stages_what_cargo_packed_without_cargo_s_own_files_as_its_own_workspace(
    real_ctx: Context, cargo: Cargo
) -> None:
    stale = Path("dist/crate/src/old.rs")
    stale.parent.mkdir(parents=True)
    stale.touch()

    result = invoke(
        RustLibSpace(), ["deploy", "--version", "1.2.3", "--tier", "pre-deploy"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert cargo.ran == [STAGE, VERIFY]
    staged = Path("dist/crate")
    files = {path.relative_to(staged).as_posix() for path in staged.rglob("*") if path.is_file()}
    assert files == {"Cargo.toml", "Cargo.lock", "src/lib.rs"}
    assert tomllib.loads((staged / "Cargo.toml").read_text())["workspace"] == {}


def test_pre_deploy_fails_naming_the_dotfiles_the_upload_would_lose(
    real_ctx: Context, cargo: Cargo
) -> None:
    cargo.packs_too = [".gitignore", "templates/.env", "src/.data/words.txt"]

    result = invoke(
        RustLibSpace(), ["deploy", "--version", "1.2.3", "--tier", "pre-deploy"], real_ctx
    )

    assert result.exit_code == 1, result.output
    assert cargo.ran == [STAGE]
    message = " ".join(result.output.split())
    assert ".gitignore, src/.data/words.txt, templates/.env" in message
    assert ".cargo_vcs_info.json" not in message
    assert "exclude" in message
    assert not Path("dist/crate").exists()


class MemberCrate(RustLibSpace):
    rust_project_dir = "rust"


def test_deploy_stages_the_crate_of_a_member_into_the_workspace_s_target(
    real_ctx: Context, cargo: Cargo
) -> None:
    manifest = Path("rust/Cargo.toml")
    manifest.parent.mkdir()
    Path("Cargo.toml").rename(manifest)
    Path("Cargo.toml").write_text('[workspace]\nmembers = ["rust"]\n')
    real_ctx.obj.dry_run = True

    result = invoke(
        MemberCrate(),
        ["deploy", "--version", "1.2.3", "--tier", "pre-deploy"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert cargo.printed == [STAGE.replace("Cargo.toml", "rust/Cargo.toml"), VERIFY]


def test_deploy_without_a_version_uploads_at_the_zerv_flow_version(
    real_ctx: Context, cargo: Cargo, zerv_flow: MagicMock
) -> None:
    _ = zerv_flow
    result = invoke(RustLibSpace(), ["deploy", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.versions_at_publish == [FLOW_VERSION]
    assert [version for _, _, version in cargo.looked_up] == [FLOW_VERSION]


@pytest.mark.parametrize("args", [["--version", "1.2.3"], []], ids=["version", "zerv-flow"])
def test_bd_uploads_at_the_version_it_resolves_once(
    real_ctx: Context, cargo: Cargo, zerv_flow: MagicMock, args: list[str]
) -> None:
    result = invoke(RustLibSpace(), ["bd", "--token", "t", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.versions_at_publish == ["1.2.3" if args else FLOW_VERSION]
    assert zerv_flow.call_count == (0 if args else 1)
    assert cargo_version() == "1.0.0"


@pytest.mark.usefixtures("in_ci")
def test_deploy_without_a_token_in_ci_runs_cargo_publish_with_no_token(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == [STAGE, VERIFY, PUBLISH]
    assert cargo.envs == [{}, {}, {}]


@pytest.mark.usefixtures("in_ci")
def test_deploy_in_ci_uploads_with_the_auth_actions_token_in_bake_publish_token(
    real_ctx: Context, cargo: Cargo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BAKE_PUBLISH_TOKEN", "from-auth-action")

    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.envs == [{}, {}, {"CARGO_REGISTRY_TOKEN": "from-auth-action"}]


def test_deploy_without_a_token_outside_ci_fails_before_the_upload(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3"], real_ctx)

    assert result.exit_code == 1
    assert "No token: deploy runs from CI by trusted publishing, or pass --token." in " ".join(
        strip_ansi(result.output).split()
    )
    assert cargo.ran == [STAGE, VERIFY]
    assert cargo_version() == "1.0.0"


def test_deploy_uploads_with_the_token_option(real_ctx: Context, cargo: Cargo) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.envs == [{}, {}, {"CARGO_REGISTRY_TOKEN": "t"}]


def test_deploy_dry_run_runs_cargo_publish_dry_run_without_a_token(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", "--dry-run"], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == [STAGE, VERIFY, f"{PUBLISH} --dry-run"]
    assert cargo.envs == [{}, {}, {}]
    assert cargo.versions_at_publish == ["1.2.3"]


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], PUBLISH),
        (["--token", "t"], PUBLISH),
        (["--dry-run"], f"{PUBLISH} --dry-run"),
    ],
)
def test_a_dry_run_deploy_only_prints_with_or_without_a_token(
    mock_ctx: Context, cargo: Cargo, log_console: None, args: list[str], expected: str
) -> None:
    _ = log_console
    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", *args], mock_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.printed == [STAGE, VERIFY, expected]
    assert cargo.ran == []
    assert cargo_version() == "1.0.0"


def test_deploy_counts_a_crate_that_already_exists_as_success(
    real_ctx: Context, cargo: Cargo
) -> None:
    cargo.returncode = 101
    cargo.stderr = "error: crate version `test-package@1.0.0` already exists on crates.io index"

    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "Version already exists" in strip_ansi(result.output)
    assert cargo_version() == "1.0.0"


def test_deploy_reports_an_auth_failure(real_ctx: Context, cargo: Cargo) -> None:
    cargo.returncode = 101
    cargo.stderr = "error: failed to publish: status 403 Forbidden"

    result = invoke(RustLibSpace(), ["deploy", "--version", "1.2.3", "--token", "t"], real_ctx)

    assert result.exit_code == 1
    assert "Authentication failed" in strip_ansi(result.output)
    assert cargo_version() == "1.0.0"


MUSL = "x86_64-unknown-linux-musl"


@pytest.mark.parametrize(
    ("args", "expected"),
    [(["--target", MUSL], [f"rustup target add {MUSL}"]), ([], [])],
    ids=["target", "no-target"],
)
def test_build_adds_the_rust_target_only_when_given(
    real_ctx: Context, cargo: Cargo, args: list[str], expected: list[str]
) -> None:
    result = invoke(RustLibSpace(), ["build", "--version", "1.2.3", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == expected


class RustWheelSpace(RustSpace, PythonLibSpace):
    def build(
        self,
        version: params.BuildVersionOption = None,
        target: params.BuildTargetOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version), target=target)

    def _get_build_steps(
        self, version: str, target: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_build_steps(version, target=target, **options)
        return self._with_rust_target(steps, target)


def test_a_rust_target_is_added_before_another_space_builds(
    real_ctx: Context, cargo: Cargo
) -> None:
    result = invoke(RustWheelSpace(), ["build", "--version", "1.2.3", "--target", MUSL], real_ctx)

    assert result.exit_code == 0, result.output
    assert cargo.ran == [
        "uv version 1.2.3",
        f"rustup target add {MUSL}",
        "uv build",
        "uv version 1.0.0",
    ]
