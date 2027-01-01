import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Annotated, Any, Unpack
from unittest.mock import MagicMock, patch

import pytest
import typer

from bake import Context, Step, SteppedOptions, Steps
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import PythonLibSpace, params
from bakelib.spaces.lib import Publisher, registry
from bakelib.spaces.lib.registry import RegistryRelease
from bakelib.spaces.python.pypi import PyPIPublisher
from tests.utils.misc import write_pyproject
from tests.utils.stepped import invoke

FLOW_VERSION = "1.3.0a2"
PYPI_PUBLISH = (
    "uv publish --publish-url https://upload.pypi.org/legacy/ --check-url https://pypi.org/simple/"
)
TEST_PYPI_PUBLISH = (
    "uv publish --publish-url https://test.pypi.org/legacy/ "
    "--check-url https://test.pypi.org/simple/"
)


class Uv:
    def __init__(self) -> None:
        self.ran: list[str] = []
        self.printed: list[str] = []
        self.printed_envs: list[dict[str, str]] = []
        self.publish_envs: list[dict[str, str]] = []
        self.publish_returncode = 0
        self.publish_stderr = ""
        self.publish_stdout = ""
        self.version = "0.1.0"
        self.looked_up: list[tuple[str, str, str]] = []

    def lookup(self, registry_name: str, package: str, version: str) -> RegistryRelease:
        self.looked_up.append((registry_name, package, version))
        return RegistryRelease(files=None)

    def run(self, ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
        if text == "uv version":
            return subprocess.CompletedProcess(cmd, 0, stdout="demo 0.1.0", stderr="")
        dry_run = kwargs.get("dry_run")
        if dry_run or (dry_run is None and ctx.obj.dry_run):
            self.printed.append(text.strip())
            self.printed_envs.append(dict(kwargs.get("env") or {}))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        self.ran.append(text.strip())
        if text.startswith("uv version "):
            self.version = text.removeprefix("uv version ")
        if text == "uv build":
            Path("dist").mkdir(exist_ok=True)
            Path(f"dist/demo-{self.version}-py3-none-any.whl").write_text("wheel")
        if text.startswith("uv publish"):
            self.publish_envs.append(dict(kwargs.get("env") or {}))
            return subprocess.CompletedProcess(
                cmd, self.publish_returncode, stdout=self.publish_stdout, stderr=self.publish_stderr
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


@pytest.fixture
def uv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Uv:
    fake = Uv()
    monkeypatch.setattr(Context, "run", lambda self, cmd, **kwargs: fake.run(self, cmd, **kwargs))
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)
    monkeypatch.chdir(tmp_path)
    write_pyproject(tmp_path)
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
    assert sorted(path.name for path in Path("dist").iterdir()) == ["demo-1.2.3-py3-none-any.whl"]
    assert uv.ran == ["uv version 1.2.3", "uv build", "uv version 0.1.0"]


@pytest.mark.parametrize(
    ("registry", "expected"),
    [("pypi", PYPI_PUBLISH), ("test-pypi", TEST_PYPI_PUBLISH)],
)
def test_deploy_uploads_dist_without_building(
    real_ctx: Context, uv: Uv, registry: str, expected: str
) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", registry, "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [expected]


class MirrorPublisher(PyPIPublisher):
    @property
    def publish_command(self) -> str:
        return "uv publish --publish-url https://pypi.example.com/legacy/"


class DeploysToMirror(PythonLibSpace):
    def get_publisher(self, registry: str) -> Publisher:
        return MirrorPublisher(registry)


@pytest.mark.parametrize(
    ("args", "option"), [(["--token", "t"], ""), (["--dry-run"], " --dry-run")]
)
def test_deploy_runs_the_publish_command_a_repo_overrides(
    real_ctx: Context, uv: Uv, args: list[str], option: str
) -> None:
    built()

    result = invoke(DeploysToMirror(), ["deploy", "--registry", "pypi", *args], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [f"uv publish --publish-url https://pypi.example.com/legacy/{option}"]


def test_deploy_with_a_version_uploads_a_dist_at_that_version(real_ctx: Context, uv: Uv) -> None:
    built()
    Path("dist/demo-1.2.3.tar.gz").write_text("sdist")

    result = invoke(
        PythonLibSpace(),
        ["deploy", "--version", "1.2.3", "--registry", "pypi", "--token", "t"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert uv.ran == [PYPI_PUBLISH]
    assert uv.looked_up == [("pypi", "demo", "1.2.3")]


@pytest.mark.parametrize("version", ["1.2.3b1", "1.2.3-beta.1", "v1.2.3-beta.1"])
def test_deploy_with_a_pre_release_version_matches_the_pep_440_dist(
    real_ctx: Context, uv: Uv, version: str
) -> None:
    Path("dist").mkdir()
    Path("dist/demo-1.2.3b1-py3-none-any.whl").write_text("wheel")
    Path("dist/demo-1.2.3b1.tar.gz").write_text("sdist")

    result = invoke(
        PythonLibSpace(),
        ["deploy", "--version", version, "--registry", "pypi", "--token", "t"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert uv.ran == [PYPI_PUBLISH]
    assert uv.looked_up == [("pypi", "demo", "1.2.3b1")]


@pytest.mark.parametrize("tier", [[], ["-f"], ["--tier", "pre-deploy"], ["--tier", "deploy"]])
def test_deploy_with_a_version_fails_on_a_dist_at_another_version(
    real_ctx: Context, uv: Uv, tier: list[str]
) -> None:
    built()
    Path("dist/demo-1.2.2.tar.gz").write_text("sdist")

    result = invoke(
        PythonLibSpace(),
        ["deploy", "--version", "1.2.3", "--registry", "pypi", "--token", "t", *tier],
        real_ctx,
    )

    assert result.exit_code == 1
    assert (
        "dist/ has files at another version than 1.2.3: demo-1.2.2.tar.gz. "
        "Run 'bake build --version 1.2.3' first."
    ) in " ".join(strip_ansi(result.output).split())
    assert uv.ran == []


@pytest.mark.parametrize("tier", ["pre-deploy", "deploy"])
def test_deploy_with_a_version_fails_on_a_dist_with_no_wheel(
    real_ctx: Context, uv: Uv, tier: str
) -> None:
    Path("dist").mkdir()
    Path("dist/demo-1.2.3.tar.gz").write_text("sdist")

    result = invoke(
        PythonLibSpace(),
        ["deploy", "--version", "1.2.3", "--registry", "pypi", "--token", "t", "--tier", tier],
        real_ctx,
    )

    assert result.exit_code == 1
    assert "dist/ has no wheel. Run 'bake build' first." in strip_ansi(result.output)
    assert uv.ran == []


def test_a_dry_run_deploy_with_a_version_checks_no_dist_since_its_build_only_printed(
    mock_ctx: Context, uv: Uv, log_console: None
) -> None:
    _ = log_console
    built()
    Path("dist/demo-1.2.2.tar.gz").write_text("sdist")

    result = invoke(
        PythonLibSpace(), ["deploy", "--version", "1.2.3", "--registry", "pypi"], mock_ctx
    )

    assert result.exit_code == 0, result.output
    assert "another version" not in strip_ansi(result.output)
    assert uv.ran == []


def test_deploy_with_a_version_and_no_dist_says_to_build_first(real_ctx: Context, uv: Uv) -> None:
    result = invoke(
        PythonLibSpace(),
        ["deploy", "--version", "1.2.3", "--registry", "pypi", "--token", "t"],
        real_ctx,
    )

    assert result.exit_code == 1
    assert "Run 'bake build' first." in strip_ansi(result.output)
    assert uv.ran == []


def test_a_dry_run_deploy_with_a_version_builds_at_that_version(real_ctx: Context, uv: Uv) -> None:
    result = invoke(
        PythonLibSpace(),
        ["deploy", "--version", "1.2.3", "--registry", "pypi", "--dry-run"],
        real_ctx,
    )

    assert result.exit_code == 0, result.output
    assert uv.ran == [
        "uv version 1.2.3",
        "uv build",
        "uv version 0.1.0",
        f"{PYPI_PUBLISH} --dry-run",
    ]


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


@pytest.fixture
def in_ci(monkeypatch: pytest.MonkeyPatch, log_console: None) -> None:
    _ = log_console
    monkeypatch.setattr(bake_settings, "github_actions", True)


@pytest.mark.usefixtures("in_ci")
@pytest.mark.parametrize(
    ("registry", "expected"),
    [
        ("pypi", PYPI_PUBLISH),
        ("test-pypi", TEST_PYPI_PUBLISH),
    ],
)
def test_deploy_without_a_token_in_ci_uploads_by_trusted_publishing(
    real_ctx: Context, uv: Uv, registry: str, expected: str
) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", registry], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [expected]
    assert uv.publish_envs == [{}]


def test_deploy_without_a_token_outside_ci_fails_before_the_upload(
    real_ctx: Context, uv: Uv
) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi"], real_ctx)

    assert result.exit_code == 1
    assert "No token: deploy runs from CI by trusted publishing, or pass --token." in " ".join(
        strip_ansi(result.output).split()
    )
    assert uv.ran == []


def test_deploy_uploads_with_the_token_option(real_ctx: Context, uv: Uv) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.publish_envs == [{"UV_PUBLISH_TOKEN": "t"}]


def test_deploy_uploads_with_bake_publish_token(
    real_ctx: Context, uv: Uv, monkeypatch: pytest.MonkeyPatch
) -> None:
    built()
    monkeypatch.setenv("BAKE_PUBLISH_TOKEN", "from-env")

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [PYPI_PUBLISH]
    assert uv.publish_envs == [{"UV_PUBLISH_TOKEN": "from-env"}]


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], PYPI_PUBLISH),
        (["--token", "t"], PYPI_PUBLISH),
        (["--dry-run"], f"{PYPI_PUBLISH} --dry-run"),
    ],
)
def test_a_dry_run_deploy_only_prints_with_or_without_a_token(
    mock_ctx: Context, uv: Uv, log_console: None, args: list[str], expected: str
) -> None:
    _ = log_console
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", *args], mock_ctx)

    assert result.exit_code == 0, result.output
    assert uv.printed == [expected]
    assert uv.ran == []


@pytest.mark.parametrize("use_env", [False, True])
def test_a_dry_run_deploy_reads_no_token(
    mock_ctx: Context, uv: Uv, log_console: None, monkeypatch: pytest.MonkeyPatch, use_env: bool
) -> None:
    _ = log_console
    built()
    monkeypatch.setenv("BAKE_PUBLISH_TOKEN", "from-env")
    args = [] if use_env else ["--token", "t"]

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", *args], mock_ctx)

    assert result.exit_code == 0, result.output
    assert uv.printed == [PYPI_PUBLISH]
    assert uv.printed_envs == [{}]


def test_a_library_keeps_no_publish_token_vault(real_ctx: Context, uv: Uv) -> None:
    _ = uv
    result = invoke(PythonLibSpace(), ["secret", "list"], real_ctx)

    assert result.exit_code == 2
    assert "No such command 'secret'" in strip_ansi(result.output)


def test_deploy_reports_an_auth_failure(real_ctx: Context, uv: Uv) -> None:
    built()
    uv.publish_returncode = 1
    uv.publish_stderr = "error: 403 Invalid or non-existent authentication information"

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 1
    assert "Authentication failed" in strip_ansi(result.output)
    assert "403 Invalid" in strip_ansi(result.output)


def test_an_auth_failure_also_prints_what_the_upload_wrote_to_stdout(
    real_ctx: Context, uv: Uv
) -> None:
    built()
    uv.publish_returncode = 1
    uv.publish_stdout = "Uploading demo-1.2.3-py3-none-any.whl"
    uv.publish_stderr = "error: 403 Invalid or non-existent authentication information"

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t"], real_ctx)

    assert result.exit_code == 1
    assert "│ Uploading demo-1.2.3-py3-none-any.whl" in strip_ansi(result.output)


@pytest.mark.parametrize(
    ("registry", "publish"), [("pypi", PYPI_PUBLISH), ("test-pypi", TEST_PYPI_PUBLISH)]
)
def test_deploy_dry_run_runs_the_registry_check_without_a_token(
    real_ctx: Context, uv: Uv, registry: str, publish: str
) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", registry, "--dry-run"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [f"{publish} --dry-run"]
    assert uv.publish_envs == [{}]


@pytest.mark.usefixtures("zerv_flow")
def test_deploy_dry_run_on_an_empty_dist_builds_first(real_ctx: Context, uv: Uv) -> None:
    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--dry-run"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [
        "uv version 1.3.0a2",
        "uv build",
        "uv version 0.1.0",
        f"{PYPI_PUBLISH} --dry-run",
    ]


def test_deploy_dry_run_with_a_wheel_in_dist_does_not_build(real_ctx: Context, uv: Uv) -> None:
    built()

    result = invoke(PythonLibSpace(), ["deploy", "--registry", "pypi", "--dry-run"], real_ctx)

    assert result.exit_code == 0, result.output
    assert uv.ran == [f"{PYPI_PUBLISH} --dry-run"]


def test_deploy_dry_run_has_no_short_form(real_ctx: Context, uv: Uv) -> None:
    built()

    result = invoke(
        PythonLibSpace(), ["deploy", "--registry", "pypi", "--token", "t", "-n"], real_ctx
    )

    assert result.exit_code == 2
    assert "for a dry run put -n before the command" in strip_ansi(result.output)
    assert uv.ran == []


def test_bd_dry_run_builds_then_runs_the_registry_check(real_ctx: Context, uv: Uv) -> None:
    result = invoke(
        PythonLibSpace(), ["bd", "--registry", "pypi", "--version", "1.2.3", "--dry-run"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert uv.ran == [
        "uv version 1.2.3",
        "uv build",
        "uv version 0.1.0",
        f"{PYPI_PUBLISH} --dry-run",
    ]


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
    assert uv.ran == ["uv version 1.3.0a2", "uv build", "uv version 0.1.0", PYPI_PUBLISH]


def test_bd_plan_shows_build_then_deploy(real_ctx: Context, uv: Uv) -> None:
    result = invoke(PythonLibSpace(), ["bd", "--version", "1.2.3", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert [line.split()[:2] for line in strip_ansi(result.output).splitlines()[3:]] == [
        ["build", "open"],
        ["clean-dist", "pre-deploy"],
        ["uv-build", "pre-deploy"],
        ["close", "build-version"],
        ["deploy:pre-deploy", "dist-has-version"],
        ["deploy:deploy", "uv-publish"],
        ["deploy:post-deploy", "registry-has-version"],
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
    assert uv.ran == ["uv version 1.2.3", "uv build", "uv version 0.1.0", PYPI_PUBLISH]


@pytest.mark.usefixtures("uv")
def test_publish_plan_prints_no_deprecation_warning(real_ctx: Context) -> None:
    result = invoke(PythonLibSpace(), ["publish", "--version", "1.2.3", "--plan"], real_ctx)

    assert result.exit_code == 0, result.output
    assert "'bake publish' is deprecated" not in strip_ansi(result.output)
    assert "publish-deprecated" in strip_ansi(result.output)


MUSL = "x86_64-unknown-linux-musl"
TargetOption = Annotated[str | None, typer.Option(help="Rust target to build for")]


class ZervShaped(PythonLibSpace):
    def build(
        self,
        version: params.BuildVersionOption = None,
        target: TargetOption = None,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        return self._get_build_steps(self._determine_new_version(version), target=target)

    def _get_build_steps(
        self, version: str, target: str | None = None, **options: object
    ) -> Steps[Step]:
        flag = f" --target {target}" if target else ""
        steps = super()._get_build_steps(version, target=target, **options).remove("uv-build")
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
