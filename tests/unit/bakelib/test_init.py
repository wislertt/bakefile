import sys
from importlib.metadata import PackageNotFoundError, version
from unittest.mock import patch

import pytest

import bakelib
from tests.utils.lazy_exports import real_import, type_checking_names
from tests.utils.quick_cases import mark_slow_except

EXPORTS = {
    "DIST_DOWNLOAD_DIRS",
    "DistDownload",
    "LINT_PHASES",
    "LINT_DEFAULT_TIER",
    "LINT_TIERS",
    "PROJECT_PHASE",
    "SETUP_DEV_PHASES",
    "SETUP_DEV_DEFAULT_TIER",
    "SETUP_DEV_TIERS",
    "TEST_PHASES",
    "TEST_DEFAULT_TIER",
    "TEST_TIERS",
    "UPDATE_PHASES",
    "UPDATE_DEFAULT_TIER",
    "UPDATE_TIERS",
    "BaseDeployableSpace",
    "BaseEnv",
    "BaseFactory",
    "BaseLibSpace",
    "BaseNodeSpace",
    "BaseSpace",
    "BaseVersionedDeployableSpace",
    "BuildTarget",
    "BunSpace",
    "CiStep",
    "DeployJob",
    "CiVars",
    "CleanUtils",
    "DesignPrinciplesFactory",
    "DevEnvBakebook",
    "DvcSpace",
    "EnvBakebook",
    "EnvBakebooks",
    "CodecovSpace",
    "FnoxSpace",
    "GitHubSettingsSpace",
    "GcpLandingZoneEnv",
    "GcpLandingZoneSubEnv",
    "GitHook",
    "GitHubLabel",
    "GitHubRepositorySetting",
    "GitHubRuleset",
    "GitHubActionsSpace",
    "LintStep",
    "LintSteps",
    "LocalMarkdownTrackerFactory",
    "SetupDevStep",
    "SetupDevSteps",
    "TestStep",
    "TestSteps",
    "TestTier",
    "UpdateStep",
    "UpdateSteps",
    "ManagedFile",
    "MediaDvcSpace",
    "MetaBakebook",
    "ForeachCommand",
    "SubBakebook",
    "Migration",
    "MintlifySpace",
    "NodeLibSpace",
    "NpmSpace",
    "OptIn",
    "ProdEnvBakebook",
    "PreCommitSpace",
    "PythonLibSpace",
    "PythonSpace",
    "QuickTestSpace",
    "RegistryJob",
    "RenovateSpace",
    "RootCheckStep",
    "RootDeployEventsSpace",
    "RustLibSpace",
    "RustSpace",
    "SecretUtils",
    "SecurityGitHubActionsSpace",
    "SonarQubeSpace",
    "StagingEnvBakebook",
    "SubmodulesSpace",
    "TokenPermission",
    "TrivySpace",
    "UnitDeployEventsSpace",
    "ZervFlowFactory",
    "ZervFlowGitHubActionsSpace",
    "ZervFlowGitHubSettingsSpace",
    "__version__",
    "get_bakebook",
    "params",
    "suppress",
}

RENAMED = [
    "GitHubActionsTools",
    "ZervGitHubActionsTools",
    "GitHubActionsEnvVars",
    "SubmodulesUtils",
    "DevEnvMixin",
    "StagingEnvMixin",
    "ProdEnvMixin",
    "ServiceSpaceMixin",
    "BaseServiceSpace",
]

# the stepped engine moved into bake, with no re-export from bakelib
MOVED_TO_BAKE = [
    "Skip",
    "Step",
    "StepOutcome",
    "SteppedOptions",
    "Steps",
    "Warn",
    "run_stepped",
    "stepped_command",
]


LAZY_EXPORTS = sorted(EXPORTS - {"__version__"})
# a few kinds of object; the test of `import *` checks every name quickly
QUICK_EXPORTS = {
    "BaseEnv",
    "BaseSpace",
    "LINT_PHASES",
    "ManagedFile",
    "PROJECT_PHASE",
    "PythonSpace",
    "SecretUtils",
    "TestTier",
    "get_bakebook",
    "params",
}


