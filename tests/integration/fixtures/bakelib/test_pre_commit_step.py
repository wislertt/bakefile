import subprocess
from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings
from bakelib import PreCommitSpace

# the lint hook would always fail, so a run that passes shows it was skipped
CONFIG = """\
repos:
    - repo: local
      hooks:
          - id: says-ready
            name: says-ready
            entry: git grep --quiet ready -- a.txt
            language: system
            pass_filenames: false
          - id: lint
            name: lint
            entry: git no-such-command
            language: system
            pass_filenames: false
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PRE_COMMIT_HOME", str(tmp_path / "pre-commit-home"))
    monkeypatch.delenv("SKIP", raising=False)
    monkeypatch.setattr(bake_settings, "pre_commit", False)
    return tmp_path


def _lint_hooks() -> int:
    try:
        with context(chdir=Path.cwd()):
            PreCommitSpace().lint(no_tiers=True, include=["pre-commit"])
    except typer.Exit as e:
        return int(e.exit_code)
    return 0


@pytest.mark.parametrize(
    ("text", "code", "result"),
    [
        pytest.param("ready\n", 0, "Passed", id="hook-passes"),
        pytest.param("draft\n", 1, "Failed", id="hook-fails"),
    ],
)
def test_lint_passes_or_fails_with_the_repos_own_hook(
    text: str, code: int, result: str, project: Path, capfd: pytest.CaptureFixture
) -> None:
    (project / ".pre-commit-config.yaml").write_text(CONFIG, encoding="utf-8")
    (project / "a.txt").write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "add", ".pre-commit-config.yaml", "a.txt"], check=True)

    exit_code = _lint_hooks()

    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)
    assert exit_code == code, output
    assert f"{result}\n" in output
    assert ("If files changed, run the same command again." in output) is (code != 0)
