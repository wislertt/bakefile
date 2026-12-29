import base64
import hashlib
import io
import json
import os
import shutil
import sys
import threading
import tomllib
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import typer

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.spaces.python import PythonSpace
from bakelib.utils._mise import (
    check_mise_lock,
    create_missing_mise_lock,
    local_mise_tools,
    run_mise,
)

TOOL = "early-tool"
DEPENDENCY = "early-dep"
UNTIMED = "untimed-pkg"
PIPX_TOOL = f"pipx:{TOOL}"
OLD, NEW = "1.0.0", "1.1.0"
SIMPLE_JSON = "application/vnd.pypi.simple.v1+json"


class OneDaySpace(PythonSpace):
    release_age_days = 1

    def _get_mise_tools(self) -> set[str]:
        return set()


def _wheel(name: str, version: str, requires: str) -> bytes:
    module = name.replace("-", "_")
    info = f"{module}-{version}.dist-info"
    files = {
        f"{module}.py": "def main() -> None: ...\n",
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n{requires}",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{info}/entry_points.txt": f"[console_scripts]\n{name} = {module}:main\n",
    }
    record = f"{info}/RECORD,,\n"
    for path, text in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest()).decode()
        record += f"{path},sha256={digest.rstrip('=')},{len(text)}\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, text in {**files, f"{info}/RECORD": record}.items():
            archive.writestr(path, text)
    return buffer.getvalue()


def _index_pages(
    name: str, uploads: dict[str, datetime], requires: str = ""
) -> dict[str, tuple[str, bytes]]:
    # uv reads /simple/, mise reads the versions from /pypi/
    pages: dict[str, tuple[str, bytes]] = {}
    files = []
    releases = {}
    for version, uploaded in uploads.items():
        wheel = _wheel(name, version, requires)
        filename = f"{name.replace('-', '_')}-{version}-py3-none-any.whl"
        pages[f"/{filename}"] = ("application/octet-stream", wheel)
        files.append(
            {
                "filename": filename,
                "url": f"/{filename}",
                "hashes": {"sha256": hashlib.sha256(wheel).hexdigest()},
                "upload-time": f"{uploaded:%Y-%m-%dT%H:%M:%SZ}",
            }
        )
        releases[version] = [{"upload_time": f"{uploaded:%Y-%m-%dT%H:%M:%S}"}]
        release = {"info": {"name": name, "version": version}, "urls": releases[version]}
        pages[f"/pypi/{name}/{version}/json"] = ("application/json", json.dumps(release).encode())
    simple = {"meta": {"api-version": "1.1"}, "name": name, "files": files}
    project = {"info": {"name": name, "version": max(uploads)}, "releases": releases}
    pages[f"/simple/{name}/"] = (SIMPLE_JSON, json.dumps(simple).encode())
    pages[f"/pypi/{name}/json"] = ("application/json", json.dumps(project).encode())
    return pages


