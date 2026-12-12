import subprocess

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.lib.publisher import Publisher
from bakelib.spaces.lib.space import BaseLibSpace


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
