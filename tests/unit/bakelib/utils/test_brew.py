import pytest

from bake import Context
from bakelib.utils._brew import setup_brew


class TestSetupFunctions:
    def test_setup_brew_runs_brew_commands(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        setup_brew(mock_ctx)
        captured = capsys.readouterr()
        assert "brew update" in captured.err
        assert "brew upgrade" in captured.err
        assert "brew cleanup" in captured.err
        assert "brew list" in captured.err
        assert "brew leaves" in captured.err