@pytest.fixture
def index_url() -> Iterator[str]:
    # a local index, so a release less than a day old always exists and no network is needed
    now = datetime.now(UTC)
    old = now - timedelta(days=400)
    untimed = _index_pages(UNTIMED, {OLD: old})
    project = json.loads(untimed[f"/simple/{UNTIMED}/"][1])
    del project["files"][0]["upload-time"]
    untimed[f"/simple/{UNTIMED}/"] = (SIMPLE_JSON, json.dumps(project).encode())
    pages = {
        **untimed,
        **_index_pages(DEPENDENCY, {OLD: old}),
        **_index_pages(
            TOOL,
            {OLD: old, NEW: now - timedelta(hours=1)},
            requires=f"Requires-Dist: {DEPENDENCY}\n",
        ),
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path not in pages:
                self.send_error(404)
                return
            content_type, body = pages[self.path]
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_HEAD(self) -> None:
            self.do_GET()

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()


@pytest.fixture
def allowed_machine_commands() -> tuple[str, ...]:
    # these run for real: `ctx` puts mise's folders in tmp_path, else the guard still refuses them
    return ("mise lock", "mise trust", "mise upgrade", "uv lock", "uv sync")


@pytest.fixture
def ctx(index_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Context]:
    # fails rather than skips, so this never stops running unnoticed
    assert shutil.which("mise") is not None, "mise is not on PATH"
    # `uv run` names its own binary here: a mise shim finds no uv under the empty MISE_DATA_DIR
    uv = os.environ.get("UV") or shutil.which("uv")
    assert uv is not None, "uv is not on PATH"
    # drops the UV_EXCLUDE_NEWER of tests/conftest.py, which would win over the config file
    for name in [name for name in os.environ if name.startswith(("MISE_", "UV_"))]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([str(Path(uv).parent), os.environ["PATH"]]))
    settings = {
        "UV_CACHE_DIR": tmp_path / "uv-cache",
        "UV_DEFAULT_INDEX": f"{index_url}/simple",
        "UV_PYTHON": sys.executable,
        "UV_PYTHON_DOWNLOADS": "never",
        "MISE_DATA_DIR": tmp_path / "mise-data",
        "MISE_CACHE_DIR": tmp_path / "mise-cache",
        "MISE_CONFIG_DIR": tmp_path / "mise-config",
        "MISE_STATE_DIR": tmp_path / "mise-state",
        "MISE_SYSTEM_CONFIG_DIR": tmp_path / "mise-system",
        "MISE_CEILING_PATHS": tmp_path,
        # mise trusts a config with [settings], as the release age line is, only when told
        "MISE_TRUSTED_CONFIG_PATHS": tmp_path / "repo",
        "MISE_PIPX_REGISTRY_URL": f"{index_url}/pypi/{{}}/json",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, str(value))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "repo"\nversion = "0"\nrequires-python = ">=3.11"\n'
        f'dependencies = ["{TOOL}"]\n\n[tool.uv]\npackage = false\n'
    )
    monkeypatch.chdir(repo)
    ctx = context(chdir=repo)
    with ctx:
        yield ctx


def uv_locked() -> str:
    packages = tomllib.loads(Path("uv.lock").read_text())["package"]
    return next(package["version"] for package in packages if package["name"] == TOOL)


def mise_locked() -> list[str]:
    return [
        tool["version"] for tool in tomllib.loads(Path("mise.lock").read_text())["tools"][PIPX_TOOL]
    ]


def test_a_uv_exemption_entry_survives_the_next_update(ctx: Context) -> None:
    space = OneDaySpace()
    space._write_release_age()
    space._upgrade_dependencies()
    assert uv_locked() == OLD

    pyproject = Path("pyproject.toml")
    pyproject.write_text(
        f'{pyproject.read_text()}exclude-newer-package = {{ {TOOL} = "0 days" }}\n'
    )
    ctx.run(f"uv lock --upgrade-package {TOOL}")
    assert uv_locked() == NEW

    space._upgrade_dependencies()
    space._check_release_age()
    assert uv_locked() == NEW


def test_a_mise_pipx_upgrade_by_flag_survives_the_next_update(ctx: Context) -> None:
    Path("mise.toml").write_text(f'[tools]\n"{PIPX_TOOL}" = "latest"\n')
    space = OneDaySpace()
    space._write_release_age()
    space._upgrade_mise_tools()
    assert mise_locked() == [OLD]

    ctx.run(f"mise upgrade --minimum-release-age 0d {PIPX_TOOL}")
    assert mise_locked() == [NEW]

    space._upgrade_mise_tools()
    space._check_release_age()
    assert mise_locked() == [NEW]


@pytest.fixture
def untrusted_ctx(ctx: Context, monkeypatch: pytest.MonkeyPatch) -> Context:
    # mise trusts every config in CI
    for name in ("CI", "GITHUB_ACTIONS", "CONTINUOUS_INTEGRATION", "MISE_TRUSTED_CONFIG_PATHS"):
        monkeypatch.delenv(name, raising=False)
    return ctx


def test_bake_locks_after_adding_the_first_mise_setting_and_records_no_trust(
    untrusted_ctx: Context, tmp_path: Path
) -> None:
    Path("mise.toml").write_text(f'[tools]\n"{PIPX_TOOL}" = "latest"\n')
    space = OneDaySpace()
    space.setup_dev(no_tiers=True, include=["release-age"])
    assert mise_locked() == [OLD]
    assert local_mise_tools(untrusted_ctx) == {PIPX_TOOL}

    by_hand = untrusted_ctx.run("mise lock --check", check=False, capture_output=True)
    assert by_hand.returncode != 0
    assert "not trusted" in by_hand.stderr
    assert not (tmp_path / "mise-state" / "trusted-configs").exists()


