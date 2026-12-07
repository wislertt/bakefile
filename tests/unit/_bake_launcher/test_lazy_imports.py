import importlib.metadata
import sys
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

from _bake_launcher import lazy_imports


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


LAZY_IMPORTS = sys.version_info >= (3, 15)


@pytest.fixture
def lazy_state() -> Iterator[Callable[[], tuple[str, object]]]:
    def state() -> tuple[str, object]:
        if sys.version_info >= (3, 15):
            return sys.get_lazy_imports(), sys.get_lazy_imports_filter()
        return "unsupported", None

    yield state
    # enable() changes the whole test process, so put the default back
    if sys.version_info >= (3, 15):
        sys.set_lazy_imports_filter(None)
        sys.set_lazy_imports("normal")


@pytest.mark.skipif(not LAZY_IMPORTS, reason="PEP 810 lazy imports need Python 3.15")
def test_enable_turns_lazy_imports_on_with_the_filter(
    lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHON_LAZY_IMPORTS", raising=False)

    lazy_imports.enable()

    assert lazy_state() == ("all", lazy_imports.defers)


@pytest.mark.skipif(not LAZY_IMPORTS, reason="PEP 810 lazy imports need Python 3.15")
@pytest.mark.parametrize("mode", ["normal", "all"])
def test_enable_keeps_the_mode_python_lazy_imports_sets(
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


REPO_ROOT = Path(__file__).resolve().parents[3]
# marks laziness written by hand for startup that lazy imports make redundant (ADR 0021)
MARKER = "# pre-3.15-lazy"


def _python_floor() -> tuple[int, int]:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirement = SpecifierSet(pyproject["project"]["requires-python"])
    return next((3, minor) for minor in range(11, 100) if requirement.contains(f"3.{minor}.0"))


def _marked_places() -> list[str]:
    return [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
        for path in sorted((REPO_ROOT / "src").rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if line.strip() == MARKER
    ]


def test_hand_written_laziness_is_marked() -> None:
    assert len(_marked_places()) >= 3


def test_hand_written_laziness_goes_once_python_3_15_is_the_floor() -> None:
    if _python_floor() < (3, 15):
        return
    pytest.fail(
        "requires-python reaches 3.15, so lazy imports cover every target: move these imports "
        "back to the top of their modules and drop their marker\n" + "\n".join(_marked_places())
    )


def _base_dependencies() -> set[str]:
    found: set[str] = set()
    todo = [r for r in importlib.metadata.requires("bakefile") or [] if "extra" not in r]
    while todo:
        requirement = Requirement(todo.pop())
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        if requirement.name in found:
            continue
        found.add(requirement.name)
        try:
            todo += importlib.metadata.requires(requirement.name) or []
        except importlib.metadata.PackageNotFoundError:
            continue
    return found


def _canonical(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def test_allowlist_names_every_installed_base_dependency_of_bakefile() -> None:
    dependencies = {_canonical(name) for name in _base_dependencies()}
    import_names = {
        top
        for top, dists in importlib.metadata.packages_distributions().items()
        if not top.startswith("_") and any(_canonical(d) in dependencies for d in dists)
    }

    assert import_names
    assert sorted(import_names - lazy_imports.PACKAGES) == []
