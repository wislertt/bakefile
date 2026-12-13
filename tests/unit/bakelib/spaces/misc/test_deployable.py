import importlib.util
import re
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Annotated, Unpack
from unittest.mock import MagicMock, patch

import pytest
import typer

from bake import Context, Step, SteppedOptions, Steps
from bake.ui.logger import strip_ansi
from bakelib import BaseDeployableSpace, BaseServiceUtils, BaseVersionedDeployableSpace
from tests.utils.stepped import commands_ran, echo, invoke, plan_every_stepped_command


class Infra(BaseDeployableSpace):
    def _get_build_steps(self, **options: object) -> Steps[Step]:
        return super()._get_build_steps(**options).add({"tf-plan": Step(echo(self, "plan"))})

    def _get_deploy_steps(self, **options: object) -> Steps[Step]:
        return super()._get_deploy_steps(**options).add({"tf-apply": Step(echo(self, "apply"))})


def _fail() -> None:
    raise RuntimeError("step failed")


class Failing(BaseDeployableSpace):
    def _get_build_steps(self, **options: object) -> Steps[Step]:
        return (
            super()
            ._get_build_steps(**options)
            .add({"broken": Step(_fail), "never-build": Step(echo(self, "never"))})
        )

    def _get_deploy_steps(self, **options: object) -> Steps[Step]:
        return (
            super()
            ._get_deploy_steps(**options)
            .add({"broken-deploy": Step(_fail), "never-deploy": Step(echo(self, "never"))})
        )

    def _get_check_deploy_steps(self, **options: object) -> Steps[Step]:
        return (
            super()
            ._get_check_deploy_steps(**options)
            .add({"first-check": Step(_fail), "second-check": Step(echo(self, "second-check"))})
        )


FLOW_VERSION = "1.3.0-alpha.2"


class Docker(BaseVersionedDeployableSpace):
    service_name: str | None = "api"

    def _get_build_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = super()._get_build_steps(version, **options)
        return steps.add({"image-build": Step(echo(self, f"build-{version}"))})

    def _get_deploy_steps(self, *, version: str | None = None, **options: object) -> Steps[Step]:
        steps = super()._get_deploy_steps(version=version, **options)
        return steps.add({"image-deploy": Step(echo(self, f"deploy-{version}"))})

    def _get_check_deploy_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, **options)
        return steps.add({"image-running": Step(echo(self, f"running-{version}"))})


class ManifestDocker(Docker):
    manifest_writes: list[str]

    def _get_version(self) -> str:
        return "0.1.0"

    def _set_version(self, value: str) -> None:
        self.manifest_writes.append(value)


@pytest.fixture
def zerv_flow() -> Generator[MagicMock]:
    with patch("zerv.flow", return_value=FLOW_VERSION) as flow:
        yield flow


