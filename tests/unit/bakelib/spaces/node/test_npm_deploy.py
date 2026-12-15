import io
import json
import subprocess
import tarfile
from pathlib import Path
from typing import Any

import pytest

from bake import Context, context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import NodeLibSpace
from bakelib.spaces.node import NpmPublisher
from tests.utils.stepped import invoke

PLATFORMS = ["@demo/cli-linux-x64", "@demo/cli-darwin-arm64"]
MAIN = "demo-cli"
PHASES = [PLATFORMS, [MAIN]]


def _tarball(out: Path, name: str, version: str) -> Path:
    data = json.dumps({"name": name, "version": version}).encode()
    info = tarfile.TarInfo("package/package.json")
    info.size = len(data)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name.lstrip('@').replace('/', '-')}-{version}.tgz"
    with tarfile.open(path, "w:gz") as tar:
        tar.addfile(info, io.BytesIO(data))
    return path


@pytest.fixture(autouse=True)
def _in_tmp_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)


class DemoNodeLibSpace(NodeLibSpace):
    def _npm_packages(self) -> list[list[str]]:
        return PHASES

    def _npm_publish_phases(self, version: str) -> list[list[Path]]:
        return [[_tarball(Path("packed"), name, version) for name in phase] for phase in PHASES]

    def _npm_rehearse(self, registry_url: str, version: str) -> None:
        _ = registry_url, version


class FakeNpm:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.cli_version = "11.21.3"

    def run(self, ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        args = cmd.split() if isinstance(cmd, str) else [str(part) for part in cmd]
        # dry_run=False runs a read-only command even under bake -n
        if ctx.obj.dry_run and kwargs.get("dry_run") is not False:
            return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")
        self.commands.append(args)
        stdout = f"{self.cli_version}\n" if args == ["npm", "--version"] else ""
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=stdout, stderr="")

    def ran(self, *prefix: str) -> list[list[str]]:
        return [cmd for cmd in self.commands if cmd[: len(prefix)] == list(prefix)]


@pytest.fixture
def npm(monkeypatch: pytest.MonkeyPatch) -> FakeNpm:
    fake = FakeNpm()
    monkeypatch.setattr(Context, "run", lambda ctx, cmd, **kwargs: fake.run(ctx, cmd, **kwargs))
    return fake


def _deploy(ctx: Context, version: str, registry: str = "npm", *extra: str) -> tuple[int, str]:
    args = ["deploy", "--registry", registry, "--version", version, *extra]
    result = invoke(DemoNodeLibSpace(), args, ctx)
    return result.exit_code, strip_ansi(result.output)


def _publishes(output: str) -> list[str]:
    return [
        line.strip() for line in output.splitlines() if line.strip().startswith("Would publish")
    ]


@pytest.mark.parametrize("registry", ["npm", "local-npm"])
def test_a_dry_run_prints_every_publish_in_phase_order_and_uploads_nothing(
    npm: FakeNpm, real_ctx: Context, registry: str
) -> None:
    code, output = _deploy(real_ctx, "1.2.3-rc.1", registry, "--dry-run")

    assert code == 0, output
    assert _publishes(output) == [
        f"Would publish {name}@1.2.3-rc.1 under pre-release" for name in [*PLATFORMS, MAIN]
    ]
    assert npm.ran("npm", "publish") == []


def test_a_release_dry_run_publishes_under_latest(npm: FakeNpm, real_ctx: Context) -> None:
    _ = npm
    code, output = _deploy(real_ctx, "1.2.3", "npm", "--dry-run")

    assert code == 0, output
    assert all(line.endswith(" under latest") for line in _publishes(output))
    assert len(_publishes(output)) == 3


