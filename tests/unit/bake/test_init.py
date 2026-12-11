from importlib.metadata import PackageNotFoundError, version
from unittest.mock import patch

import pytest

import bake
from bake.bakebook.stepped import SteppedOptions, stepped_command, stepped_options
from bake.steps.init import InitStep, LazyInitStep
from bake.steps.steps import Skip, Step, StepOutcome, Steps, StepsError, Warn

STEPPED_EXPORTS = {
    "InitStep": InitStep,
    "LazyInitStep": LazyInitStep,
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
