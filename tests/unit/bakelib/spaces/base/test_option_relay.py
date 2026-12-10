from pathlib import Path
from typing import Annotated, Literal

import pytest
import typer

from bake import Bakebook, Context
from bake.cli.common.context import context
from bakelib import (
    BaseFactory,
    BaseSpace,
    BunSpace,
    GitHubActionsSpace,
    LintStep,
    LintSteps,
    LocalMarkdownTrackerFactory,
    MintlifySpace,
    PythonSpace,
    RustSpace,
    Step,
    Steps,
    stepped_command,
)
from bakelib.spaces.base._lint import _LintSpace
from tests.utils.stepped import ConfiguredDvcSpace, commands_ran, invoke, plan_rows

VersionOption = Annotated[str, typer.Option(help="Version to release")]
PyRegistry = Annotated[Literal["test-pypi", "pypi"], typer.Option(help="Upload registry")]
CrateRegistry = Annotated[Literal["crates"], typer.Option(help="Upload registry")]
AnyRegistry = Annotated[
    Literal["test-pypi", "pypi", "crates"], typer.Option(help="Upload registry")
]


class Deploy(Bakebook):
    def _echo(self, name: str) -> Step:
        return Step(lambda: self.ctx.run(f"echo {name}", dry_run=True))

    @stepped_command(help="Release what build made", fail_fast=True)
    def deploy(self, version: VersionOption = "1.0") -> Steps[Step]:
        return self._get_deploy_steps(version)

    def _get_deploy_steps(self, version: str) -> Steps[Step]:
        return Steps({"tag": self._echo(f"tag-{version}")})


class Python(Deploy):
    def deploy(
        self, version: VersionOption = "1.0", registry: PyRegistry = "test-pypi"
    ) -> Steps[Step]:
        return self._get_deploy_steps(version, registry=registry)

    def _get_deploy_steps(
        self, version: str, *, registry: str = "test-pypi", **options: object
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(version, **options)
        if registry not in ("test-pypi", "pypi"):
            return steps
        return steps.add({"wheel-upload": self._echo(f"uv-publish-{registry}")})


class Service(Deploy):
    def _get_deploy_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = super()._get_deploy_steps(version, **options)
        return steps.add({"image-release": self._echo(f"image-{version}")})


class Platform(Service, Python):
    pass


class Typo(Service):
    def _get_deploy_steps(  # ty: ignore[incompatible-method-override]
        self, version: str, *, registry: str = "test-pypi", **options: object
    ) -> Steps[Step]:
        return super()._get_deploy_steps(version, registy=registry, **options)


class TypoPlatform(Typo, Python):
    pass


class NoRelay(Service):
    def _get_deploy_steps(self, version: str) -> Steps[Step]:  # ty: ignore[incompatible-method-override]
        return super()._get_deploy_steps(version)


class NoRelayPlatform(NoRelay, Python):  # ty: ignore[incompatible-method-override]
    pass


class Rust(Deploy):
    def deploy(
        self, version: VersionOption = "1.0", registry: CrateRegistry = "crates"
    ) -> Steps[Step]:
        return self._get_deploy_steps(version, registry=registry)

    def _get_deploy_steps(
        self, version: str, *, registry: str = "crates", **options: object
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(version, **options)
        if registry != "crates":
            return steps
        return steps.add({"cargo-publish": self._echo("cargo-publish")})


class Wheel(Rust):
    # zerv's shape: both Spaces declare registry by name, and the Space on top writes deploy
    def deploy(
        self, version: VersionOption = "1.0", registry: AnyRegistry = "test-pypi"
    ) -> Steps[Step]:
        return self._get_deploy_steps(version, registry=registry)

    def _get_deploy_steps(
        self, version: str, *, registry: str = "test-pypi", **options: object
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(version, registry=registry, **options)
        if registry not in ("test-pypi", "pypi"):
            return steps
        return steps.add({"wheel-upload": self._echo(f"uv-publish-{registry}")})


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], ["tag-1.0", "uv-publish-test-pypi", "image-1.0"]),
        (["--registry", "pypi", "--version", "2.0"], ["tag-2.0", "uv-publish-pypi", "image-2.0"]),
    ],
    ids=["default", "pypi"],
)
def test_an_option_one_space_owns_reaches_it_through_a_space_that_only_relays(
    real_ctx: Context, args: list[str], expected: list[str]
) -> None:
    result = invoke(Platform(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


@pytest.mark.parametrize(
    ("registry", "expected"),
    [("crates", ["tag-1.0", "cargo-publish"]), ("pypi", ["tag-1.0", "uv-publish-pypi"])],
    ids=str,
)
def test_two_spaces_declaring_one_option_each_keep_only_the_steps_for_their_values(
    real_ctx: Context, registry: str, expected: list[str]
) -> None:
    result = invoke(Wheel(), ["--registry", registry], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


@pytest.mark.parametrize(
    ("book", "message"),
    [
        (TypoPlatform, "Deploy._get_deploy_steps() got an unexpected keyword argument 'registy'"),
        (
            NoRelayPlatform,
            "NoRelay._get_deploy_steps() got an unexpected keyword argument 'registry'",
        ),
    ],
    ids=["typo", "norelay"],
)
def test_an_option_no_builder_consumes_fails_with_python_error_naming_the_builder(
    real_ctx: Context, book: type[Bakebook], message: str
) -> None:
    result = invoke(book(), ["--plan"], real_ctx)

    assert isinstance(result.exception, TypeError)
    assert str(result.exception) == message
    assert commands_ran(result.output) == []


class Probe(_LintSpace):
    # sits under every shipped lint builder, so an option it takes must cross all of them
    def _get_lint_steps(self, *, probe: str = "none", **options: object) -> LintSteps:
        step = LintStep(lambda: None, tier="fast", at="check")
        return super()._get_lint_steps(**options).add({f"probe-{probe}": step})


class OverFactories(LocalMarkdownTrackerFactory, BaseFactory, Probe):
    bake_manage_content = True


@pytest.mark.parametrize(
    "shipped",
    [
        BaseSpace,
        PythonSpace,
        RustSpace,
        BunSpace,
        ConfiguredDvcSpace,
        GitHubActionsSpace,
        MintlifySpace,
        OverFactories,
    ],
    ids=lambda shipped: shipped.__name__,
)
def test_every_shipped_lint_builder_relays_an_option_it_does_not_know(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, shipped: type
) -> None:
    class Book(shipped, Probe):  # ty: ignore[unsupported-base]
        def _get_lint_steps(self, **options: object) -> LintSteps:
            return super()._get_lint_steps(probe="relayed", **options)

    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    with context(chdir=tmp_path):
        Book().lint(plan=True)

    assert "probe-relayed" in plan_rows(capsys.readouterr().out)