class TestUnversioned:
    def test_build_runs_the_steps_a_space_adds(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["build"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["plan"]

    def test_bd_runs_build_then_deploy(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["bd"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["plan", "apply"]

    def test_bd_plan_shows_both_members_steps(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["bd", "--plan"], real_ctx)

        assert result.exit_code == 0, result.output
        out = strip_ansi(result.output)
        assert re.search(r"^build\s+tf-plan\b", out, re.MULTILINE)
        assert re.search(r"^deploy\s+tf-apply\b", out, re.MULTILINE)
        assert commands_ran(result.output) == []

    def test_bd_selects_steps_by_name(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["bd", "--exclude", "tf-plan"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["apply"]

    def test_deploy_runs_one_included_step(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["deploy", "--no-tiers", "--include", "tf-apply"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["apply"]

    @pytest.mark.parametrize("name", ["build", "deploy", "bd"])
    def test_a_failed_step_stops_the_command(self, real_ctx: Context, name: str) -> None:
        result = invoke(Failing(), [name], real_ctx)

        assert result.exit_code == 1
        assert "never" not in commands_ran(result.output)

    def test_check_deploy_runs_every_check_when_one_fails(self, real_ctx: Context) -> None:
        result = invoke(Failing(), ["check-deploy"], real_ctx)

        assert result.exit_code == 1
        assert commands_ran(result.output) == ["second-check"]

    def test_check_deploy_with_no_checks_passes_and_says_so(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "No checks for this project." in strip_ansi(result.output)

    def test_check_deploy_help(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["--help"], real_ctx)

        assert "Check that the deployment succeeded and is healthy" in strip_ansi(result.output)
        assert "assert-deploy" not in strip_ansi(result.output)

    def test_takes_no_version(self, real_ctx: Context) -> None:
        result = invoke(Infra(), ["bd", "--version", "1.2.3"], real_ctx)

        assert result.exit_code == 2


class TestVersioned:
    def test_bd_passes_the_given_version_to_both(
        self, real_ctx: Context, zerv_flow: MagicMock
    ) -> None:
        result = invoke(Docker(), ["bd", "--version", "2.0.0"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["build-2.0.0", "deploy-2.0.0"]
        zerv_flow.assert_not_called()

    def test_bd_without_version_resolves_it_once(
        self, real_ctx: Context, zerv_flow: MagicMock
    ) -> None:
        result = invoke(Docker(), ["bd"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == [f"build-{FLOW_VERSION}", f"deploy-{FLOW_VERSION}"]
        assert zerv_flow.call_count == 1

    def test_bd_plan_shows_both_members_steps(self, real_ctx: Context) -> None:
        result = invoke(Docker(), ["bd", "--version", "2.0.0", "--plan"], real_ctx)

        assert result.exit_code == 0, result.output
        out = strip_ansi(result.output)
        assert re.search(r"^build\s+image-build\b", out, re.MULTILINE)
        assert re.search(r"^deploy\s+image-deploy\b", out, re.MULTILINE)

    @pytest.mark.usefixtures("zerv_flow")
    def test_build_without_version_resolves_it(self, real_ctx: Context) -> None:
        result = invoke(Docker(), ["build"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == [f"build-{FLOW_VERSION}"]

    @pytest.mark.usefixtures("zerv_flow")
    def test_deploy_without_version_leaves_it_to_the_space(self, real_ctx: Context) -> None:
        result = invoke(Docker(), ["deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["deploy-None"]

    @pytest.mark.parametrize(
        ("args", "expected"),
        [([], FLOW_VERSION), (["--version", "2.0.0"], "2.0.0")],
        ids=["resolved", "given"],
    )
    @pytest.mark.usefixtures("zerv_flow")
    def test_check_deploy_takes_the_version_build_would(
        self, real_ctx: Context, args: list[str], expected: str
    ) -> None:
        result = invoke(Docker(), ["check-deploy", *args], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == [f"running-{expected}"]

    @pytest.mark.usefixtures("zerv_flow")
    def test_check_deploy_with_no_checks_passes_and_says_so(self, real_ctx: Context) -> None:
        result = invoke(BaseVersionedDeployableSpace(), ["check-deploy"], real_ctx)

        assert result.exit_code == 0, result.output
        assert "No checks for this project." in strip_ansi(result.output)

    @pytest.mark.usefixtures("zerv_flow")
    def test_bd_writes_no_manifest(self, real_ctx: Context) -> None:
        space = ManifestDocker(manifest_writes=[])

        result = invoke(space, ["bd"], real_ctx)

        assert result.exit_code == 0, result.output
        assert space.manifest_writes == []


EnvOption = Annotated[str, typer.Option(help="Env to deploy to")]


class EnvService(Docker):
    def deploy(
        self, version: str | None = None, env: EnvOption = "dev", **_: Unpack[SteppedOptions]
    ) -> Steps[Step]:
        return self._get_deploy_steps(version=version, env=env)

    def _get_deploy_steps(  # ty: ignore[incompatible-method-override]
        self, *, version: str | None = None, env: str = "dev", **options: object
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(version=version, **options)
        return steps.add({"env-rollout": Step(echo(self, f"rollout-{env}"))})


class TypoEnvService(Docker):
    def _get_deploy_steps(  # ty: ignore[incompatible-method-override]
        self, *, version: str | None = None, env: str = "dev", **options: object
    ) -> Steps[Step]:
        return super()._get_deploy_steps(version=version, envv=env, **options)


class TestOptions:
    def test_an_option_a_space_adds_reaches_its_builder_through_the_relay(
        self, real_ctx: Context
    ) -> None:
        result = invoke(EnvService(), ["deploy", "--version", "1.0.0", "--env", "prod"], real_ctx)

        assert result.exit_code == 0, result.output
        assert commands_ran(result.output) == ["deploy-1.0.0", "rollout-prod"]

    def test_an_option_no_builder_takes_fails_with_python_error(self, real_ctx: Context) -> None:
        result = invoke(TypoEnvService(), ["deploy", "--plan"], real_ctx)

        assert isinstance(result.exception, TypeError)
        assert "unexpected keyword argument 'envv'" in str(result.exception)


@pytest.mark.usefixtures("zerv_flow")
@pytest.mark.parametrize(
    "space", [BaseDeployableSpace, Infra, BaseVersionedDeployableSpace, Docker]
)
def test_every_stepped_command_plans(
    real_ctx: Context, space: type[BaseDeployableSpace | BaseVersionedDeployableSpace]
) -> None:
    planned = plan_every_stepped_command(space(), real_ctx)

    assert {name: planned[name] for name in ("build", "deploy", "bd", "check-deploy")} == {
        "build": 0,
        "deploy": 0,
        "bd": 0,
        "check-deploy": 0,
    }


PROJECT_BAKEFILE = """\
from bakelib import BaseServiceUtils


class Infra(BaseServiceUtils):
    service_name: str | None = "infra"
"""


OLD_PATH_BAKEFILE = PROJECT_BAKEFILE.replace("from bakelib ", "from bakelib.bakebooks.misc ")


def _load_project_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str = PROJECT_BAKEFILE
) -> BaseDeployableSpace:
    path = tmp_path / "bakefile.py"
    path.write_text(text)
    spec = importlib.util.spec_from_file_location("deployable_project_bakefile", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # as bake loads a bakefile.py
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module.Infra()


class TestBaseServiceUtilsAlias:
    @pytest.mark.parametrize("name", ["build", "deploy", "bd", "check-deploy"])
    def test_has_the_deployable_commands(self, real_ctx: Context, name: str) -> None:
        result = invoke(BaseServiceUtils(), [name], real_ctx)

        assert result.exit_code == 0, result.output

    def test_lint_fails_while_the_rename_migration_applies(
        self, real_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        space = _load_project_space(tmp_path, monkeypatch)

        result = invoke(space, ["lint", "--no-tiers", "--include", "pending-migrations"], real_ctx)

        assert result.exit_code != 0
        assert "Migration rename-base-service-utils applies" in strip_ansi(result.output)

    def test_setup_dev_renames_it_to_base_deployable_space(
        self, real_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        space = _load_project_space(tmp_path, monkeypatch)

        result = invoke(
            space, ["setup-dev", "--no-tiers", "--include", "apply-migrations"], real_ctx
        )

        assert result.exit_code == 0, result.output
        assert (tmp_path / "bakefile.py").read_text() == PROJECT_BAKEFILE.replace(
            "BaseServiceUtils", "BaseDeployableSpace"
        )

    def test_the_deprecated_import_path_still_imports_it(self) -> None:
        from bakelib.bakebooks import misc

        assert misc.BaseServiceUtils is BaseServiceUtils

    def test_setup_dev_moves_the_deprecated_import_path_to_bakelib(
        self, real_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        space = _load_project_space(tmp_path, monkeypatch, OLD_PATH_BAKEFILE)

        result = invoke(
            space, ["setup-dev", "--no-tiers", "--include", "apply-migrations"], real_ctx
        )

        assert result.exit_code == 0, result.output
        assert (tmp_path / "bakefile.py").read_text() == PROJECT_BAKEFILE.replace(
            "BaseServiceUtils", "BaseDeployableSpace"
        )

    def test_a_project_on_base_deployable_space_has_nothing_to_migrate(
        self, real_ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        result = invoke(
            Infra(), ["lint", "--no-tiers", "--include", "pending-migrations"], real_ctx
        )

        assert result.exit_code == 0, result.output
