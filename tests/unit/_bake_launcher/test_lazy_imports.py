import sys
from collections.abc import Callable, Iterator

import pytest

from _bake_launcher import lazy_imports
from tests.utils.startup_trace import LAZY_IMPORTS, needs_lazy_imports


@pytest.mark.parametrize(
    "importer",
    [
        "bake",
        "bake.cli.bake.main",
        "bakelib.spaces.python",
        "_bake_launcher.cli",
        "typer.main",
        "pydantic_settings.sources",
        "zerv",
        "json.decoder",
        "__main__",
    ],
)
def test_defers_imports_made_by_bake_its_dependencies_and_the_standard_library(
    importer: str,
) -> None:
    assert lazy_imports.defers(importer, "anything", None)


@pytest.mark.parametrize("importer", ["bakefile", "helpers", "tasks.deploy", "numpy", "bakery"])
def test_keeps_imports_made_by_the_bakefile_and_other_packages_eager(importer: str) -> None:
    assert not lazy_imports.defers(importer, "anything", None)


@pytest.fixture
def lazy_state() -> Iterator[Callable[[], tuple[str, object]]]:
    def state() -> tuple[str, object]:
        if LAZY_IMPORTS:
            return sys.get_lazy_imports(), sys.get_lazy_imports_filter()
        return "unsupported", None

    yield state
    # enable() changes the whole test process, so put the default back
    if LAZY_IMPORTS:
        sys.set_lazy_imports_filter(None)
        sys.set_lazy_imports("normal")


@needs_lazy_imports
def test_enable_turns_lazy_imports_on_with_the_filter(
    lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHON_LAZY_IMPORTS", raising=False)

    lazy_imports.enable()

    assert lazy_state() == ("all", lazy_imports.defers)


@needs_lazy_imports
@pytest.mark.parametrize("mode", ["normal", "all"])
def test_enable_leaves_lazy_imports_alone_when_the_user_sets_a_mode(
    mode: str, lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHON_LAZY_IMPORTS", mode)

    lazy_imports.enable()

    assert lazy_state() == ("normal", None)


@pytest.mark.skipif(LAZY_IMPORTS, reason="Python 3.15+ has lazy imports")
def test_enable_does_nothing_before_python_3_15(
    lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHON_LAZY_IMPORTS", raising=False)

    lazy_imports.enable()

    assert lazy_state() == ("unsupported", None)
