import pytest
import typer
from typer.testing import CliRunner

from bake import Bakebook
from bake.ui.logger import strip_ansi
from bakelib import BaseServiceUtils

runner = CliRunner()


class InfraBakebook(BaseServiceUtils, Bakebook):
    service_name: str | None = "infra"
    calls: list[str]

    def build(self) -> None:
        self.calls.append("build")

    def deploy(self) -> None:
        self.calls.append("deploy")


class FailingBuildBakebook(InfraBakebook):
    def build(self) -> None:
        self.calls.append("build")
        raise typer.Exit(1)


class TestStubs:
    @pytest.mark.parametrize("name", ["build", "deploy", "assert-deploy", "destroy"])
    def test_stub_reports_not_available_and_exits_1(self, name: str) -> None:
        result = runner.invoke(BaseServiceUtils()._app, [name])

        assert result.exit_code == 1
        assert f"Command '{name}' is not available" in strip_ansi(result.output)


class TestBd:
    def test_runs_build_then_deploy(self) -> None:
        bakebook = InfraBakebook(calls=[])

        result = runner.invoke(bakebook._app, ["bd"])

        assert result.exit_code == 0
        assert bakebook.calls == ["build", "deploy"]

    def test_build_failure_stops_deploy(self) -> None:
        bakebook = FailingBuildBakebook(calls=[])

        result = runner.invoke(bakebook._app, ["bd"])

        assert result.exit_code == 1
        assert bakebook.calls == ["build"]

    def test_takes_no_version(self) -> None:
        result = runner.invoke(InfraBakebook(calls=[])._app, ["bd", "--version", "1.2.3"])

        assert result.exit_code == 2
