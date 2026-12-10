from pathlib import Path
from unittest.mock import patch

from bakelib.utils._checks import gitignored


def test_gitignored_ignores_nothing_when_git_cannot_start(tmp_path: Path) -> None:
    with patch("subprocess.run", side_effect=FileNotFoundError("git")):
        assert gitignored(tmp_path, ["module.py"]) == set()
