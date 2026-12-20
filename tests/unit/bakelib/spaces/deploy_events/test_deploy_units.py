from pathlib import Path

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import BaseDeployableSpace, MetaBakebook, SubBakebook
from bakelib.bakebooks.meta.bakebook import ENV__BAKE_DECLARED_DEPLOY_UNITS
from bakelib.spaces.deploy_events import DeployEventsSpace
from tests.utils.stepped import invoke


class Service(DeployEventsSpace, BaseDeployableSpace): ...


class NamedService(Service):
    service_name: str | None = "api"


class Root(DeployEventsSpace, BaseDeployableSpace, MetaBakebook): ...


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
    def test_a_root_meta_bakebook_knows_each_sub_bakebook_s_folder(self) -> None:
        root = Root(sub_bakebooks=["services/*", "jobs/nightly"])

        assert root._get_deploy_units() == {
            "default",
            "services/api",
            "services/web",
            "jobs/nightly",
        }

    def test_an_entry_s_deploy_units_replace_its_folder(self) -> None:
        root = Root(sub_bakebooks=[SubBakebook("services/api", deploy_units=["api"])])

        assert root._get_deploy_units() == {"default", "api"}

    def test_a_bakebook_without_meta_bakebook_has_its_own_units(self) -> None:
        assert Service()._get_deploy_units() == {"default"}


def _check(folder: Path, space: DeployEventsSpace) -> tuple[int, str]:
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
        space: type[DeployEventsSpace],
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

    def test_run_outside_a_meta_bakebook_fails_saying_so(
        self, api: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(ENV__BAKE_DECLARED_DEPLOY_UNITS, raising=False)

        code, output = _check(api, Service())

        assert code == 1
        assert "run it from the root bakebook: bake foreach check-deploy-units" in output
