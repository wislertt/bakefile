from pathlib import Path

import pytest
import typer
from typer.main import get_command_name

from bake import Bakebook, Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import BaseDeployableSpace, MetaBakebook, SubBakebook
from bakelib.spaces.deploy_events import RootDeployEventsSpace, UnitDeployEventsSpace
from bakelib.utils.deploy_units import ENV__BAKE_DECLARED_DEPLOY_UNITS
from tests.unit.bakelib.spaces.deploy_events.test_regressed_in import FakeGit
from tests.utils.stepped import invoke


class Service(UnitDeployEventsSpace, BaseDeployableSpace): ...


class NamedService(Service):
    service_name: str | None = "api"


class Standalone(RootDeployEventsSpace, UnitDeployEventsSpace, BaseDeployableSpace): ...


class Root(RootDeployEventsSpace, BaseDeployableSpace, MetaBakebook): ...


class MetaFirstRoot(MetaBakebook, RootDeployEventsSpace, BaseDeployableSpace): ...


class ReportRoot(RootDeployEventsSpace, MetaBakebook): ...


class MetaFirstReportRoot(MetaBakebook, RootDeployEventsSpace): ...


class NamedReportRoot(ReportRoot):
    service_name: str | None = "gateway"


class NamedRoot(Root):
    service_name: str | None = "gateway"


class OwnUnitRoot(Root):
    def _get_deploy_unit(self) -> str:
        return "site"


class FlowRoot(Root):
    def _get_flow_deploy_units(self) -> set[str]:
        return {"env"}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".git").mkdir()
    for folder in ["services/api", "services/web", "jobs/nightly"]:
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "bakefile.py").write_text("")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.usefixtures("repo")
class TestRootUnits:
    @pytest.mark.parametrize("root", [Root, MetaFirstRoot, ReportRoot, MetaFirstReportRoot])
    def test_a_root_meta_bakebook_knows_each_sub_bakebook_s_folder(
        self, root: type[RootDeployEventsSpace]
    ) -> None:
        units = root(sub_bakebooks=["services/*", "jobs/nightly"])._get_deploy_units()

        assert units == {"services/api", "services/web", "jobs/nightly"}

    def test_an_entry_s_deploy_units_replace_its_folder(self) -> None:
        root = Root(sub_bakebooks=[SubBakebook("services/api", deploy_units=["api"])])

        assert root._get_deploy_units() == {"api"}

    @pytest.mark.parametrize(
        ("root", "own"),
        [
            (NamedRoot, {"gateway"}),
            (OwnUnitRoot, {"site"}),
            (FlowRoot, {"default", "env"}),
            (NamedReportRoot, {"gateway"}),
        ],
    )
    def test_a_root_that_deploys_itself_keeps_its_own_unit(
        self, root: type[RootDeployEventsSpace], own: set[str]
    ) -> None:
        units = root(sub_bakebooks=["services/api"])._get_deploy_units()

        assert units == {*own, "services/api"}

    @pytest.mark.parametrize("root", [Standalone, RootDeployEventsSpace])
    def test_a_bakebook_without_meta_bakebook_has_its_own_units(
        self, root: type[RootDeployEventsSpace]
    ) -> None:
        assert root()._get_deploy_units() == {"default"}