def test_refuses_build_metadata_before_packing(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    code, output = _deploy(real_ctx, "1.2.3+build.5", "npm", "--dry-run")

    assert code == 1
    assert "+ build metadata" in output
    assert npm.ran("npm", "--version") == []
    assert not (tmp_path / "packed").exists()


@pytest.mark.parametrize("cli_version", ["11.5.0", "10.9.2", "9.99.99", ""])
def test_a_dry_run_refuses_an_npm_older_than_11_5_1_before_packing(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path, cli_version: str
) -> None:
    npm.cli_version = cli_version

    code, output = _deploy(real_ctx, "1.2.3", "npm", "--dry-run")

    assert code == 1
    assert "older than 11.5.1" in " ".join(output.split())
    assert not (tmp_path / "packed").exists()


@pytest.mark.parametrize("cli_version", ["11.5.1", "11.21.3", "12.0.0"])
def test_accepts_npm_from_11_5_1(npm: FakeNpm, real_ctx: Context, cli_version: str) -> None:
    npm.cli_version = cli_version

    code, output = _deploy(real_ctx, "1.2.3", "npm", "--dry-run")

    assert code == 0, output
    assert f"npm {cli_version} (>= 11.5.1)" in output


@pytest.mark.parametrize("registry", ["npm", "local-npm"])
def test_bake_n_reads_the_npm_cli_version_and_uploads_nothing(
    npm: FakeNpm, tmp_path: Path, log_console: None, registry: str
) -> None:
    _ = log_console
    code, output = _deploy(context(chdir=tmp_path, dry_run=True), "1.2.3", registry)

    assert code == 0, output
    assert "npm 11.21.3 (>= 11.5.1)" in output
    assert "Uploaded" not in output
    assert npm.commands == [["npm", "--version"]]


@pytest.fixture
def on_a_pull_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_event_name", "pull_request")


@pytest.mark.usefixtures("on_a_pull_request")
def test_refuses_a_latest_publish_to_npm_on_a_pull_request_before_packing(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "npm", "--dry-run")

    assert code == 1
    assert "latest from a pull_request run" in " ".join(output.split())
    assert npm.ran("npm", "--version") == []
    assert not (tmp_path / "packed").exists()


@pytest.mark.usefixtures("on_a_pull_request")
@pytest.mark.parametrize(("version", "registry"), [("1.2.3-rc.1", "npm"), ("1.2.3", "local-npm")])
def test_a_pull_request_may_publish_a_prerelease_or_rehearse_latest(
    npm: FakeNpm, real_ctx: Context, version: str, registry: str
) -> None:
    _ = npm
    code, output = _deploy(real_ctx, version, registry, "--dry-run")

    assert code == 0, output
    assert len(_publishes(output)) == 3


class NoHooksNodeLibSpace(NodeLibSpace): ...


@pytest.mark.parametrize(
    ("hook", "args"),
    [("_npm_packages", ()), ("_npm_publish_phases", ("1.2.3",)), ("_npm_rehearse", ("u", "1"))],
)
def test_each_hook_fails_when_a_subclass_does_not_implement_it(
    hook: str, args: tuple[str, ...]
) -> None:
    with pytest.raises(NotImplementedError, match=f"NoHooksNodeLibSpace must implement {hook}"):
        getattr(NoHooksNodeLibSpace(), hook)(*args)


def test_npm_and_local_npm_are_publish_registries() -> None:
    space = DemoNodeLibSpace()

    assert {"npm", "local-npm"} <= space.get_publish_registries()
    assert isinstance(space.get_publisher("npm"), NpmPublisher)
    assert space.get_publisher("local-npm").needs_version is True
    assert space.get_publisher("npm").version_format == "semver"


def test_npm_uploads_by_trusted_publishing_in_a_reusable_job() -> None:
    jobs = DemoNodeLibSpace()._get_registry_jobs()

    assert jobs["npm"].permissions["id-token"].access == "write"
    assert jobs["npm"].reusable is True
    assert jobs["npm"].dist == "by-target"
    assert jobs["local-npm"].permissions == {}
    assert jobs["local-npm"].reusable is False
    assert jobs["local-npm"].dist == "by-target"


def test_a_real_upload_publishes_each_tarball_in_phase_order_under_its_dist_tag(
    npm: FakeNpm, real_ctx: Context
) -> None:
    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 0, output
    publishes = npm.ran("npm", "publish")
    assert [Path(cmd[2]).name for cmd in publishes] == [
        "demo-cli-linux-x64-1.2.3-rc.1.tgz",
        "demo-cli-darwin-arm64-1.2.3-rc.1.tgz",
        "demo-cli-1.2.3-rc.1.tgz",
    ]
    assert all(cmd[3:5] == ["--tag", "pre-release"] for cmd in publishes)
