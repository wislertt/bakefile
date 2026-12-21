from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.python.space import PythonSpace
from tests.utils.misc import write_pyproject

COMMENTED_OUT_CODE = "value = 1\n# value = compute(2)\n"
PLAIN_COMMENT = "value = 1\n# two would overflow the buffer\n"


def ruff_check(folder: Path, source: str, monkeypatch: pytest.MonkeyPatch) -> int:
    (folder / "module.py").write_text(source, encoding="utf-8")
    write_pyproject(folder)
    # bakelib reads the project from the process cwd, which context(chdir=) does not change
    monkeypatch.chdir(folder)
    try:
        with context(chdir=folder):
            PythonSpace().lint(no_tiers=True, include=["ruff-check"])
    except typer.Exit as e:
        return int(e.exit_code)
    return 0


def test_lint_fails_on_commented_out_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture
) -> None:
    assert ruff_check(tmp_path, COMMENTED_OUT_CODE, monkeypatch) != 0

    captured = capfd.readouterr()
    assert "ERA001" in strip_ansi(captured.out + captured.err)
    assert (tmp_path / "module.py").read_text(encoding="utf-8") == COMMENTED_OUT_CODE


def test_lint_passes_a_plain_comment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert ruff_check(tmp_path, PLAIN_COMMENT, monkeypatch) == 0
