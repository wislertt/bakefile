from pathlib import Path
from typing import Annotated, Literal

import pytest
import typer

from bake import Bakebook, Context, Step, Steps, stepped_command
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseFactory,
    BaseSpace,
    BunSpace,
    FnoxSpace,
    GitHubActionsSpace,
    LintStep,
    LintSteps,
    LocalMarkdownTrackerFactory,
    MintlifySpace,
    NpmSpace,
    PreCommitSpace,
    PythonSpace,
    RustSpace,
    SetupDevStep,
    SetupDevSteps,
    SubmodulesSpace,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base._lint import _LintSpace
from bakelib.spaces.base._tools import _ToolsSpace
from tests.utils.misc import write_pyproject
from tests.utils.stepped import ConfiguredDvcSpace, commands_ran, echo, invoke, plan_rows

VersionOption = Annotated[str, typer.Option(help="Version to release")]
PyRegistry = Annotated[Literal["test-pypi", "pypi"], typer.Option(help="Upload registry")]
CrateRegistry = Annotated[Literal["crates"], typer.Option(help="Upload registry")]
AnyRegistry = Annotated[
    Literal["test-pypi", "pypi", "crates"], typer.Option(help="Upload registry")
]


class Deploy(Bakebook):
    @stepped_command(help="Release what build made", fail_fast=True)
    def deploy(self, version: VersionOption = "1.0") -> Steps[Step]:
        return self._get_deploy_steps(version)

    def _get_deploy_steps(self, version: str) -> Steps[Step]:
        return Steps({"tag": Step(echo(self, f"tag-{version}"))})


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
        return steps.add({"wheel-upload": Step(echo(self, f"uv-publish-{registry}"))})


class Service(Deploy):
    def _get_deploy_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = super()._get_deploy_steps(version, **options)
        return steps.add({"image-release": Step(echo(self, f"image-{version}"))})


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
        return steps.add({"cargo-publish": Step(echo(self, "cargo-publish"))})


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
        return steps.add({"wheel-upload": Step(echo(self, f"uv-publish-{registry}"))})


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
    write_pyproject(tmp_path)
    capsys.readouterr()
    with context(chdir=tmp_path):
        Book().lint(plan=True)

    assert "probe-relayed" in plan_rows(capsys.readouterr().out)


class ToolsProbe(_ToolsSpace):
    # sits under every shipped setup-dev and update builder, as Probe does for lint
    def _get_setup_dev_steps(self, *, probe: str = "none", **options: object) -> SetupDevSteps:
        step = SetupDevStep(lambda: None, at="pre")
        return super()._get_setup_dev_steps(**options).add({f"probe-{probe}": step})

    def _get_update_steps(self, *, probe: str = "none", **options: object) -> UpdateSteps:
        step = UpdateStep(lambda: None, at="pre")
        return super()._get_update_steps(**options).add({f"probe-{probe}": step})


@pytest.mark.parametrize("command", ["setup_dev", "update"])
@pytest.mark.parametrize(
    "shipped",
    [
        BaseSpace,
        PythonSpace,
        RustSpace,
        BunSpace,
        NpmSpace,
        ConfiguredDvcSpace,
        GitHubActionsSpace,
        FnoxSpace,
        SubmodulesSpace,
        PreCommitSpace,
    ],
    ids=lambda shipped: shipped.__name__,
)
def test_every_shipped_setup_dev_and_update_builder_relays_an_option_it_does_not_know(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    shipped: type,
    command: str,
) -> None:
    class Book(shipped, ToolsProbe):  # ty: ignore[unsupported-base]
        bake_manage_content = True

        def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
            return super()._get_setup_dev_steps(probe="relayed", **options)

        def _get_update_steps(self, **options: object) -> UpdateSteps:
            return super()._get_update_steps(probe="relayed", **options)

    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
    capsys.readouterr()
    with context(chdir=tmp_path):
        getattr(Book(), command)(plan=True)

    assert " probe-relayed " in strip_ansi(capsys.readouterr().out)
