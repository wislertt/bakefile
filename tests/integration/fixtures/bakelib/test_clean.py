import subprocess
import sys
from pathlib import Path

import pytest

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.misc.clean import CleanUtils


def test_dry_run_lists_what_clean_would_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    (repo / ".gitignore").write_text(".venv/\nbuild/\n.env\n", encoding="utf-8")
    for folder in (".venv", "build"):
        (repo / folder).mkdir()
        (repo / folder / "file").write_text("", encoding="utf-8")
    (repo / ".env").write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(repo / ".venv"))
    monkeypatch.chdir(repo)

    with context(chdir=repo, dry_run=True):
        CleanUtils().clean()

    out = strip_ansi(capsys.readouterr().out)
    assert "Would skip .env" in out
    assert "Would remove build" in out
    # the running venv goes last
    assert out.rstrip().endswith("Would remove .venv")
    assert all((repo / name).exists() for name in (".venv", "build", ".env"))
