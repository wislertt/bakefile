import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from bake import Context
from bakelib.utils._mise import (
    NODE,
    NODE_SPEC,
    NPM_BACKEND_PREFIX,
    add_missing_mise_tools,
    install_mise_tools,
    lock_mise_tools,
    needs_trust_only_for_bake_settings,
    upgrade_mise_tools,
)
from tests.utils.quick_cases import mark_slow_except
from tests.utils.runs import record_runs

NPM_OXFMT = f"{NPM_BACKEND_PREFIX}oxfmt"


class TestNodeForNpmTools:
    @pytest.mark.parametrize(
        ("listed", "tools", "expected"),
        [
            (set(), {NPM_OXFMT}, [f"mise use '{NODE_SPEC}'", f"mise use '{NPM_OXFMT}'"]),
            (
                {f"{NPM_BACKEND_PREFIX}mint"},
                {"uv"},
                [f"mise use '{NODE_SPEC}'", "mise use 'uv'"],
            ),
            ({NODE}, {NPM_OXFMT}, [f"mise use '{NPM_OXFMT}'"]),
            (set(), {NODE, NPM_OXFMT}, [f"mise use '{NODE}'", f"mise use '{NPM_OXFMT}'"]),
            (set(), {"uv"}, ["mise use 'uv'"]),
        ],
        ids=[
            "bake-adds-npm-tool",
            "repo-lists-npm-tool",
            "node-listed",
            "space-adds-node",
            "no-npm-tool",
        ],
    )
    def test_adds_node_when_an_npm_tool_is_present(
        self,
        listed: set[str],
        tools: set[str],
        expected: list[str],
        mock_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("bakelib.utils._mise.local_mise_tools", lambda _ctx: listed)

        with mock_ctx, patch.object(mock_ctx, "run") as run_mock:
            add_missing_mise_tools(mock_ctx, tools)

        assert [call.args[0] for call in run_mock.call_args_list] == expected


class TestTrustForTheSettingsBakeAdds:
    TRUSTED = "MISE_TRUSTED_CONFIG_PATHS"
    LINE = '[settings]\nminimum_release_age = "1d"\n'
    RUST = 'idiomatic_version_file_enable_tools = ["rust"]\n'

    @pytest.fixture(autouse=True)
    def repo(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv(self.TRUSTED, raising=False)
        return tmp_path

    @pytest.mark.parametrize("config", ["mise.toml", ".mise.toml"])
    def test_every_mise_command_trusts_only_the_config_with_the_line(
        self, config: str, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (repo / config).write_text(f'{self.LINE}[tools]\nuv = "1"\njq = ["1.7", "1.6"]\n')
        runs = record_runs(monkeypatch)
        install_mise_tools(mock_ctx)
        upgrade_mise_tools(mock_ctx)
        add_missing_mise_tools(mock_ctx, {"uv"})

        assert {run.cmd for run in runs} == {
            "mise lock",
            "mise settings get lockfile",
            "mise lock --check",
            "mise install",
            "mise doctor",
            "mise list --local",
            "mise upgrade",
            "mise use 'uv'",
        }
        assert all(run.env == {self.TRUSTED: str(Path.cwd() / config)} for run in runs)
        assert self.TRUSTED not in os.environ

    @pytest.mark.parametrize(
        "lines", [f"[settings]\n{RUST}", f"{LINE}{RUST}"], ids=["alone", "both"]
    )
    def test_the_rust_version_file_setting_is_trusted_as_the_release_age_is(
        self, lines: str, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (repo / "mise.toml").write_text(f'{lines}[tools]\nuv = "1"\n')
        runs = record_runs(monkeypatch)
        upgrade_mise_tools(mock_ctx)

        trusted = {self.TRUSTED: str(Path.cwd() / "mise.toml")}
        assert [run.env for run in runs] == [trusted] * len(runs)

    def test_paths_the_user_already_trusts_stay_trusted(
        self, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (repo / "mise.toml").write_text(self.LINE)
        monkeypatch.setenv(self.TRUSTED, "/elsewhere")
        runs = record_runs(monkeypatch)
        upgrade_mise_tools(mock_ctx)

        trusted = f"/elsewhere{os.pathsep}{Path.cwd() / 'mise.toml'}"
        assert [run.env for run in runs] == [{self.TRUSTED: trusted}] * len(runs)

    @pytest.mark.parametrize(
        "text",
        [
            None,
            '[env]\nFOO = "bar"\n',
            "[settings]\njobs = 2\n",
            "not toml",
            f"{LINE}jobs = 2\n",
            f'{LINE}[env]\nFOO = "bar"\n',
            f'{LINE}[tasks.a]\nrun = "x"\n',
            f'{LINE}[hooks]\nenter = "x"\n',
            f"{LINE}[tools]\njq = \"{{{{ exec(command='x') }}}}\"\n",
            f"{LINE}[tools]\njq = [\"{{{{ exec(command='x') }}}}\"]\n",
            f'{LINE}[tools]\n"{{{{ exec(command=\'x\') }}}}" = "1"\n',
            f'{LINE}[tools]\njq = {{ version = "1", postinstall = "x" }}\n',
            f'{LINE}[tools]\n"jq[postinstall=x]" = "1"\n',
            "[settings]\nminimum_release_age = \"{{ exec(command='x') }}\"\n",
            "[settings]\n",
            '[settings]\nidiomatic_version_file_enable_tools = ["node"]\n',
            '[settings]\nidiomatic_version_file_enable_tools = ["rust", "node"]\n',
            '[settings]\nidiomatic_version_file_enable_tools = "rust"\n',
            "[settings]\nidiomatic_version_file_enable_tools = []\n",
            f"[settings]\n{RUST}jobs = 2\n",
            f'[settings]\n{RUST}[env]\nFOO = "bar"\n',
            f'[settings]\n{RUST}[hooks]\nenter = "x"\n',
            f"[settings]\n{RUST}[tools]\njq = \"{{{{ exec(command='x') }}}}\"\n",
        ],
        ids=[
            "no-config",
            "env",
            "other-setting",
            "broken",
            "line-and-other-setting",
            "line-and-env",
            "line-and-tasks",
            "line-and-hooks",
            "line-and-tool-template",
            "line-and-tool-list-template",
            "line-and-tool-name-template",
            "line-and-tool-options",
            "line-and-tool-name-options",
            "template-in-the-line",
            "empty-settings",
            "version-files-of-another-tool",
            "version-files-of-rust-and-another-tool",
            "version-files-as-a-string",
            "version-files-of-no-tool",
            "rust-and-other-setting",
            "rust-and-env",
            "rust-and-hooks",
            "rust-and-tool-template",
        ],
    )
    def test_a_config_with_more_than_those_settings_and_plain_tools_gets_no_trust(
        self, text: str | None, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        if text is not None:
            (repo / "mise.toml").write_text(text)
        runs = record_runs(monkeypatch)
        upgrade_mise_tools(mock_ctx)

        assert "mise upgrade" in [run.cmd for run in runs]
        assert [run.env for run in runs] == [None] * len(runs)


@pytest.mark.parametrize(
    ("lockfile", "checks"), [("false", 0), ("true", 1), ("", 1)], ids=["off", "on", "unset"]
)
def test_the_lock_is_checked_unless_mise_says_lockfiles_are_off(
    lockfile: str,
    checks: int,
    tmp_path: Path,
    mock_ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("mise.toml").write_text('[tools]\nuv = "1"\n')
    Path("mise.lock").touch()
    runs = record_runs(monkeypatch, stdout=lockfile)
    upgrade_mise_tools(mock_ctx)

    assert "mise upgrade" in [run.cmd for run in runs]
    assert [run.cmd for run in runs].count("mise lock --check") == checks


@pytest.mark.parametrize("setup", [install_mise_tools, upgrade_mise_tools, lock_mise_tools])
@pytest.mark.parametrize(("lockfile", "locks"), [("false", 0), ("", 1)], ids=["off", "unset"])
def test_a_missing_lock_is_created_unless_mise_says_lockfiles_are_off(
    setup: Callable[[Context], None],
    lockfile: str,
    locks: int,
    tmp_path: Path,
    mock_ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("mise.toml").write_text('[tools]\nuv = "1"\n')
    runs = record_runs(monkeypatch, stdout=lockfile)
    setup(mock_ctx)

    assert [run.cmd for run in runs].count("mise lock") == locks


@pytest.mark.parametrize(
    ("setup", "lock_exists"),
    [
        (install_mise_tools, False),
        (lock_mise_tools, False),
        (upgrade_mise_tools, False),
        (upgrade_mise_tools, True),
    ],
    ids=["install", "lock", "upgrade", "upgrade-existing-lock"],
)
def test_a_rejected_lock_that_another_mise_lock_completes_passes(
    setup: Callable[[Context], None],
    lock_exists: bool,
    tmp_path: Path,
    mock_ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("mise.toml").write_text('[tools]\nbun = "1"\nnode = "26"\n')
    lock = Path("mise.lock")
    partial, complete = "bun has linux-x64-baseline", "bun and node have linux-x64-baseline"
    if lock_exists:
        lock.write_text(partial)

    # mise lock fills only the platforms a lock already has, and bun adds its own to a new one
    def run(self: Context, cmd: str, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        _ = self
        if cmd == "mise lock":
            lock.write_text(complete if lock.exists() else partial)
        rejected = cmd == "mise lock --check" and lock.read_text() != complete
        return subprocess.CompletedProcess(cmd, int(rejected), "", "")

    monkeypatch.setattr(Context, "run", run)
    setup(mock_ctx)

    assert lock.read_text() == complete


ACCEPTED_TOOLS: dict[str, list[object]] = {
    "uv": ["latest", "1", "1.7", "1.7.1", ["1.7", "latest"]],
    "bitwarden-secrets-manager": ["latest"],
    "node": ["latest", "lts", "24", "24.1.0", ["lts", "22"]],
    "aqua:cargo-bins/cargo-binstall": ["latest", "1.15.7"],
    "aqua:kubernetes/kubernetes/kubectl": ["latest"],
    "cargo:cargo-audit": ["latest", "0.22", "0.22.1"],
    "npm:oxfmt": ["latest", "1", "1.2.3"],
    "npm:@antfu/ni": ["latest", "1.2.3"],
    "pipx:pre-commit": ["latest", "4.5.1", "4.6.0rc1"],
    "pipx:bakefile": ["latest", "0.0.141", "0.0.141b6.post4", "0.0.141a1.dev2"],
}
REFUSED_VERSIONS: dict[str, list[object]] = {
    "uv": [
        "0a1b2c3d4e5f",
        "1234567",
        "1.2.3-0.20260101000000-0a1b2c3d4e5f",
        "1.2.3-rc.1",
        "v1.2.3",
        "lts",
        "stable",
        "beta",
        "nightly",
        "main",
        "system",
        "path:./evil",
        "path:/tmp/evil",
        "PATH:./evil",
        " path:./evil",
        "1.2.3 path:./evil",
        "ref:main",
        "ref-main",
        "rev:abc123",
        "tag:v1",
        "branch:main",
        "prefix:1.2",
        "sub-1:latest",
        "file:evil",
        "https://example.invalid/x",
        "./evil",
        "../evil",
        "/tmp/evil",
        "~/evil",
        "1/../../evil",
        "1\\evil",
        "latest\n",
        "-1",
        "1.",
        "\u0661.2",
        "",
        1,
        True,
        {"version": "latest"},
        ["1.7", "path:./evil"],
        [["1.7"]],
    ],
    "node": ["ref:main", "lts/jod", "nightly"],
    "aqua:owner/tool": ["0a1b2c3d4e5f", "main", "1.2.3/../evil"],
    "cargo:cargo-audit": ["0a1b2c3d4e5f", "rev:abc123", "branch:main", "HEAD"],
    "npm:evil": ["1.tgz", "1.2.3-x.tgz", "1.tar", "1.tar.gz", "next", "owner/repo", "file:evil"],
    "pipx:evil": ["1.zip", "1.0.whl", "1.0.tar.gz", "1.0+x.tgz", "1.0/x", "1.0 @ file:x"],
}
REFUSED_TOOLS = [
    "go:github.com/owner/tool",
    "go:evil.example/x/y",
    "go:./evil",
    "go:github.com/../evil",
    "asdf:owner/plugin",
    "asdf:https://example.invalid/x",
    "vfox:owner/plugin",
    "vfox:https://example.invalid/x",
    "http:tool",
    "s3:tool",
    "spm:owner/tool",
    "github:owner/tool",
    "github:owner/..",
    "gitlab:group/tool",
    "forgejo:owner/tool",
    "ubi:owner/tool",
    "conda:graphviz",
    "dotnet:csharpier",
    "gem:rubocop",
    "gem:./evil.gem",
    "core:node",
    "nosuch:tool",
    "npm:./evil",
    "npm:evil.tgz",
    "npm:file:evil",
    "npm:owner/repo",
    "npm:@owner/..",
    "npm:git+https://example.invalid/x",
    "npm:https://example.invalid/x.tgz",
    "pipx:./evil",
    "pipx:evil.whl",
    "pipx:owner/repo",
    "pipx:git+https://example.invalid/x",
    "cargo:https://example.invalid/x",
    "cargo:owner/repo",
    "aqua:owner",
    "aqua:owner/..",
    "uv[postinstall=evil]",
    "./evil",
    "../evil",
    "/tmp/evil",
    "-evil",
    "uv\n",
    "",
]


# one of each kind of version and tool; the others are slow
QUICK_TOOLS = {
    repr(tool)
    for tool in [
        *(("uv", version) for version in ACCEPTED_TOOLS["uv"]),
        ("node", "lts"),
        ("node", ["lts", "22"]),
        ("aqua:kubernetes/kubernetes/kubectl", "latest"),
        ("cargo:cargo-audit", "0.22.1"),
        ("npm:@antfu/ni", "latest"),
        ("npm:oxfmt", "1.2.3"),
        ("pipx:pre-commit", "4.6.0rc1"),
        ("pipx:bakefile", "0.0.141b6.post4"),
        ("pipx:bakefile", "0.0.141a1.dev2"),
        ("uv", "0a1b2c3d4e5f"),
        ("uv", "1.2.3-rc.1"),
        ("uv", "lts"),
        ("uv", "path:./evil"),
        ("uv", " path:./evil"),
        ("uv", "ref:main"),
        ("uv", "latest\n"),
        ("uv", "-1"),
        ("uv", "\u0661.2"),
        ("uv", ""),
        ("uv", True),
        ("uv", {"version": "latest"}),
        ("uv", ["1.7", "path:./evil"]),
        ("uv", [["1.7"]]),
        ("node", "lts/jod"),
        ("aqua:owner/tool", "1.2.3/../evil"),
        ("cargo:cargo-audit", "HEAD"),
        ("npm:evil", "1.tgz"),
        ("pipx:evil", "1.0 @ file:x"),
        ("go:./evil", "latest"),
        ("asdf:owner/plugin", "latest"),
        ("github:owner/tool", "latest"),
        ("npm:git+https://example.invalid/x", "latest"),
        ("pipx:owner/repo", "latest"),
        ("aqua:owner/..", "latest"),
        ("uv[postinstall=evil]", "latest"),
        ("./evil", "latest"),
        ("", "latest"),
    ]
}


def _tool(name: str, version: object, trusted: bool) -> tuple[str, pytest.ParameterSet]:
    return repr((name, version)), pytest.param(name, version, trusted)


class TestOnlyPublishedReleasesAreTrusted:
    SETTINGS = '[settings]\nminimum_release_age = "1d"\n'

    def _trusts(self, tmp_path: Path, name: str, version: object) -> bool:
        config = tmp_path / "mise.toml"
        # a JSON string, list, number or boolean is also a TOML one
        value = json.dumps(version).replace('": ', '" = ')
        config.write_text(f"{self.SETTINGS}[tools]\n{json.dumps(name)} = {value}\n")
        return needs_trust_only_for_bake_settings(config)

    @pytest.mark.parametrize(
        ("name", "version", "trusted"),
        mark_slow_except(
            QUICK_TOOLS,
            [
                *(
                    _tool(name, v, True)
                    for name, versions in ACCEPTED_TOOLS.items()
                    for v in versions
                ),
                *(
                    _tool(name, v, False)
                    for name, versions in REFUSED_VERSIONS.items()
                    for v in versions
                ),
                *(_tool(name, "latest", False) for name in REFUSED_TOOLS),
            ],
        ),
        ids=repr,
    )
    def test_a_tool_is_trusted_only_as_a_published_release(
        self, name: str, version: object, trusted: bool, tmp_path: Path
    ) -> None:
        assert self._trusts(tmp_path, name, version) is trusted

    @pytest.mark.parametrize(
        ("age", "trusted"),
        [("1d", True), ("6 months", True), ("2026-12-01T00:00:00Z", True), ("", False)],
    )
    def test_the_release_age_is_a_duration_or_a_date(
        self, age: str, trusted: bool, tmp_path: Path
    ) -> None:
        config = tmp_path / "mise.toml"
        config.write_text(f'[settings]\nminimum_release_age = "{age}"\n')
        assert needs_trust_only_for_bake_settings(config) is trusted

    @pytest.mark.parametrize(
        "text", ['settings = "x"\n', f'tools = "x"\n{SETTINGS}'], ids=["settings", "tools"]
    )
    def test_a_config_with_a_value_for_a_table_is_not_trusted(
        self, text: str, tmp_path: Path
    ) -> None:
        config = tmp_path / "mise.toml"
        config.write_text(text)
        assert needs_trust_only_for_bake_settings(config) is False
