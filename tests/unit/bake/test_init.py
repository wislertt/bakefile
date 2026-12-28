from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from types import ModuleType
from unittest.mock import patch

import pytest

import bake
import bake.ui
import bake.utils
from bake.bakebook.stepped import SteppedOptions, stepped_command, stepped_options
from bake.steps.init import InitStep
from bake.steps.steps import Skip, Step, StepOutcome, Steps, StepsError, Warn
from tests.utils.lazy_exports import real_import, type_checking_names

# the attribute `bake.ui.run` is the function
RUN = import_module("bake.ui.run")

STEPPED_EXPORTS = {
    "InitStep": InitStep,
    "Skip": Skip,
    "Step": Step,
    "StepOutcome": StepOutcome,
    "SteppedOptions": SteppedOptions,
    "Steps": Steps,
    "StepsError": StepsError,
    "Warn": Warn,
    "stepped_command": stepped_command,
    "stepped_options": stepped_options,
}


@pytest.fixture
def uncached_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(vars(bake), "__version__", raising=False)


def test_version_is_the_dist_version() -> None:
    assert bake.__version__ == version("bakefile")


def test_from_import_version_is_the_dist_version() -> None:
    from bake import __version__

    assert __version__ == version("bakefile")


@pytest.mark.usefixtures("uncached_version")
def test_version_is_read_on_first_access() -> None:
    with patch("importlib.metadata.version", return_value="9.9.9"):
        assert bake.__version__ == "9.9.9"


@pytest.mark.usefixtures("uncached_version")
def test_version_falls_back_without_dist_metadata() -> None:
    with patch("importlib.metadata.version", side_effect=PackageNotFoundError):
        assert bake.__version__ == "0.0.0"


@pytest.mark.usefixtures("uncached_version")
def test_dir_lists_version_before_first_access() -> None:
    assert "__version__" in dir(bake)


@pytest.mark.usefixtures("uncached_version")
def test_star_import_includes_version() -> None:
    namespace: dict[str, object] = {}
    exec("from bake import *", namespace)
    assert namespace["__version__"] == version("bakefile")


@pytest.mark.parametrize("name", sorted(STEPPED_EXPORTS))
def test_exports_the_stepped_engine_like_command(name: str) -> None:
    namespace: dict[str, object] = {}
    exec(f"from bake import {name}", namespace)
    assert name in bake.__all__
    assert namespace[name] is STEPPED_EXPORTS[name]


def test_type_checkers_see_every_public_name() -> None:
    assert type_checking_names(bake) == set(bake.__all__)
    assert type_checking_names(bake.ui) == set(bake.ui.__all__)
    assert type_checking_names(RUN) == set(RUN.__all__)


@pytest.mark.parametrize("name", sorted({*bake.__all__} - {"__version__"}))
def test_lazy_name_is_the_object_its_module_defines(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(vars(bake), name, raising=False)

    assert getattr(bake, name) is real_import(bake, name)


@pytest.mark.parametrize("package", [bake, bake.ui, RUN, bake.utils])
def test_unknown_name_raises_attribute_error(package: ModuleType) -> None:
    with pytest.raises(AttributeError, match="no_such_name"):
        package.no_such_name  # noqa: B018


@pytest.mark.parametrize("package", [bake, bake.ui, RUN, bake.utils])
def test_dir_lists_every_public_name(package: ModuleType) -> None:
    assert set(dir(package)) >= set(package.__all__)
