from collections.abc import Callable
from unittest.mock import MagicMock, patch

import pytest
import typer
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import BaseVersionedServiceSpace


def _invoke(space: BaseVersionedServiceSpace, args: list[str]) -> Result:
    return CliRunner().invoke(space._app, args, obj=context().obj)


FLOW_VERSION = "1.3.0-alpha.2"


class DockerSpace(BaseVersionedServiceSpace):
    service_name: str | None = "api"
    calls: list[tuple[str, str | None]]

    # Bakebook construction reads every property, _version included; keep that off zerv.
    def _get_version_sources(self) -> dict[str, Callable[[], str]]:
        return {"manifest": lambda: "0.1.0"}

    def build(self, version: str | None = None) -> None:
        self.calls.append(("build", version))

    def deploy(self, version: str | None = None) -> None:
        self.calls.append(("deploy", version))


class FailingBuildSpace(DockerSpace):
    def build(self, version: str | None = None) -> None:
        self.calls.append(("build", version))
        raise typer.Exit(1)


class ManifestDockerSpace(DockerSpace):
    manifest_writes: list[str]

    def _get_version(self) -> str:
        return "0.1.0"

    def _set_version(self, value: str) -> None:
        self.manifest_writes.append(value)


@pytest.fixture
def zerv_flow():
    with patch("zerv.flow", return_value=FLOW_VERSION) as flow:
        yield flow


class TestStubs:
    @pytest.mark.parametrize("args", [["build"], ["deploy", "--version", "1.0.0"]])
    def test_stub_reports_not_available_and_exits_1(self, args: list[str]) -> None:
        result = _invoke(BaseVersionedServiceSpace(), args)

        assert result.exit_code == 1
        assert f"Command '{args[0]}' is not available" in strip_ansi(result.output)


class TestBd:
    def test_given_version_is_passed_to_build_and_deploy(self, zerv_flow: MagicMock) -> None:
        space = DockerSpace(calls=[])

        result = _invoke(space, ["bd", "--version", "2.0.0"])

        assert result.exit_code == 0
        assert space.calls == [("build", "2.0.0"), ("deploy", "2.0.0")]
        zerv_flow.assert_not_called()

    def test_without_version_resolves_once_with_zerv(self, zerv_flow: MagicMock) -> None:
        space = DockerSpace(calls=[])

        result = _invoke(space, ["bd"])

        assert result.exit_code == 0
        assert space.calls == [("build", FLOW_VERSION), ("deploy", FLOW_VERSION)]
        assert zerv_flow.call_count == 1

    @pytest.mark.usefixtures("zerv_flow")
    def test_echoes_the_resolved_version_in_each_step(self) -> None:
        result = _invoke(DockerSpace(calls=[]), ["bd"])

        output = strip_ansi(result.output)
        assert f" build --version {FLOW_VERSION}" in output
        assert f" deploy --version {FLOW_VERSION}" in output

    @pytest.mark.usefixtures("zerv_flow")
    def test_build_failure_stops_deploy(self) -> None:
        space = FailingBuildSpace(calls=[])

        result = _invoke(space, ["bd", "--version", "2.0.0"])

        assert result.exit_code == 1
        assert space.calls == [("build", "2.0.0")]

    @pytest.mark.usefixtures("zerv_flow")
    def test_writes_no_manifest(self) -> None:
        space = ManifestDockerSpace(calls=[], manifest_writes=[])

        result = _invoke(space, ["bd"])

        assert result.exit_code == 0
        assert space.manifest_writes == []
