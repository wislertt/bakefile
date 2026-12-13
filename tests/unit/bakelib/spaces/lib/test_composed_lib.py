from pathlib import Path
from typing import Any

import pytest
import typer.main

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import PythonLibSpace
from bakelib.spaces.lib.registry import RegistryRelease
from bakelib.spaces.lib.space import BaseLibSpace
from bakelib.spaces.rust.lib import RustLibSpace
from tests.unit.bakelib.spaces.lib.conftest import FakeRegistry
from tests.utils.stepped import invoke

PRE_RELEASE = "0.0.111-beta.1.post.2"
PEP440 = "0.0.111b1.post2"


class RustFirst(RustLibSpace, PythonLibSpace): ...


class PythonFirst(PythonLibSpace, RustLibSpace): ...


BOTH_ORDERS = pytest.mark.parametrize("space_class", [RustFirst, PythonFirst])


def output(result: Any) -> str:
    return " ".join(strip_ansi(result.output).split())


@pytest.fixture
def cargo_toml(fake_registry: FakeRegistry) -> FakeRegistry:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "0.1.0"\n')
    return fake_registry


def option_help(space: BaseLibSpace, command: str, option: str) -> str:
    group = typer.main.get_command(space._app)
    assert isinstance(group, typer.main.TyperGroup)
    params = {param.name: param for param in group.commands[command].params}
    return getattr(params[option], "help", "")


@BOTH_ORDERS
def test_check_deploy_on_pypi_asks_for_the_pyproject_name_in_pep440(
    space_class: type[BaseLibSpace], real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    result = invoke(
        space_class(), ["check-deploy", "--registry", "pypi", "--version", PRE_RELEASE], real_ctx
    )

    assert result.exit_code == 1
    assert cargo_toml.asked == [("pypi", "demo", PEP440)]


@BOTH_ORDERS
def test_check_deploy_on_crates_asks_for_the_crate_name_in_semver(
    space_class: type[BaseLibSpace], real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    cargo_toml.releases[("crates", "demo-crate", PRE_RELEASE)] = RegistryRelease(files=None)

    result = invoke(
        space_class(), ["check-deploy", "--registry", "crates", "--version", PEP440], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert cargo_toml.asked == [("crates", "demo-crate", PRE_RELEASE)]


@BOTH_ORDERS
def test_deploy_to_pypi_without_a_version_resolves_none_and_skips_the_dist_check(
    space_class: type[BaseLibSpace], real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    result = invoke(space_class(), ["deploy", "--registry", "pypi", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "uv-publish" in output(result)
    assert "dist-has-version" not in output(result)


@BOTH_ORDERS
def test_deploy_to_crates_without_a_version_resolves_one(
    space_class: type[BaseLibSpace], real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    result = invoke(space_class(), ["deploy", "--registry", "crates", "--plan"], real_ctx)

    assert result.exit_code == 1
    assert "has no version: not in a git repository" in str(result.exception)


@BOTH_ORDERS
def test_deploy_to_pypi_checks_dist_against_the_version_in_pep440(
    space_class: type[BaseLibSpace], real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    Path("dist").mkdir()
    Path("dist", f"demo-{PEP440}-py3-none-any.whl").write_text("wheel")

    result = invoke(
        space_class(),
        ["deploy", "--registry", "pypi", "--version", PRE_RELEASE, "--token", "t"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    ("space_class", "registries"),
    [
        (RustFirst, "crates (default), pypi or test-pypi"),
        (PythonFirst, "test-pypi (default), crates or pypi"),
    ],
)
@pytest.mark.parametrize("command", ["deploy", "bd", "publish", "check-deploy"])
def test_the_registry_help_lists_every_registry_default_first(
    space_class: type[BaseLibSpace], registries: str, command: str
) -> None:
    help_text = option_help(space_class(), command, "registry")

    assert help_text == f"Registry to upload to: {registries}"


def test_the_deploy_version_help_names_each_registrys_meaning() -> None:
    help_text = option_help(PythonFirst(), "deploy", "version")

    assert help_text == (
        "test-pypi or pypi: Version every file in dist/ must have (not checked when not given); "
        "crates: Version to upload the crate at (zerv flow when not given)"
    )


@pytest.mark.parametrize(
    ("space_class", "registry", "version"),
    [
        (PythonLibSpace, "Registry to upload to: test-pypi (default) or pypi", "dist/"),
        (RustLibSpace, "Registry to upload to: crates (default)", "the crate"),
    ],
)
def test_a_single_library_space_keeps_its_own_help(
    space_class: type[BaseLibSpace], registry: str, version: str
) -> None:
    space = space_class()

    assert option_help(space, "deploy", "registry") == registry
    assert version in option_help(space, "deploy", "version")
