from unittest.mock import MagicMock, patch

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.rust.space import check_rust_version_matches_stable


class TestCheckRustVersionMatchesStable:
    def test_returns_early_when_versions_match(self, mock_ctx: Context) -> None:
        mock_result = MagicMock()
        mock_result.stdout = "rustc 1.75.0\n"
        mock_result.returncode = 0

        with patch.object(mock_ctx, "run", return_value=mock_result):
            check_rust_version_matches_stable(mock_ctx)

    def test_warns_when_versions_differ_with_valid_version_format(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        current_result = MagicMock()
        current_result.stdout = "rustc 1.70.0\n"
        stable_result = MagicMock()
        stable_result.stdout = "rustc 1.75.0\n"
        stable_result.returncode = 0

        with patch.object(mock_ctx, "run") as mock_run:
            mock_run.side_effect = [current_result, stable_result]
            check_rust_version_matches_stable(mock_ctx)

        captured = capsys.readouterr()
        output = strip_ansi(captured.err)
        assert "1.70.0" in output
        assert "1.75.0" in output
        assert "differs from stable" in output

    def test_warns_when_versions_differ_with_invalid_version_format(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        current_result = MagicMock()
        current_result.stdout = "rustc custom-build\n"
        stable_result = MagicMock()
        stable_result.stdout = "rustc another-build\n"
        stable_result.returncode = 0

        with patch.object(mock_ctx, "run") as mock_run:
            mock_run.side_effect = [current_result, stable_result]
            check_rust_version_matches_stable(mock_ctx)

        captured = capsys.readouterr()
        output = strip_ansi(captured.err)
        assert "custom-build" in output
        assert "another-build" in output
        assert "differs from stable" in output

    def test_warns_when_stable_is_not_installed(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        current = MagicMock(stdout="rustc 1.75.0\n", returncode=0)
        stable = MagicMock(stdout="", returncode=1)

        with patch.object(mock_ctx, "run", side_effect=[current, stable]):
            check_rust_version_matches_stable(mock_ctx)

        assert "stable is not installed" in strip_ansi(capsys.readouterr().err)
