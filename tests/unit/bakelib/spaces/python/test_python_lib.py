import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Annotated, Any, Unpack
from unittest.mock import MagicMock, patch

import pytest
import typer

from bake import Context, Step, SteppedOptions, Steps
from bake.ui.logger import strip_ansi
from bakelib import PythonLibSpace, params
from tests.utils.stepped import invoke

FLOW_VERSION = "1.3.0a2"


class Uv:
    def __init__(self) -> None:
        self.ran: list[str] = []
        self.publish_returncode = 0
        self.publish_stderr = ""

    def run(self, ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        _ = ctx, kwargs
        text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
        if text == "uv version":
            return subprocess.CompletedProcess(cmd, 0, stdout="demo 0.1.0", stderr="")
        self.ran.append(text.strip())
        if text == "uv build":
            Path("dist").mkdir(exist_ok=True)
            Path("dist/demo-0.1.0-py3-none-any.whl").write_text("wheel")
        if text.startswith("uv publish"):
            return subprocess.CompletedProcess(
                cmd, self.publish_returncode, stdout="", stderr=self.publish_stderr
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


@pytest.fixture
def uv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Uv:
    fake = Uv()
    monkeypatch.setattr(Context, "run", lambda self, cmd, **kwargs: fake.run(self, cmd, **kwargs))
    monkeypatch.chdir(tmp_path)
    return fake


@pytest.fixture
def zerv_flow() -> Generator[MagicMock]:
    with patch("zerv.flow", return_value=FLOW_VERSION) as flow:
        yield flow


def built() -> None:
    Path("dist").mkdir()
    Path("dist/demo-1.2.3-py3-none-any.whl").write_text("wheel")


def test_build_cleans_dist_and_builds_at_the_version(real_ctx: Context, uv: Uv) -> None:
    Path("dist").mkdir()
    (Path("dist") / "old-0.0.1-py3-none-any.whl").write_text("stale")

    result = invoke(PythonLibSpace(), ["build", "--version", "1.2.3"], real_ctx)

    assert result.exit_code == 0, result.output
    assert sorted(path.name for path in Path("dist").iterdir()) == ["demo-0.1.0-py3-none-any.whl"]
    assert uv.ran == ["uv version 1.2.3", "uv build", "uv version 0.1.0"]


@pytest.mark.parametrize(
    ("registry", "expected"),
    [("pypi", "uv publish"), ("test-pypi", "uv publish --index test-pypi")],
)
def test_deploy_uploads_dist_without_building(
    real_ctx: Context, uv: Uv, registry: str, expected: str
) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", registry, "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [expected]


def test_deploy_takes_no_version(real_ctx: Context, uv: Uv) -> None:
    result = invoke(PythonLibSpace(), ["deploy", "--version", "1.2.3"], real_ctx)

    assert result.exit_code == 2
    assert uv.ran == []


def test_deploy_on_an_empty_dist_says_to_build_first(real_ctx: Context, uv: Uv) -> None:
    Path("dist").mkdir()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 1
    assert "dist/ has no wheel. Run 'bake build' first." in strip_ansi(result.output)
    assert uv.ran == []


def test_a_dry_run_deploy_needs_no_wheel_since_its_build_only_printed(
    mock_ctx: Context, uv: Uv, log_console: None
) -> None:
    _ = uv, log_console
    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi"], mock_ctx)

    assert result.exit_code == 0, result.output
    assert "Run 'bake build' first" not in strip_ansi(result.output)


def test_deploy_counts_a_file_that_already_exists_as_success(real_ctx: Context, uv: Uv) -> None:
    built()
    uv.publish_returncode = 2
    uv.publish_stderr = "error: Failed to publish\n  Server says: 400 File already exists\n"

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "Version already exists" in strip_ansi(result.output)


def test_deploy_fails_on_another_upload_error(real_ctx: Context, uv: Uv) -> None:
    built()
    uv.publish_returncode = 2
    uv.publish_stderr = "error: Failed to publish\n  Server says: 500\n"

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 1


def test_deploy_rejects_a_registry_no_space_owns(real_ctx: Context, uv: Uv) -> None:
    result = invoke(PythonLibSpace(), ["deploy", "--registry", "crates"], real_ctx)

    assert result.exit_code == 1
    assert "Invalid registry: 'crates'. Expected one of ('pypi', 'test-pypi')." in " ".join(
        strip_ansi(result.output).split()
    )
    assert uv.ran == []


@pytest.mark.usefixtures("zerv_flow")
def test_bd_builds_then_uploads_at_the_version_it_resolves_once(real_ctx: Context, uv: Uv) -> None:
    result = invoke(PythonLibSpace(), ["bd", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == ["uv version 1.3.0a2", "uv build", "uv version 0.1.0", "uv publish"]


def test_bd_plan_shows_build_then_deploy(real_ctx: Context, uv: Uv) -> None:
    result = invoke(PythonLibSpace(), ["bd", "--version", "1.2.3", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert [line.split()[:2] for line in strip_ansi(result.output).splitlines()[1:]] == [
        ["build", "open"],
        ["clean-dist", "-"],
        ["uv-build", "-"],
        ["close", "build-version"],
        ["deploy", "uv-publish"],
    ]
    assert uv.ran == []


def test_publish_is_a_deprecated_alias_of_bd(real_ctx: Context, uv: Uv) -> None:
    result = invoke(
        PythonLibSpace(),
        ["publish", "--registry", "pypi", "--token", "t", "--version", "1.2.3"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert "'bake publish' is deprecated: run 'bake bd', which takes the same options." in (
        " ".join(strip_ansi(result.output).split())
    )
    assert uv.ran == ["uv version 1.2.3", "uv build", "uv version 0.1.0", "uv publish"]


MUSL = "x86_64-unknown-linux-musl"
TargetOption = Annotated[str | None, typer.Option(help="Rust target to build for")]


class ZervShaped(PythonLibSpace):
    def build(  # ty: ignore[incompatible-method-override]
        self,
        version: params.BuildVersionOption = None,
        target: TargetOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version), target=target)

    def _get_build_steps(  # ty: ignore[incompatible-method-override]
        self, version: str, target: str | None = None, **options: object
    ) -> Steps[Step]:
        flag = f" --target {target}" if target else ""
        steps = super()._get_build_steps(version, **options).remove("uv-build")
        steps.add({"maturin-build": Step(lambda: self.ctx.run(f"maturin build{flag}"))})
        if target == MUSL:
            steps.add({"libc-check": Step(lambda: self.ctx.run("auditwheel show"))})
        return steps


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (MUSL, [f"maturin build --target {MUSL}", "auditwheel show"]),
        ("aarch64-apple-darwin", ["maturin build --target aarch64-apple-darwin"]),
    ],
)
def test_a_zerv_shaped_child_swaps_the_build_step_and_adds_one_for_its_target(
    real_ctx: Context, uv: Uv, target: str, expected: list[str]
) -> None:
    result = invoke(ZervShaped(), ["build", "--version", "1.2.3", "--target", target], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == ["uv version 1.2.3", *expected, "uv version 0.1.0"]


WORKFLOW = """\
jobs:
    publish:
        steps:
            - run: bake publish --registry "$REGISTRY" --version "$VERSION"
"""


@pytest.fixture
def publish_workflow(uv: Uv) -> Path:
    _ = uv
    path = Path(".github/workflows/publish.yml")
    path.parent.mkdir(parents=True)
    path.write_text(WORKFLOW)
    return path


@pytest.mark.usefixtures("publish_workflow")
def test_lint_fails_while_a_workflow_runs_bake_publish(real_ctx: Context) -> None:
    result = invoke(
        PythonLibSpace(), ["lint", "--no-tiers", "--include", "pending-migrations"], real_ctx
    )

    assert result.exit_code != 0
    assert "Migration replace-bake-publish applies" in strip_ansi(result.output)


def test_setup_dev_replaces_bake_publish_with_bake_bd(
    real_ctx: Context, publish_workflow: Path
) -> None:
    result = invoke(
        PythonLibSpace(), ["setup-dev", "--no-tiers", "--include", "apply-migrations"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert publish_workflow.read_text() == WORKFLOW.replace("bake publish", "bake bd")
