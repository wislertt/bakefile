import os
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
    upgrade_mise_tools,
)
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


class TestTrustForReleaseAgeLine:
    TRUSTED = "MISE_TRUSTED_CONFIG_PATHS"
    LINE = '[settings]\nminimum_release_age = "1d"\n'

    @pytest.fixture(autouse=True)
    def repo(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv(self.TRUSTED, raising=False)
        return tmp_path

    @pytest.mark.parametrize("config", ["mise.toml", ".mise.toml"])
    def test_every_mise_command_trusts_only_the_config_with_the_line(
        self, config: str, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (repo / config).write_text(self.LINE)
        runs = record_runs(monkeypatch)
        install_mise_tools(mock_ctx)
        upgrade_mise_tools(mock_ctx)
        add_missing_mise_tools(mock_ctx, {"uv"})

        assert {run.cmd for run in runs} == {
            "mise lock",
            "mise lock --check",
            "mise install",
            "mise doctor",
            "mise list --local",
            "mise upgrade",
            "mise use 'uv'",
        }
        assert all(run.env == {self.TRUSTED: str(Path.cwd() / config)} for run in runs)
        assert self.TRUSTED not in os.environ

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
        [None, '[env]\nFOO = "bar"\n', "[settings]\njobs = 2\n", "not toml"],
        ids=["no-config", "env", "other-setting", "broken"],
    )
    def test_a_config_without_the_line_gets_no_trust(
        self, text: str | None, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        if text is not None:
            (repo / "mise.toml").write_text(text)
        runs = record_runs(monkeypatch)
        upgrade_mise_tools(mock_ctx)

        assert "mise upgrade" in [run.cmd for run in runs]
        assert [run.env for run in runs] == [None] * len(runs)
