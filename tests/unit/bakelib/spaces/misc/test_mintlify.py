from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, patch

import orjson
import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import MintlifySpace


def _runs(mock_ctx: Context, call: Callable[[], None]) -> list[tuple[str, object]]:
    runs: list[tuple[str, object]] = []

    def capture_run(cmd: str, **kwargs: object) -> None:
        runs.append((cmd, kwargs.get("cwd")))

    with mock_ctx, patch.object(mock_ctx, "run", side_effect=capture_run):
        call()
    return runs


class TestDocs:
    def test_docs_runs_the_dev_server_in_docs_site(self, mock_ctx: Context) -> None:
        space = MintlifySpace()
        assert _runs(mock_ctx, space.docs) == [("mint dev", Path("docs/site"))]

    def test_docs_check_runs_broken_links_in_docs_site(self, mock_ctx: Context) -> None:
        space = MintlifySpace()
        assert _runs(mock_ctx, space.docs_check) == [("mint broken-links", Path("docs/site"))]

    def test_docs_dir_field_moves_both_commands(self, mock_ctx: Context) -> None:
        space = MintlifySpace(mintlify_docs_dir=Path("site"))
        assert _runs(mock_ctx, space.docs) == [("mint dev", Path("site"))]
        assert _runs(mock_ctx, space.docs_check) == [("mint broken-links", Path("site"))]


class TestLint:
    def test_lint_checks_broken_links(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            MintlifySpace().lint()
        err = strip_ansi(capsys.readouterr().err)
        assert "oxfmt" in err
        assert "mint broken-links" in err


class TestTools:
    def test_tools_lists_mint(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            MintlifySpace().tools()
        assert "mint" in strip_ansi(capsys.readouterr().out).splitlines()

    def test_setup_adds_the_mint_package_through_mise(self, mock_ctx: Context) -> None:
        mise_list = MagicMock(stdout=orjson.dumps({}))
        runs: list[str] = []

        def capture_run(cmd: str, **_: object) -> object:
            runs.append(cmd)
            return mise_list

        with mock_ctx, patch.object(mock_ctx, "run", side_effect=capture_run):
            MintlifySpace()._add_mise_tools()
        assert "mise use 'npm:mint'" in runs