class TestOneServiceMonorepo:
    @pytest.fixture
    def git(self, repo: Path, monkeypatch: pytest.MonkeyPatch) -> FakeGit:
        _ = repo
        fake = FakeGit(remote_tags=("v1.2.3",))
        monkeypatch.setattr(Context, "run", fake.run)
        return fake

    def _check(self, git: FakeGit, value: str) -> None:
        git.trailers = f"Regressed-in: {value}\n"
        with context(dry_run=False):
            Root(sub_bakebooks=["services/api"]).check_regressed_in(
                body=f"Fix it.\n\nRegressed-in: {value}"
            )

    @pytest.mark.parametrize("value", ["v1.2.3", "services/api@v1.2.3"])
    def test_a_bare_tag_or_the_one_unit_passes(self, git: FakeGit, value: str) -> None:
        self._check(git, value)

    def test_the_root_s_phantom_default_unit_is_refused(
        self, git: FakeGit, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(typer.Exit):
            self._check(git, "default@v1.2.3")

        assert "names 'default', not a Deploy unit of this repo: services/api" in strip_ansi(
            " ".join(capsys.readouterr().err.split())
        )


def test_check_regressed_in_fails_on_a_sub_bakebook_folder_that_is_no_valid_unit(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "apps/my app").mkdir(parents=True)
    (repo / "apps/my app/bakefile.py").write_text("")

    with pytest.raises(typer.Exit), context(dry_run=False):
        Root(sub_bakebooks=["services/api", "apps/*"]).check_regressed_in(body="")

    error = strip_ansi(" ".join(capsys.readouterr().err.split()))
    assert "'apps/my app' is not a valid Deploy unit" in error


def _check(folder: Path, space: UnitDeployEventsSpace) -> tuple[int, str]:
    result = invoke(space, ["check-deploy-units"], context(chdir=folder, dry_run=False))
    return result.exit_code, strip_ansi(" ".join(result.output.split()))


class TestCheckDeployUnits:
    @pytest.fixture
    def api(self, repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.chdir(repo / "services/api")
        return repo / "services/api"

    @pytest.mark.parametrize(
        ("space", "declared", "unit"),
        [(Service, "services/api", "services/api"), (NamedService, "api,worker", "api")],
    )
    def test_a_sub_bakebook_whose_units_the_root_declares_passes(
        self,
        api: Path,
        monkeypatch: pytest.MonkeyPatch,
        space: type[UnitDeployEventsSpace],
        declared: str,
        unit: str,
    ) -> None:
        monkeypatch.setenv(ENV__BAKE_DECLARED_DEPLOY_UNITS, declared)

        code, output = _check(api, space())

        assert (code, output) == (
            0,
            f"✓ The root bakebook declares this bakebook's Deploy units: {unit}",
        )

    @pytest.mark.parametrize("declared", ["services/api", ""])
    def test_a_unit_the_root_does_not_declare_fails_naming_it_and_the_fix(
        self, api: Path, monkeypatch: pytest.MonkeyPatch, declared: str
    ) -> None:
        monkeypatch.setenv(ENV__BAKE_DECLARED_DEPLOY_UNITS, declared)

        code, output = _check(api, NamedService())

        assert code == 1
        assert "Deploy unit 'api' is not declared by the root bakebook" in output
        assert f"it declares: {declared or 'none'}" in output
        assert "add it to deploy_units= of this bakebook's SubBakebook entry" in output

    @pytest.mark.parametrize("folder", ["packages/@acme/api", "apps/my app"])
    def test_a_folder_that_is_no_valid_unit_fails_naming_the_fix(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch, folder: str
    ) -> None:
        (repo / folder).mkdir(parents=True)
        monkeypatch.chdir(repo / folder)
        monkeypatch.setenv(ENV__BAKE_DECLARED_DEPLOY_UNITS, folder)

        code, output = _check(repo / folder, Service())

        assert code == 1
        assert f"{folder!r} is not a valid Deploy unit" in output
        assert "Set service_name on the bakebook, or deploy_units= on its SubBakebook" in output

    def test_run_outside_a_meta_bakebook_fails_saying_so(
        self, api: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(ENV__BAKE_DECLARED_DEPLOY_UNITS, raising=False)

        code, output = _check(api, Service())

        assert code == 1
        assert "run it from the root bakebook: bake foreach check-deploy-units" in output

    def test_a_sub_bakebook_checks_only_its_own_units_not_its_flow_s(
        self, api: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # a zerv flow refuses a non-root bakebook, so its units are stubbed here
        class FlowService(Service):
            def _get_flow_deploy_units(self) -> set[str]:
                return {"env"}

        monkeypatch.setenv(ENV__BAKE_DECLARED_DEPLOY_UNITS, "services/api")

        assert _check(api, FlowService()) == (
            0,
            "✓ The root bakebook declares this bakebook's Deploy units: services/api",
        )


def _commands(bakebook: Bakebook) -> set[str]:
    return {
        command.name or get_command_name(getattr(command.callback, "__name__", ""))
        for command in bakebook._app.registered_commands
    }


ROOT_COMMANDS = {"deploy-report", "check-regressed-in"}
UNIT_COMMANDS = {"deploy", "bd", "destroy", "build", "check-deploy-units"}
# the root's checks cover its units; a unit's check its own deploy
BOTH_COMMANDS = {"check-deploy"}


class TestCommands:
    @pytest.mark.parametrize("root", [RootDeployEventsSpace, ReportRoot, MetaFirstReportRoot])
    def test_a_root_listing_only_the_root_space_reports_and_deploys_nothing(
        self, root: type[RootDeployEventsSpace]
    ) -> None:
        commands = _commands(root())

        assert commands >= ROOT_COMMANDS | BOTH_COMMANDS
        assert not UNIT_COMMANDS & commands

    def test_a_sub_bakebook_listing_only_the_unit_space_deploys_and_reports_nothing(
        self,
    ) -> None:
        commands = _commands(Service())

        assert commands >= UNIT_COMMANDS | BOTH_COMMANDS
        assert not ROOT_COMMANDS & commands

    def test_a_standalone_bakebook_listing_both_has_every_command(self) -> None:
        assert _commands(Standalone()) >= ROOT_COMMANDS | UNIT_COMMANDS

    def test_deploy_pushes_its_own_events_so_no_command_records_them(self) -> None:
        assert "record-deploy-events" not in _commands(Standalone())
