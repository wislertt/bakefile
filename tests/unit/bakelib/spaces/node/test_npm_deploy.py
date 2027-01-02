import io
import json
import re
import shlex
import string
import subprocess
import tarfile
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context, Step, Steps, context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import NodeLibSpace
from bakelib.spaces.lib import Publisher, registry
from bakelib.spaces.lib.registry import RegistryRelease, Retry
from bakelib.spaces.node import NpmPublisher, Rehearsal
from bakelib.spaces.node import verdaccio as verdaccio_module
from tests.utils.stepped import invoke, step_rows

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
        result = self.ctx.run(
            ["npm", "exec", "--registry", registry_url, "--yes", f"{MAIN}@{version}", "--", "-V"],
            check=False,
        )
        if result.returncode != 0:
            raise typer.Exit(1)


VERDACCIO_PORT = 48730
VERDACCIO_URL = f"http://127.0.0.1:{VERDACCIO_PORT}/"


class FakeNpm:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.cli_version = "11.21.3"
        self.served: dict[str, str] = {}
        self.attempts: list[str] = []
        self.uploads: list[tuple[str, str]] = []
        self.sleeps: list[float] = []
        self.view_failure: str | None = None
        self.publish_lag = 0
        self.hidden: dict[str, int] = {}
        self.publish_refusal = "npm error code E403\n"
        self.hidden_at_main_publish: list[str] = []
        self.containers: set[str] = set()
        self.verdaccio_configs: list[str] = []
        self.npmrc_paths: set[str] = set()
        self.ping_failures = 0
        self.rehearse_code = 0
        self.looked_up: list[str] = []
        self.api_lag: dict[str, int] = {}
        self.api_failures: dict[str, int] = {}

    def lookup(self, registry_name: str, package: str, version: str) -> RegistryRelease | None:
        assert registry_name == "npm"
        spec = f"{package}@{version}"
        self.looked_up.append(spec)
        if self.api_failures.get(spec):
            self.api_failures[spec] -= 1
            raise ConnectionResetError("connection reset")
        if self.api_lag.get(spec):
            self.api_lag[spec] -= 1
            return None
        return RegistryRelease(files=None) if spec in self.served else None

    def run(self, ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        # a string runs in a shell, which fills in the variables of its env
        if isinstance(cmd, str):
            cmd = shlex.split(string.Template(cmd).safe_substitute(kwargs.get("env") or {}))
        args = [str(part) for part in cmd]
        if ctx.obj.dry_run and kwargs.get("dry_run") is not False:
            return _done(args)
        self.commands.append(args)
        match args:
            case ["npm", "--version"]:
                return _done(args, f"{self.cli_version}\n")
            case ["npm", "view", spec, "version", *_]:
                return self._view(args, spec)
            case ["npm", "publish", tarball, "--tag", tag, *_]:
                self._userconfig(args)
                result = self._publish(args, Path(tarball), tag)
                if kwargs.get("stream"):
                    typer.echo(result.stderr, err=True, nl=False)
                return result
            case ["npm", "ping", *_]:
                self._userconfig(args)
                self.ping_failures -= 1
                return _done(args, code=1 if self.ping_failures >= 0 else 0)
            case ["npm", "exec", *_]:
                return _done(args, code=self.rehearse_code)
            case ["docker", "run", *rest]:
                self.containers.add(rest[rest.index("--name") + 1])
                mount = rest[rest.index("--volume") + 1].rsplit(":", 2)[0]
                self.verdaccio_configs.append(Path(mount).read_text())
            case ["docker", "rm", "--force", name]:
                self.containers.discard(name)
        return _done(args)

    def _userconfig(self, args: list[str]) -> None:
        if "--userconfig" in args:
            npmrc = Path(args[args.index("--userconfig") + 1])
            assert f"registry={VERDACCIO_URL}" in npmrc.read_text()
            self.npmrc_paths.add(npmrc.as_posix())

    def ran(self, *prefix: str) -> list[list[str]]:
        return [cmd for cmd in self.commands if cmd[: len(prefix)] == list(prefix)]

    @property
    def uploaded(self) -> list[str]:
        return [spec for spec, _ in self.uploads]

    def _view(self, args: list[str], spec: str) -> subprocess.CompletedProcess[str]:
        if self.view_failure is not None:
            return _done(args, code=1, stderr=self.view_failure)
        if self.hidden.get(spec, 0) > 0:
            self.hidden[spec] -= 1
        elif spec in self.served:
            return _done(args, f"{self.served[spec]}\n")
        name = spec.rsplit("@", 1)[0]
        if any(known.rsplit("@", 1)[0] == name for known in self.served):
            # npm answers an unknown version of a known package with nothing, exit 0
            return _done(args)
        return _done(args, code=1, stderr=f"npm error code E404\nnpm error 404 '{spec}'\n")

    def _publish(
        self, args: list[str], tarball: Path, tag: str
    ) -> subprocess.CompletedProcess[str]:
        with tarfile.open(tarball) as tar:
            member = tar.extractfile("package/package.json")
            assert member is not None
            manifest = json.loads(member.read())
        spec = f"{manifest['name']}@{manifest['version']}"
        self.attempts.append(spec)
        if spec in self.served:
            return _done(args, code=1, stderr=self.publish_refusal)
        if manifest["name"] == MAIN:
            self.hidden_at_main_publish = [
                known for known, misses in self.hidden.items() if misses > 0 and known != spec
            ]
        self.served[spec] = manifest["version"]
        if self.publish_lag:
            self.hidden[spec] = self.publish_lag
        self.uploads.append((spec, tag))
        return _done(args)


def _done(
    args: list[str], stdout: str = "", code: int = 0, stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=args, returncode=code, stdout=stdout, stderr=stderr)


@pytest.fixture
def npm(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeNpm:
    fake = FakeNpm()
    monkeypatch.setattr(Context, "run", lambda ctx, cmd, **kwargs: fake.run(ctx, cmd, **kwargs))
    monkeypatch.setattr(registry, "_sleep", fake.sleeps.append)
    monkeypatch.setattr(registry, "lookup_release", fake.lookup)
    monkeypatch.setattr(verdaccio_module, "_sleep", fake.sleeps.append)
    monkeypatch.setattr(verdaccio_module, "_free_port", lambda: VERDACCIO_PORT)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    return fake


class Clock:
    now = 0.0

    def pass_time(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock(npm: FakeNpm, monkeypatch: pytest.MonkeyPatch) -> Clock:
    _ = npm
    clock = Clock()
    monkeypatch.setattr(time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(registry, "_sleep", clock.pass_time)
    return clock


def _slow_down(npm: FakeNpm, clock: Clock, command: str, seconds: float) -> None:
    run = npm.run

    def slow_run(ctx: Context, cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["npm", command] or str(cmd).startswith(f"npm {command} "):
            clock.pass_time(seconds)
        return run(ctx, cmd, **kwargs)

    npm.run = slow_run


def _deploy(ctx: Context, version: str, registry: str = "npm", *extra: str) -> tuple[int, str]:
    args = ["deploy", "--registry", registry, "--version", version, *extra]
    result = invoke(DemoNodeLibSpace(), args, ctx)
    return result.exit_code, strip_ansi(result.output)


def _publishes(output: str) -> list[str]:
    return [
        line.strip() for line in output.splitlines() if line.strip().startswith("● Would publish")
    ]


@pytest.mark.parametrize("registry", ["npm", "local-npm"])
def test_a_dry_run_prints_every_publish_in_phase_order_and_uploads_nothing(
    npm: FakeNpm, real_ctx: Context, registry: str
) -> None:
    code, output = _deploy(real_ctx, "1.2.3-rc.1", registry, "--dry-run")

    assert code == 0, output
    assert _publishes(output) == [
        f"● Would publish {name}@1.2.3-rc.1 under pre-release" for name in [*PLATFORMS, MAIN]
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
    assert f"✓ npm {cli_version} (>= 11.5.1)" in output


@pytest.mark.parametrize("registry", ["npm", "local-npm"])
def test_bake_n_reads_the_npm_cli_version_and_uploads_nothing(
    npm: FakeNpm, tmp_path: Path, log_console: None, registry: str
) -> None:
    _ = log_console
    code, output = _deploy(context(chdir=tmp_path, dry_run=True), "1.2.3", registry)

    assert code == 0, output
    assert "✓ npm 11.21.3 (>= 11.5.1)" in output
    assert "Uploaded" not in output
    assert npm.commands == [["npm", "--version"]]


@pytest.fixture
def on_a_pull_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_event_name", "pull_request")


@pytest.mark.usefixtures("on_a_pull_request")
def test_refuses_to_upload_a_latest_version_to_npm_on_a_pull_request(
    npm: FakeNpm, real_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with pytest.raises(typer.Exit):
        NpmPublisher("npm").publish_phases(
            real_ctx, [[_tarball(Path("packed"), MAIN, "1.2.3")]], "1.2.3", []
        )

    captured = capsys.readouterr()
    assert "latest from a pull_request run" in " ".join((captured.out + captured.err).split())
    assert npm.ran("npm", "publish") == []


# build packs on a pull request too, whose head may be a released commit
@pytest.mark.usefixtures("on_a_pull_request")
@pytest.mark.parametrize("extra", [("--tier", "pre-deploy"), ("--dry-run",)])
def test_a_pull_request_packs_a_latest_version_for_npm(
    npm: FakeNpm, real_ctx: Context, extra: tuple[str, ...]
) -> None:
    _ = npm
    code, output = _deploy(real_ctx, "1.2.3", "npm", *extra)

    assert code == 0, output
    assert list(Path("dist/npm").glob("*/*.tgz"))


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


def test_deploy_refuses_a_registry_that_is_not_npm(npm: FakeNpm, real_ctx: Context) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "pypi", "--dry-run")

    assert code == 1
    assert "Invalid registry: 'pypi'" in output
    assert npm.commands == []


def test_deploy_steps_without_a_version_add_no_npm_steps() -> None:
    steps = DemoNodeLibSpace()._get_deploy_steps(registry="npm")

    assert not {"npm-version-check", "npm-cli-check", "npm-pack", "npm-publish"} & set(steps)


def _deploy_tarball(ctx: Context, tarball: Path) -> tuple[int, str]:
    class TarballNodeLibSpace(DemoNodeLibSpace):
        def _npm_publish_phases(self, version: str) -> list[list[Path]]:
            _ = version
            return [[tarball]]

    args = ["deploy", "--registry", "npm", "--version", "1.2.3", "--dry-run"]
    result = invoke(TarballNodeLibSpace(), args, ctx)
    return result.exit_code, strip_ansi(result.output)


def test_a_tarball_without_a_package_json_fails_naming_the_tarball(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    _ = npm
    tarball = tmp_path / "bare.tgz"
    with tarfile.open(tarball, "w:gz") as tar:
        tar.addfile(tarfile.TarInfo("package/index.js"), io.BytesIO())

    code, output = _deploy_tarball(real_ctx, tarball)

    assert code == 1
    assert "has no package/package.json" in output
    assert "Traceback" not in output


def test_a_tarball_holding_another_version_fails_before_publishing(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    code, output = _deploy_tarball(real_ctx, _tarball(tmp_path, MAIN, "1.2.2"))

    assert code == 1
    assert f"holds {MAIN}@1.2.2, not version 1.2.3" in " ".join(output.split())
    assert npm.ran("npm", "publish") == []


def _pack(ctx: Context, bakebook: NodeLibSpace, registry: str = "npm") -> tuple[int, str]:
    args = ["deploy", "--registry", registry, "--version", "1.2.3", "--tier", "pre-deploy"]
    result = invoke(bakebook, args, ctx)
    return result.exit_code, strip_ansi(result.output)


def _in_dist() -> list[str]:
    return sorted(path.as_posix() for path in Path("dist").rglob("*.tgz"))


def test_the_pre_deploy_tier_puts_each_phase_s_tarballs_in_a_folder_of_dist(
    npm: FakeNpm, real_ctx: Context
) -> None:
    stale = _tarball(Path("dist/npm/01"), "@demo/cli-gone", "1.2.2")

    code, output = _pack(real_ctx, DemoNodeLibSpace())

    assert code == 0, output
    assert not stale.exists()
    assert _in_dist() == [
        "dist/npm/01/demo-cli-darwin-arm64-1.2.3.tgz",
        "dist/npm/01/demo-cli-linux-x64-1.2.3.tgz",
        "dist/npm/02/demo-cli-1.2.3.tgz",
    ]
    assert npm.attempts == []


def test_a_build_leg_with_no_tarball_for_a_phase_fails_naming_the_phase(
    npm: FakeNpm, real_ctx: Context
) -> None:
    _ = npm

    class MainOnlySpace(DemoNodeLibSpace):
        def _npm_publish_phases(self, version: str) -> list[list[Path]]:
            return [[], [_tarball(Path("packed"), MAIN, version)]]

    code, output = _pack(real_ctx, MainOnlySpace())

    assert code == 1
    assert "Publish phase 1 of 2 holds no tarball" in " ".join(output.split())


def test_a_rehearsal_leaves_dist_as_the_build_made_it(npm: FakeNpm, real_ctx: Context) -> None:
    _ = npm
    code, output = _pack(real_ctx, DemoNodeLibSpace(), "local-npm")

    assert code == 0, output
    assert _in_dist() == []


def test_a_tarball_holding_another_version_never_leaves_the_build(
    npm: FakeNpm, real_ctx: Context
) -> None:
    _ = npm

    class OldTarballSpace(DemoNodeLibSpace):
        def _npm_publish_phases(self, version: str) -> list[list[Path]]:
            _ = version
            return [[_tarball(Path("packed"), MAIN, "1.2.2")]]

    code, output = _pack(real_ctx, OldTarballSpace())

    assert code == 1
    assert f"holds {MAIN}@1.2.2, not version 1.2.3" in " ".join(output.split())
    assert _in_dist() == []


def test_a_free_port_is_one_the_os_hands_out() -> None:
    assert 0 < verdaccio_module._free_port() < 65536


def test_npm_uploads_by_trusted_publishing_from_a_job_of_its_own() -> None:
    jobs = DemoNodeLibSpace()._get_registry_jobs()

    assert jobs["npm"].permissions["id-token"].access == "write"
    assert jobs["npm"].publish_step == "npm-publish"
    assert jobs["local-npm"].publish_step is None
    assert jobs["local-npm"].permissions == {}
    assert jobs["local-npm"].dist == "by-target"


@pytest.mark.usefixtures("in_github_actions")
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


@pytest.fixture
def in_github_actions(monkeypatch: pytest.MonkeyPatch, log_console: None) -> None:
    _ = log_console
    monkeypatch.setattr(bake_settings, "github_actions", True)


def test_a_real_upload_outside_github_actions_is_refused_with_a_dry_run_hint(
    npm: FakeNpm, real_ctx: Context
) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    assert "--dry-run" in output
    assert npm.attempts == []


@pytest.mark.usefixtures("in_github_actions")
def test_skips_the_packages_npm_already_has_looking_them_up_past_its_cache(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.served[f"{PLATFORMS[0]}@1.2.3"] = "1.2.3"

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 0, output
    assert npm.uploaded == [f"{PLATFORMS[1]}@1.2.3", f"{MAIN}@1.2.3"]
    assert f"{PLATFORMS[0]}@1.2.3" not in npm.attempts
    assert f"- Skipped {PLATFORMS[0]}@1.2.3: already on npm" in output
    assert "✓ npm-publish: 2 uploaded, 1 skipped" in output
    views = npm.ran("npm", "view")
    assert len(views) >= 3
    assert all("--prefer-online" in cmd for cmd in views)


@pytest.mark.usefixtures("in_github_actions")
def test_a_failed_lookup_fails_the_upload_instead_of_reading_as_absent(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.view_failure = "npm error code E503\nnpm error 503 Service Unavailable\n"

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    assert npm.attempts == []
    assert (
        f"::error::Looking up {PLATFORMS[0]}@1.2.3 on npm failed, so whether to upload it is "
        "unknown: npm error code E503\n"
    ) in output
    assert "│ npm error code E503" in output
    assert "│ npm error 503 Service Unavailable" in output


@pytest.mark.usefixtures("in_github_actions")
def test_a_rerun_racing_npm_lag_skips_a_package_npm_refuses_as_already_published(
    npm: FakeNpm, real_ctx: Context
) -> None:
    spec = f"{PLATFORMS[0]}@1.2.3-rc.1"
    npm.served[spec] = "1.2.3-rc.1"
    npm.hidden[spec] = 1

    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 0, output
    assert spec in npm.attempts
    assert spec not in npm.uploaded
    assert len(npm.uploads) == 2
    assert f"- Skipped {spec}: already on npm" in output


@pytest.mark.usefixtures("in_github_actions")
def test_a_publish_npm_refuses_for_a_version_it_does_not_serve_fails(
    npm: FakeNpm, real_ctx: Context
) -> None:
    spec = f"{PLATFORMS[0]}@1.2.3-rc.1"
    npm.served[spec] = "1.2.3-rc.1"
    npm.hidden[spec] = 2

    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 1
    assert f"Publishing {spec} to npm failed." in " ".join(output.split())
    assert "npm error code E403" in output
    assert f"{MAIN}@1.2.3-rc.1" not in npm.attempts


@pytest.mark.usefixtures("in_github_actions")
def test_a_rerun_while_npm_still_holds_a_version_waits_for_it_and_goes_on(
    npm: FakeNpm, real_ctx: Context
) -> None:
    spec = f"{PLATFORMS[0]}@1.2.3-rc.1"
    npm.served[spec] = "1.2.3-rc.1"
    npm.hidden[spec] = 5
    npm.publish_refusal = (
        "npm error code E409\nnpm error 409 Conflict - PUT https://registry.npmjs.org/x - "
        'Cannot publish over previously staged version "1.2.3-rc.1".\n'
    )

    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 0, output
    assert f"- Skipped {spec}: npm holds it from an earlier run" in output
    assert npm.hidden_at_main_publish == []
    assert npm.uploaded[-1] == f"{MAIN}@1.2.3-rc.1"


@pytest.mark.usefixtures("in_github_actions")
def test_waits_until_npm_serves_every_package_of_a_phase_before_the_next(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.publish_lag = 2

    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 0, output
    assert npm.hidden_at_main_publish == []
    assert npm.uploaded[-1] == f"{MAIN}@1.2.3-rc.1"
    assert npm.sleeps == [10, 10]
    assert "● Waiting for 2 packages at 1.2.3-rc.1 to show on npm" in output


@pytest.mark.usefixtures("in_github_actions")
def test_a_package_npm_never_serves_fails_before_the_next_phase(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.publish_lag = 10_000

    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 1
    assert f"{MAIN}@1.2.3-rc.1" not in npm.attempts
    assert set(npm.sleeps) == {10}
    assert sum(npm.sleeps) == 1800
    said = " ".join(output.split())
    assert "not served after 1800s of waiting, summed over the deploy" in said
    assert 'Versions page on npmjs.com shows "Validating"' in said
    assert "contact npm Support or release a new version" in said


@pytest.mark.usefixtures("in_github_actions")
def test_a_second_full_publish_skips_every_package(npm: FakeNpm, real_ctx: Context) -> None:
    first, _ = _deploy(real_ctx, "1.2.3", "npm")
    npm.attempts.clear()

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert (first, code) == (0, 0), output
    assert npm.attempts == []
    assert len(npm.uploads) == 3
    assert "npm-publish: 0 uploaded, 3 skipped" in output


@pytest.mark.usefixtures("in_github_actions", "on_a_pull_request")
def test_a_pull_request_uploads_a_prerelease_under_pre_release(
    npm: FakeNpm, real_ctx: Context
) -> None:
    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 0, output
    assert npm.uploads == [(f"{name}@1.2.3-rc.1", "pre-release") for name in [*PLATFORMS, MAIN]]


@pytest.mark.usefixtures("in_github_actions")
def test_every_publish_is_public_on_the_npm_registry(npm: FakeNpm, real_ctx: Context) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 0, output
    publishes = npm.ran("npm", "publish")
    assert len(publishes) == 3
    for cmd in publishes:
        registry_args = ["--registry", "https://registry.npmjs.org/", "--access", "public"]
        assert cmd[5:] == [*registry_args, "--ignore-scripts"]


def _ran_in_order(npm: FakeNpm) -> list[str]:
    return [" ".join(cmd[:2]) for cmd in npm.commands if cmd[0] == "docker" or cmd[1] != "view"]


def test_local_npm_rehearses_every_publish_phase_on_a_throwaway_verdaccio(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    code, output = _deploy(real_ctx, "1.2.3-rc.1", "local-npm")

    assert code == 0, output
    assert _ran_in_order(npm) == [
        "npm --version",
        "docker run",
        "npm ping",
        "npm_cli=$(npm exec",
        "npm publish",
        "npm publish",
        "npm publish",
        "npm exec",
        "docker rm",
    ]
    assert npm.uploads == [(f"{name}@1.2.3-rc.1", "pre-release") for name in [*PLATFORMS, MAIN]]
    assert npm.ran("npm", "exec")[0][2:4] == ["--registry", VERDACCIO_URL]
    assert all(cmd[5:7] == ["--registry", VERDACCIO_URL] for cmd in npm.ran("npm", "publish"))
    assert npm.sleeps == []
    assert npm.containers == set()
    assert "npm-publish: 3 uploaded, 0 skipped" in output
    assert not list((tmp_path / "temp").iterdir())


def test_verdaccio_runs_from_a_digest_pin_with_no_uplinks_and_anonymous_publish(
    npm: FakeNpm, real_ctx: Context
) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "local-npm")

    assert code == 0, output
    (run,) = npm.ran("docker", "run")
    assert any(part.startswith("verdaccio/verdaccio:6@sha256:") for part in run)
    assert run[run.index("--publish") + 1] == f"127.0.0.1:{VERDACCIO_PORT}:4873"
    (config,) = npm.verdaccio_configs
    assert "uplinks" not in config
    assert "proxy" not in config
    assert config.count("publish: $anonymous") == 2
    assert len(npm.npmrc_paths) == 1
    assert all("--userconfig" in cmd for cmd in npm.ran("npm", "publish"))


def test_verdaccio_is_pinged_until_it_answers(npm: FakeNpm, real_ctx: Context) -> None:
    npm.ping_failures = 2

    code, output = _deploy(real_ctx, "1.2.3", "local-npm")

    assert code == 0, output
    assert len(npm.ran("npm", "ping")) == 3
    assert npm.sleeps == [1, 1]
    assert f"✓ Verdaccio is up at {VERDACCIO_URL}" in output


def test_a_verdaccio_that_never_answers_fails_and_is_removed(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.ping_failures = 10_000

    code, output = _deploy(real_ctx, "1.2.3", "local-npm")

    assert code == 1
    assert len(npm.ran("npm", "ping")) == 60
    assert "did not answer" in output
    assert npm.ran("npm", "publish") == []
    assert npm.ran("docker", "run") and npm.containers == set()


def test_the_container_is_removed_after_a_failed_publish(npm: FakeNpm, real_ctx: Context) -> None:
    npm.view_failure = "npm error code E500\n"

    code, _ = _deploy(real_ctx, "1.2.3", "local-npm")

    assert code == 1
    assert npm.ran("docker", "run") and npm.containers == set()
    assert npm.ran("npm", "exec") == []


def test_a_failing_rehearse_fails_the_deploy_and_removes_the_container(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.rehearse_code = 1

    code, _ = _deploy(real_ctx, "1.2.3", "local-npm")

    assert code == 1
    assert len(npm.uploads) == 3
    assert npm.containers == set()


@pytest.mark.usefixtures("on_a_pull_request")
def test_a_pull_request_rehearses_a_latest_publish_on_local_npm(
    npm: FakeNpm, real_ctx: Context
) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "local-npm")

    assert code == 0, output
    assert {tag for _, tag in npm.uploads} == {"latest"}


def test_a_local_npm_dry_run_starts_no_container(npm: FakeNpm, real_ctx: Context) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "local-npm", "--dry-run")

    assert code == 0, output
    assert len(_publishes(output)) == 3
    assert [cmd for cmd in npm.commands if cmd[0] == "docker"] == []
    assert npm.ran("npm", "ping") == []


REHEARSAL_STEPS = [
    "npm-version-check",
    "npm-cli-check",
    "npm-pack",
    "verdaccio-start",
    "npm-publish",
    "npm-rehearse",
]


def _row_names(output: str) -> list[str]:
    # a step's name ends the line or has two spaces after it, unlike a sentence
    names = re.findall(rf"^{re.escape(MARKS.start)} (\S+(?: \S+)?)(?:  .*)?$", output, re.MULTILINE)
    return names or [" ".join(row.split()[1:3]) for row in step_rows(output)]


def test_bake_n_lists_the_rehearsal_steps_in_order_and_runs_nothing(
    npm: FakeNpm, tmp_path: Path, log_console: None
) -> None:
    _ = log_console
    code, output = _deploy(context(chdir=tmp_path, dry_run=True), "1.2.3", "local-npm")

    assert code == 0, output
    assert _row_names(output) == ["open verdaccio", *REHEARSAL_STEPS, "close verdaccio"]
    assert npm.commands == [["npm", "--version"]]
    assert npm.containers == set()


class SelfTestNodeLibSpace(DemoNodeLibSpace):
    def _add_rehearsal_steps(self, steps: Steps[Step], rehearsal: Rehearsal) -> Steps[Step]:
        steps = super()._add_rehearsal_steps(steps, rehearsal)

        def publish_partial() -> None:
            rehearsal.publish("npm-publish-partial", [rehearsal.phases[0][:1]])

        def publish_again() -> None:
            if rehearsal.publish("npm-publish-again").uploaded:
                raise typer.Exit(1)

        steps.add(
            {
                "npm-publish-partial": Step(publish_partial, after="verdaccio-start"),
                "npm-publish-again": Step(publish_again, after="npm-publish"),
            }
        )
        return steps.extend("npm-publish", after="npm-publish-partial").extend(
            "npm-rehearse", after="npm-publish-again"
        )


def test_a_subclass_adds_a_step_before_and_after_the_rehearsal_publish(
    npm: FakeNpm, real_ctx: Context, log_console: None
) -> None:
    _ = log_console
    args = ["deploy", "--registry", "local-npm", "--version", "1.2.3"]
    result = invoke(SelfTestNodeLibSpace(), args, real_ctx)
    output = strip_ansi(result.output)

    assert result.exit_code == 0, output
    assert _row_names(output) == [
        "open verdaccio",
        "npm-version-check",
        "npm-cli-check",
        "npm-pack",
        "verdaccio-start",
        "npm-publish-partial",
        "npm-publish",
        "npm-publish-again",
        "npm-rehearse",
        "close verdaccio",
    ]
    reports = re.findall(r"^✓ npm-publish\S*: (.+)$", output, re.MULTILINE)
    assert reports == ["1 uploaded, 0 skipped", "2 uploaded, 1 skipped", "0 uploaded, 3 skipped"]
    assert npm.containers == set()


def _plan(ctx: Context, registry_name: str, *extra: str) -> list[str]:
    code, output = _deploy(ctx, "1.2.3", registry_name, "--plan", *extra)
    assert code == 0, output
    return output.splitlines()


def test_the_plan_waits_for_npm_after_the_publish(npm: FakeNpm, real_ctx: Context) -> None:
    lines = _plan(real_ctx, "npm")

    waits = [index for index, line in enumerate(lines) if line.startswith("post-deploy")]
    assert len(waits) == 1
    assert re.match(r"post-deploy\s+registry-has-version\b", lines[waits[0]])
    assert not any("npm-publish" in line for line in lines[waits[0] :])
    assert npm.looked_up == []


@pytest.mark.usefixtures("in_github_actions")
@pytest.mark.parametrize("registry_name", ["npm", "local-npm"])
def test_an_upload_with_no_pack_in_its_run_fails_naming_it(
    npm: FakeNpm, real_ctx: Context, registry_name: str
) -> None:
    code, output = _deploy(real_ctx, "1.2.3", registry_name, "--tier", "deploy")

    assert code == 1
    assert "Nothing is packed to publish: run npm-pack in the same run" in " ".join(output.split())
    assert npm.uploads == []


@pytest.mark.usefixtures("in_github_actions")
def test_the_tiers_up_to_deploy_pack_and_upload_without_the_wait(
    npm: FakeNpm, real_ctx: Context
) -> None:
    code, output = _deploy(real_ctx, "1.2.3", "npm", "--tier", "pre-deploy", "--tier", "deploy")

    assert code == 0, output
    assert npm.uploaded == [f"{name}@1.2.3" for name in [*PLATFORMS, MAIN]]
    assert npm.looked_up == []


@pytest.mark.parametrize(("registry_name", "extra"), [("local-npm", []), ("npm", ["--dry-run"])])
def test_no_upload_to_npm_means_no_wait_for_npm(
    npm: FakeNpm, real_ctx: Context, registry_name: str, extra: list[str]
) -> None:
    _ = npm
    lines = _plan(real_ctx, registry_name, *extra)

    assert not any("registry-has-version" in line for line in lines)


@pytest.mark.usefixtures("in_github_actions")
def test_post_deploy_looks_up_only_the_last_publish_phase(npm: FakeNpm, real_ctx: Context) -> None:
    code, output = _deploy(real_ctx, "1.2.3-rc.1", "npm")

    assert code == 0, output
    assert npm.looked_up == [f"{MAIN}@1.2.3-rc.1"]
    assert f"✓ {MAIN}@1.2.3-rc.1  present" in output


@pytest.mark.usefixtures("in_github_actions")
def test_post_deploy_waits_until_npm_serves_the_last_phase(npm: FakeNpm, real_ctx: Context) -> None:
    npm.api_lag[f"{MAIN}@1.2.3"] = 24

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 0, output
    assert npm.sleeps == [10] * 24
    assert output.count(f"● waiting for npm to serve {MAIN}@1.2.3\n") == 1


@pytest.mark.usefixtures("in_github_actions")
def test_post_deploy_fails_after_thirty_minutes_when_npm_never_serves_the_last_phase(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.api_lag[f"{MAIN}@1.2.3"] = 10_000

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    assert npm.sleeps == [10] * 180
    assert f"✗ {MAIN}@1.2.3  missing" in output


@pytest.mark.usefixtures("in_github_actions")
def test_the_waits_of_every_phase_and_post_deploy_share_thirty_minutes(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.publish_lag = 121
    npm.api_lag[f"{MAIN}@1.2.3"] = 10_000

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    assert npm.uploaded[-1] == f"{MAIN}@1.2.3"
    assert sum(npm.sleeps) == 1800
    assert f"✗ {MAIN}@1.2.3  missing" in output


@pytest.mark.usefixtures("in_github_actions")
def test_slow_lookups_count_towards_the_thirty_minutes(
    npm: FakeNpm, clock: Clock, real_ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow_lookup(registry_name: str, package: str, version: str) -> RegistryRelease | None:
        clock.pass_time(20)
        return npm.lookup(registry_name, package, version)

    monkeypatch.setattr(registry, "lookup_release", slow_lookup)
    npm.api_lag[f"{MAIN}@1.2.3"] = 10_000

    code, _ = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    assert 1800 <= clock.now <= 1830


@pytest.mark.usefixtures("in_github_actions")
def test_slow_lookups_between_phases_count_towards_the_thirty_minutes(
    npm: FakeNpm, clock: Clock, real_ctx: Context
) -> None:
    _slow_down(npm, clock, "view", 20)
    npm.publish_lag = 10_000

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    first_lookup, each_retry = 40, 50
    assert f"not served after {first_lookup + 36 * each_retry}s" in " ".join(output.split())


@pytest.mark.usefixtures("in_github_actions")
def test_slow_uploads_use_up_none_of_the_thirty_minutes(
    npm: FakeNpm, clock: Clock, real_ctx: Context
) -> None:
    _slow_down(npm, clock, "publish", 1800)
    npm.publish_lag = 1
    npm.api_lag[f"{MAIN}@1.2.3"] = 1

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 0, output
    assert npm.uploaded == [f"{name}@1.2.3" for name in [*PLATFORMS, MAIN]]
    assert clock.now == 3 * 1800 + 2 * 10


class AddsProvenance(NpmPublisher):
    @property
    def publish_command(self) -> str:
        return f"{super().publish_command} --provenance"


class PublishesWithProvenance(DemoNodeLibSpace):
    def get_publisher(self, registry: str) -> Publisher:
        return AddsProvenance(registry)


@pytest.mark.usefixtures("in_github_actions")
def test_a_deploy_runs_the_publish_command_of_the_space_s_publisher(
    npm: FakeNpm, real_ctx: Context
) -> None:
    result = invoke(
        PublishesWithProvenance(), ["deploy", "--registry", "npm", "--version", "1.2.3"], real_ctx
    )

    assert result.exit_code == 0, result.output
    assert npm.uploads == [(f"{name}@1.2.3", "latest") for name in [*PLATFORMS, MAIN]]
    assert all(cmd[-1] == "--provenance" for cmd in npm.ran("npm", "publish"))


def test_a_dry_run_shows_the_publish_command_of_the_space_s_publisher(
    npm: FakeNpm, real_ctx: Context
) -> None:
    _ = npm
    args = ["deploy", "--registry", "npm", "--version", "1.2.3", "--dry-run"]
    result = invoke(PublishesWithProvenance(), args, real_ctx)

    output = " ".join(strip_ansi(result.output).split())
    assert result.exit_code == 0, output
    assert output.count("--ignore-scripts --provenance") == 3
    assert "demo-cli-1.2.3.tgz" in output
    assert "$t" not in output


class OverridesTheWait(NpmPublisher):
    def wait_until_served(  # ty: ignore[incompatible-method-override]
        self, ctx: Context, names: Sequence[str], version: str, npm_args: Sequence[str]
    ) -> None:
        super().wait_until_served(ctx, names, version, npm_args)


def test_a_wait_override_that_takes_no_retry_shares_the_limit_of_its_deploy(
    npm: FakeNpm, clock: Clock, real_ctx: Context, tmp_path: Path
) -> None:
    _ = clock
    npm.publish_lag = 1
    phases = [[_tarball(tmp_path, name, "1.2.3")] for name in [*PLATFORMS, MAIN]]
    retry = Retry(10, 600)

    report = OverridesTheWait("npm").publish_phases(real_ctx, phases, "1.2.3", [], retry=retry)

    assert len(report.uploaded) == 3
    assert retry.waited == 20


def test_publish_phases_without_a_retry_shares_thirty_minutes_between_its_waits(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    npm.publish_lag = 121
    phases = [[_tarball(tmp_path, name, "1.2.3")] for name in [*PLATFORMS, MAIN]]

    with pytest.raises(typer.Exit):
        NpmPublisher("npm").publish_phases(real_ctx, phases, "1.2.3", [])

    assert len(npm.uploaded) == 2
    assert sum(npm.sleeps) == 1800


def test_each_direct_wait_without_a_retry_has_its_own_thirty_minutes(
    npm: FakeNpm, real_ctx: Context, tmp_path: Path
) -> None:
    publisher = NpmPublisher("npm")
    used_up = Retry(10, 0)
    publisher.publish_phases(
        real_ctx, [[_tarball(tmp_path, MAIN, "1.2.3")]], "1.2.3", [], retry=used_up
    )

    for _ in range(2):
        npm.hidden[f"{MAIN}@1.2.3"] = 121
        publisher.wait_until_served(real_ctx, [MAIN], "1.2.3", [])

    assert npm.sleeps == [10] * 242


@pytest.mark.usefixtures("in_github_actions")
def test_post_deploy_retries_a_failed_lookup_like_a_missing_package(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.api_failures[f"{MAIN}@1.2.3"] = 1

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 0, output
    assert npm.sleeps == [10]


@pytest.mark.usefixtures("in_github_actions")
def test_post_deploy_reports_a_lookup_that_keeps_failing_with_its_error(
    npm: FakeNpm, real_ctx: Context
) -> None:
    npm.api_failures[f"{MAIN}@1.2.3"] = 10_000

    code, output = _deploy(real_ctx, "1.2.3", "npm")

    assert code == 1
    assert sum(npm.sleeps) == 1800
    assert f"✗ {MAIN}@1.2.3  lookup failed" in output
    assert "│ connection reset" in output


class NoPackages(DemoNodeLibSpace):
    def _npm_packages(self) -> list[list[str]]:
        return []

    def _npm_publish_phases(self, version: str) -> list[list[Path]]:
        _ = version
        return []


def test_a_dry_run_that_packs_no_npm_packages_passes(npm: FakeNpm, real_ctx: Context) -> None:
    args = ["deploy", "--registry", "npm", "--version", "1.2.3", "--dry-run"]
    result = invoke(NoPackages(), args, real_ctx)

    assert result.exit_code == 0, result.output
    assert "0 uploaded" in strip_ansi(result.output)
    assert npm.uploads == []


def test_bake_n_passes_when_there_are_no_npm_packages(
    npm: FakeNpm, tmp_path: Path, log_console: None
) -> None:
    _ = npm, log_console

    args = ["deploy", "--registry", "npm", "--version", "1.2.3"]
    result = invoke(NoPackages(), args, context(chdir=tmp_path, dry_run=True))

    assert result.exit_code == 0, result.output
    assert "Would check npm" not in result.output


def test_bake_n_prints_what_the_wait_would_check_and_asks_nothing(
    npm: FakeNpm, tmp_path: Path, log_console: None
) -> None:
    _ = log_console
    code, output = _deploy(context(chdir=tmp_path, dry_run=True), "1.2.3", "npm")

    assert code == 0, output
    assert f"● Would check npm for {MAIN} 1.2.3" in output
    assert f"Would check npm for {PLATFORMS[0]} 1.2.3" not in output
    assert npm.looked_up == []
