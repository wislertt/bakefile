from unittest.mock import patch

import pytest

from bake import Context
from bakelib.utils._mise import NODE, NODE_SPEC, NPM_BACKEND_PREFIX, add_missing_mise_tools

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
