import subprocess
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context, Step, Steps
from bake.ui.logger import strip_ansi
from bakelib import PythonLibSpace
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.lib.publisher import Publisher
from bakelib.spaces.lib.space import BaseLibSpace, ReplaceBakePublish
from bakelib.spaces.rust.lib import RustLibSpace
from tests.utils.stepped import invoke


class MinimalTestPublisher(Publisher):
    valid_registries: tuple[str, ...] = ("test-pypi", "pypi", "crates")

    def _upload_command(self, *, token: bool, check: bool) -> str:
        _ = token, check
        return "upload"

    def _token_env(self, token: str) -> dict[str, str]:
        _ = token
        return {}

    def _is_auth_failure(self, result: subprocess.CompletedProcess[str]) -> bool:
        _ = result
        return False

    def _is_already_exists_error(self, result: subprocess.CompletedProcess[str]) -> bool:
        _ = result
        return False


class MinimalTestLibSpace(BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return {"test-pypi", "pypi", "crates"}

    def get_publisher(self, registry: str) -> MinimalTestPublisher:
        return MinimalTestPublisher(registry)

    @property
    def _package_name(self) -> str:
        return "test-package"

    def _get_version(self) -> str:
        return "0.0.0"


def test_baselib_space_is_base_space() -> None:
    assert issubclass(BaseLibSpace, BaseSpace)


class TestBaseLibSpace:
    def test_version_bump_context_is_context_manager(self, mock_ctx: Context) -> None:
        space = MinimalTestLibSpace()
        with mock_ctx, space._version_bump_context("1.2.3"):
            pass

    def test_version_bump_context_yields(self, mock_ctx: Context) -> None:
        space = MinimalTestLibSpace()
        with mock_ctx, space._version_bump_context("1.0.0"):
            assert True


class TestBaseLibSpaceSetupTools:
    def test_setup_dev_tools_tier_installs_the_mise_tools(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = MinimalTestLibSpace()
        with mock_ctx:
            space.setup_dev(tier=["tools"])
        captured = capsys.readouterr()
        err = strip_ansi(captured.err)

        assert "mise install" in err
        assert "mise doctor" in err


class TestBaseLibSpaceGetRequiredCliTools:
    """Tests for BaseLibSpace._get_required_cli_tools method."""

    def test_get_required_cli_tools_inherits_parent_tools(self) -> None:
        space = MinimalTestLibSpace()
        tools = space._get_required_cli_tools()
        # Parent tools from BaseSpace
        assert "bun" in tools
        assert "bakefile" in tools

    def test_get_required_cli_tools_adds_zerv(self) -> None:
        space = MinimalTestLibSpace()
        tools = space._get_required_cli_tools()
        assert "zerv" in tools
        assert tools["zerv"] is None  # global tool


class TestDefaultRegistry:
    @pytest.mark.parametrize("command", ["deploy", "bd", "check-deploy"])
    def test_a_space_with_no_default_registry_asks_for_one(
        self, command: str, real_ctx: Context
    ) -> None:
        result = invoke(MinimalTestLibSpace(), [command, "--plan"], real_ctx)

        assert result.exit_code == 1
        assert "No default registry: pass --registry" in strip_ansi(result.output)

    @pytest.mark.parametrize(
        ("space", "registry"), [(PythonLibSpace(), "test-pypi"), (RustLibSpace(), "crates")]
    )
    def test_a_library_space_falls_back_to_its_own_registry(
        self, space: BaseLibSpace, registry: str, real_ctx: Context
    ) -> None:
        result = invoke(space, ["check-deploy", "--version", "1.2.3", "--plan"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "registry-has-version" in strip_ansi(result.output)
        assert space._resolve_registry(None) == registry


class InternalRegistry(BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | {"internal"}

    def get_publisher(self, registry: str) -> Publisher:
        if registry == "internal":
            return InternalPublisher(registry)
        return super().get_publisher(registry)

    def _get_deploy_steps(self, *, registry: str | None = None, **options: Any) -> Steps[Step]:
        steps = super()._get_deploy_steps(registry=registry, **options)
        if registry != "internal":
            return steps
        return steps.add({"internal-upload": Step(lambda: None)})


class InternalPublisher(MinimalTestPublisher):
    valid_registries: tuple[str, ...] = ("internal",)


class PythonWithInternal(InternalRegistry, PythonLibSpace): ...


class RustWithInternal(InternalRegistry, RustLibSpace): ...


@pytest.mark.parametrize(
    ("space", "own_steps"),
    [
        (PythonWithInternal(), ("dist-has-version", "uv-publish")),
        (RustWithInternal(), ("clean-package", "cargo-publish")),
    ],
    ids=["python", "rust"],
)
class TestAnotherRegistry:
    def test_deploy_to_it_runs_only_its_own_steps(
        self, space: BaseLibSpace, own_steps: tuple[str, ...], real_ctx: Context
    ) -> None:
        result = invoke(
            space, ["deploy", "--registry", "internal", "--version", "1.2.3", "--plan"], real_ctx
        )

        out = strip_ansi(result.output)
        assert result.exit_code == 0, result.output
        assert "internal-upload" in out
        assert not [step for step in own_steps if step in out]

    def test_check_deploy_on_it_asks_no_library_registry(
        self, space: BaseLibSpace, own_steps: tuple[str, ...], real_ctx: Context
    ) -> None:
        _ = own_steps
        result = invoke(
            space, ["check-deploy", "--registry", "internal", "--version", "1.2.3"], real_ctx
        )

        assert result.exit_code == 0, result.output
        assert "No checks for this project." in strip_ansi(result.output)


def test_a_publisher_refuses_a_registry_it_does_not_upload_to(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(typer.Exit) as exit_info:
        InternalPublisher("pypi")

    assert exit_info.value.exit_code == 1
    assert "Invalid registry: 'pypi'. Expected one of ('internal',)." in " ".join(
        strip_ansi(capsys.readouterr().err).split()
    )


def test_the_publish_migration_does_not_apply_without_a_workflows_dir(
    mock_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert ReplaceBakePublish().check(mock_ctx) is False
