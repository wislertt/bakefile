from pathlib import Path
from typing import Any

import pytest
from pydantic import PrivateAttr

from bake import Context, Step, Steps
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


class Wheel(RustLibSpace, PythonLibSpace):
    _built: list[tuple[str, str | None]] = PrivateAttr(default_factory=list)
    _deployed: list[tuple[str | None, str | None]] = PrivateAttr(default_factory=list)

    def _default_registry(self) -> str:
        return "test-pypi"

    def _get_build_steps(
        self, version: str, *, target: str | None = None, **options: object
    ) -> Steps[Step]:
        self._built.append((version, target))
        steps = super()._get_build_steps(version, target=target, **options)
        return steps.add({"maturin-build": Step(lambda: None, help="Build the wheel")})

    def _get_deploy_steps(
        self,
        *,
        version: str | None = None,
        registry: str | None = None,
        token: str | None = None,
        dry_run: bool = False,
        **options: object,
    ) -> Steps[Step]:
        self._deployed.append((version, registry))
        return super()._get_deploy_steps(
            version=version, registry=registry, token=token, dry_run=dry_run, **options
        )


BOTH_ORDERS = pytest.mark.parametrize("space_class", [RustFirst, PythonFirst])


def output(result: Any) -> str:
    return " ".join(strip_ansi(result.output).split())


@pytest.fixture
def cargo_toml(fake_registry: FakeRegistry) -> FakeRegistry:
    Path("Cargo.toml").write_text('[package]\nname = "demo-crate"\nversion = "0.1.0"\n')
    return fake_registry


@BOTH_ORDERS
def test_check_deploy_on_pypi_asks_for_the_pyproject_name_in_pep440(
    space_class: type[BaseLibSpace], real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    cargo_toml.releases[("pypi", "demo", PEP440)] = RegistryRelease(files=None)

    result = invoke(
        space_class(), ["check-deploy", "--registry", "pypi", "--version", PRE_RELEASE], real_ctx
    )

    assert result.exit_code == 0, result.output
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
    cargo_toml.releases[("pypi", "demo", PEP440)] = RegistryRelease(files=None)
    Path("dist").mkdir()
    Path("dist", f"demo-{PEP440}-py3-none-any.whl").write_text("wheel")

    result = invoke(
        space_class(),
        ["deploy", "--registry", "pypi", "--version", PRE_RELEASE, "--token", "t"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert cargo_toml.asked == [("pypi", "demo", PEP440)]


def test_a_wheel_space_overriding_only_the_default_and_build_steps_deploys_to_its_default(
    real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    space = Wheel()

    result = invoke(space, ["deploy", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert space._deployed == [(None, "test-pypi")]


def test_a_wheel_space_builds_with_its_own_steps_for_a_target(
    real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    space = Wheel()

    result = invoke(
        space,
        ["build", "--version", PRE_RELEASE, "--target", "x86_64-apple-darwin", "--plan"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert "maturin-build" in output(result)
    assert space._built == [(PEP440, "x86_64-apple-darwin")]


@pytest.mark.parametrize(("registry", "deployed"), [("pypi", PEP440), ("crates", PRE_RELEASE)])
def test_bd_builds_in_pep440_and_deploys_in_the_registrys_format(
    registry: str, deployed: str, real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    space = Wheel()

    result = invoke(
        space, ["bd", "--registry", registry, "--version", PRE_RELEASE, "--plan"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert space._built == [(PEP440, None)]
    assert space._deployed == [(deployed, registry)]


def test_publish_resolves_the_version_as_bd_does(
    real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    _ = cargo_toml
    space = Wheel()

    result = invoke(
        space, ["publish", "--registry", "crates", "--version", PEP440, "--plan"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert space._deployed == [(PRE_RELEASE, "crates")]


def test_a_python_library_deploys_a_version_given_as_build_was_given_it(
    real_ctx: Context, cargo_toml: FakeRegistry
) -> None:
    cargo_toml.releases[("pypi", "demo", "1.0.0")] = RegistryRelease(files=None)
    Path("dist").mkdir()
    Path("dist", "demo-1.0.0-py3-none-any.whl").write_text("wheel")

    result = invoke(
        PythonLibSpace(),
        ["deploy", "--registry", "pypi", "--version", "v1.0.0", "--token", "t"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
