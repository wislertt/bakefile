import subprocess
from pathlib import Path

import pytest

from bake import context
from bake.utils.settings import bake_settings
from bakelib.spaces.python.space import PythonSpace


def test_pre_commit_lists_untracked_files_and_folders_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    for name in ("pkg/tracked.py", "pkg/new.py", "ignored.py", "new dir/a.py"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("", encoding="utf-8")
    subprocess.run(["git", "add", ".gitignore", "pkg/tracked.py"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bake_settings, "pre_commit", True)

    with context(chdir=tmp_path):
        assert sorted(PythonSpace()._untracked_paths()) == ["new dir/", "pkg/new.py"]