@pytest.fixture
def uncached(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in EXPORTS:
        monkeypatch.delitem(vars(bakelib), name, raising=False)


@pytest.fixture
def uncached_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(vars(bakelib), "__version__", raising=False)


def test_version_is_the_dist_version() -> None:
    assert bakelib.__version__ == version("bakefile")


def test_from_import_version_is_the_dist_version() -> None:
    from bakelib import __version__

    assert __version__ == version("bakefile")


@pytest.mark.usefixtures("uncached_version")
def test_version_is_read_on_first_access() -> None:
    with patch("importlib.metadata.version", return_value="9.9.9"):
        assert bakelib.__version__ == "9.9.9"


@pytest.mark.usefixtures("uncached_version")
def test_version_falls_back_without_dist_metadata() -> None:
    with patch("importlib.metadata.version", side_effect=PackageNotFoundError):
        assert bakelib.__version__ == "0.0.0"


@pytest.mark.usefixtures("uncached_version")
def test_dir_lists_version_before_first_access() -> None:
    assert "__version__" in dir(bakelib)


@pytest.mark.usefixtures("uncached_version")
def test_star_import_includes_version() -> None:
    namespace: dict[str, object] = {}
    exec("from bakelib import *", namespace)
    assert namespace["__version__"] == version("bakefile")


def test_unknown_name_raises_attribute_error() -> None:
    with pytest.raises(AttributeError, match="no_such_name"):
        bakelib.no_such_name  # noqa: B018


def test_exports_every_public_reusable_bakebook_and_extension_point() -> None:
    assert set(bakelib.__all__) == EXPORTS
    assert all(hasattr(bakelib, name) for name in EXPORTS)


@pytest.mark.parametrize("name", RENAMED)
def test_renamed_names_are_gone(name: str) -> None:
    with pytest.raises(ImportError):
        exec(f"from bakelib import {name}")


@pytest.mark.parametrize("name", MOVED_TO_BAKE)
def test_names_moved_to_bake_are_gone(name: str) -> None:
    with pytest.raises(ImportError):
        exec(f"from bakelib import {name}")


def test_lazy_table_type_checking_imports_and_all_name_the_same_set() -> None:
    table = {*bakelib._EXPORTS, *bakelib._SUBMODULES, "__version__"}
    assert table == type_checking_names(bakelib) == set(bakelib.__all__)


@pytest.mark.usefixtures("uncached")
@pytest.mark.parametrize(
    "name",
    mark_slow_except(QUICK_EXPORTS, ((name, pytest.param(name)) for name in LAZY_EXPORTS)),
)
def test_attribute_and_from_import_give_the_object_its_module_defines(name: str) -> None:
    from_import: dict[str, object] = {}
    exec(f"from bakelib import {name}", from_import)
    assert from_import[name] is real_import(bakelib, name)
    assert getattr(bakelib, name) is real_import(bakelib, name)


@pytest.mark.usefixtures("uncached")
def test_star_import_gives_the_objects_each_module_defines() -> None:
    star: dict[str, object] = {}
    exec("from bakelib import *", star)
    assert [name for name in LAZY_EXPORTS if star[name] is not real_import(bakelib, name)] == []


@pytest.mark.usefixtures("uncached")
def test_dir_lists_every_public_name_before_first_access() -> None:
    assert set(dir(bakelib)) >= EXPORTS


def test_dir_lists_only_the_public_names() -> None:
    assert dir(bakelib) == sorted(EXPORTS)


@pytest.mark.usefixtures("uncached")
def test_a_failing_part_raises_its_import_error_on_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "bakelib.spaces.node", None)
    with pytest.raises(ModuleNotFoundError, match=r"bakelib\.spaces\.node"):
        exec("from bakelib import BunSpace")
    assert bakelib.PythonSpace is real_import(bakelib, "PythonSpace")
