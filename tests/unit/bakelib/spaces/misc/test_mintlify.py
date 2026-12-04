import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import MintlifySpace


def _dry_runs(
    mock_ctx: Context, call: Callable[[], None], caplog: pytest.LogCaptureFixture
) -> list[tuple[str, object]]:
    caplog.clear()
    with mock_ctx, caplog.at_level(logging.DEBUG):
        call()
    return [
        (r.getMessage().removeprefix("[dry-run] "), getattr(r, "cwd", None))
        for r in caplog.records
        if r.getMessage().startswith("[dry-run] ")
    ]


class TestDocs:
    def test_docs_runs_the_dev_server_in_docs_site(
        self, mock_ctx: Context, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture
    ) -> None:
        runs = _dry_runs(mock_ctx, MintlifySpace().docs, caplog)

        assert "mint dev" in strip_ansi(capsys.readouterr().err)
        assert runs == [("mint dev", Path("docs/site"))]

    def test_docs_check_runs_broken_links_in_docs_site(
        self, mock_ctx: Context, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture
    ) -> None:
        runs = _dry_runs(mock_ctx, MintlifySpace().docs_check, caplog)

        assert "mint broken-links" in strip_ansi(capsys.readouterr().err)
        assert runs == [("mint broken-links", Path("docs/site"))]

    def test_docs_dir_field_moves_both_commands(
        self, mock_ctx: Context, caplog: pytest.LogCaptureFixture
    ) -> None:
        space = MintlifySpace(mintlify_docs_dir=Path("site"))

        assert _dry_runs(mock_ctx, space.docs, caplog) == [("mint dev", Path("site"))]
        assert _dry_runs(mock_ctx, space.docs_check, caplog) == [
            ("mint broken-links", Path("site"))
        ]


class TestLint:
    def test_lint_skips_broken_links(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            MintlifySpace().lint()
        err = strip_ansi(capsys.readouterr().err)
        assert "oxfmt" in err
        assert "mint broken-links" not in err

    def test_lint_slow_checks_broken_links(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            MintlifySpace().lint(slow=1)
        err = strip_ansi(capsys.readouterr().err)
        assert "oxfmt" in err
        assert "mint broken-links" in err


class TestTools:
    def test_tools_lists_mint(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with mock_ctx:
            MintlifySpace().tools()
        assert "mint" in strip_ansi(capsys.readouterr().out).splitlines()

    def test_setup_adds_the_mint_package_through_mise(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # mise list reads the real machine even in dry-run
        monkeypatch.setattr("bakelib.spaces.base._tools.local_mise_tools", lambda _ctx: set())
        with mock_ctx:
            MintlifySpace()._add_mise_tools()
        assert "mise use 'npm:mint'" in strip_ansi(capsys.readouterr().err)