@pytest.mark.parametrize(
    "extra",
    [
        "[env]\nX = \"{{ exec(command='touch ran') }}\"\n",
        "[tools]\nX = \"{{ exec(command='touch ran') }}\"\n",
    ],
    ids=["env", "tools"],
)
def test_a_config_that_runs_a_command_is_refused_naming_mise_trust(
    extra: str, untrusted_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    Path("mise.toml").write_text(f'[settings]\nminimum_release_age = "1d"\n\n{extra}')
    with pytest.raises(typer.Exit):
        run_mise(untrusted_ctx, "list --local")
    assert "Trust them with `mise trust`" in strip_ansi("".join(capfd.readouterr()))
    assert not Path("ran").exists()


@pytest.mark.parametrize(
    "extra",
    ['min_version = "2020.1.1"\n', "[tasks.a]\nrun = 'true'\n"],
    ids=["min-version", "tasks"],
)
def test_the_line_in_a_config_bake_does_not_trust_goes_in_once_the_user_trusts_it(
    extra: str, untrusted_ctx: Context, capfd: pytest.CaptureFixture[str]
) -> None:
    config = Path("mise.toml")
    before = f'{extra}\n[tools]\n"{PIPX_TOOL}" = "latest"\n'
    config.write_text(before)
    space = OneDaySpace()
    with pytest.raises(typer.Exit):
        space.setup_dev(no_tiers=True, include=["release-age"])
    printed = " ".join(strip_ansi("".join(capfd.readouterr())).split())
    assert "Run `mise trust`, then run this again" in printed
    assert config.read_text() == before

    untrusted_ctx.run("mise trust")
    capfd.readouterr()
    space.setup_dev(no_tiers=True, include=["release-age"])
    assert "Run `mise trust`" not in strip_ansi("".join(capfd.readouterr()))
    space._check_release_age()
    assert mise_locked() == [OLD]


@pytest.mark.parametrize("where", ["repo", "global"])
def test_a_repo_with_mise_lockfiles_off_gets_no_lock_and_passes_the_check(
    where: str, ctx: Context, tmp_path: Path
) -> None:
    off = "[settings]\nlockfile = false\n"
    tools = f'[tools]\n"{PIPX_TOOL}" = "latest"\n'
    Path("mise.toml").write_text(f"{off}{tools}" if where == "repo" else tools)
    if where == "global":
        (tmp_path / "mise-config").mkdir()
        (tmp_path / "mise-config" / "config.toml").write_text(off)
    create_missing_mise_lock(ctx)
    assert not Path("mise.lock").exists()
    check_mise_lock(ctx)


def test_a_lock_mise_rejects_is_removed_with_the_line(ctx: Context) -> None:
    _ = ctx
    config = Path("mise.toml")
    before = f'[tools]\n"{PIPX_TOOL}" = "{NEW}"\n'
    config.write_text(before)
    with pytest.raises(typer.Exit):
        OneDaySpace().setup_dev(no_tiers=True, include=["release-age"])
    assert config.read_text() == before
    assert not Path("mise.lock").exists()


def test_uv_waits_when_a_uv_toml_hides_the_pyproject_table(ctx: Context) -> None:
    _ = ctx
    Path("uv.toml").write_text('index-strategy = "first-index"\n')
    space = OneDaySpace()
    space._write_release_age()
    space._check_release_age()
    assert uv_locked() == OLD


def test_a_package_the_index_gives_no_publish_time_keeps_the_lock_and_the_named_entry_works(
    ctx: Context,
) -> None:
    pyproject = Path("pyproject.toml")
    before = pyproject.read_text().replace(f'"{TOOL}"', f'"{TOOL}", "{UNTIMED}"')
    pyproject.write_text(before)
    ctx.run("uv lock")
    space = OneDaySpace()
    space.post_update(no_tiers=True, include=["release-age"])
    space._check_release_age()
    assert pyproject.read_text() == before
    assert uv_locked() == NEW

    entry = f"exclude-newer-package = {{ {UNTIMED} = false }}"
    assert any(entry in message.message for message in ctx.obj.summary.entries)
    pyproject.write_text(f"{before}{entry}\n")
    space.post_update(no_tiers=True, include=["release-age"])
    assert uv_locked() == OLD
