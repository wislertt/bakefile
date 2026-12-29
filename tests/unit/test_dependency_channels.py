import ast
import importlib.metadata
import re
import tomllib
from pathlib import Path

import pytest

from tests.utils.names import canonical_name

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
BAKE_PACKAGES = ("bake", "_bake_launcher")
LIB_PACKAGES = ("bakelib",)
# base dependencies bake needs without importing them
NOT_IMPORTED = {"python-dotenv": "pydantic-settings reads bake's env_file through it"}


def _requirement_name(requirement: str) -> str:
    match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", requirement.strip())
    assert match, requirement
    return canonical_name(match.group(0))


def _imported_modules(packages: tuple[str, ...]) -> set[str]:
    modules: set[str] = set()
    for package in packages:
        for path in (SRC / package).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
                if isinstance(node, ast.Import):
                    modules.update(alias.name.partition(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    modules.add(node.module.partition(".")[0])
    return modules


def _imported_distributions(packages: tuple[str, ...]) -> set[str]:
    module_to_dists = importlib.metadata.packages_distributions()
    return {
        canonical_name(dist)
        for module in _imported_modules(packages)
        for dist in module_to_dists.get(module, [])
    }


@pytest.fixture(scope="module")
def project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_every_base_dependency_is_imported_by_bake_or_the_launcher(project: dict) -> None:
    base = {_requirement_name(item) for item in project["dependencies"]}

    unused = base - _imported_distributions(BAKE_PACKAGES) - NOT_IMPORTED.keys()

    assert sorted(unused) == [], "base dependencies only bakelib needs belong in [lib]"


def test_every_lib_dependency_is_imported_only_from_bakelib(project: dict) -> None:
    lib = {_requirement_name(item) for item in project["optional-dependencies"]["lib"]}

    assert sorted(lib & _imported_distributions(BAKE_PACKAGES)) == []
    assert sorted(lib - _imported_distributions(LIB_PACKAGES)) == []
