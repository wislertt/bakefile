import subprocess
import sys
from pathlib import Path

import pytest

from bake import context
from bake.utils.settings import bake_settings
from bakefile import bakebook
from bakelib.spaces.python.space import PythonSpace
from tests.utils.misc import write_pyproject


def test_pre_commit_lists_untracked_files_and_folders_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    for name in ("pkg/tracked.py", "pkg/new.py", "ignored.py", "new dir/a.py"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("", encoding="utf-8")
    write_pyproject(tmp_path)
    subprocess.run(
        ["git", "add", ".gitignore", "pkg/tracked.py", "pyproject.toml"], cwd=tmp_path, check=True
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bake_settings, "pre_commit", True)

    with context(chdir=tmp_path):
        assert sorted(PythonSpace()._untracked_paths()) == ["new dir/", "pkg/new.py"]


def _project(
    project: Path, monkeypatch: pytest.MonkeyPatch, files: dict[str, str], tracked: list[str]
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    (project / "pyproject.toml").write_text(
        '[project]\nname = "probe"\nversion = "0"\ndependencies = []\n', encoding="utf-8"
    )
    for name, text in files.items():
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "pyproject.toml", *tracked], cwd=project, check=True)
    monkeypatch.chdir(project)
    monkeypatch.setattr(bake_settings, "pre_commit", True)


def _run_tool(project: Path, name: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    # through bake's runner, as an argv list as the lint step passes it
    tool = (Path(sys.executable).parent / name).as_posix()
    ctx = context(chdir=project)
    with ctx:
        return ctx.run([tool, *args], check=False, capture_output=True, stream=False, cwd=project)


def test_ty_skips_untracked_files_with_spaces_and_brackets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = 'x: int = "s"\n'
    files = {"ok.py": "x: int = 1\n", "new dir/a.py": bad, "pkg/[new].py": bad, "-s.py": bad}
    if sys.platform != "win32":
        files["b\\sl.py"] = bad
    _project(tmp_path, monkeypatch, files, tracked=["ok.py"])

    with context(chdir=tmp_path):
        args = PythonSpace()._ty_check_args()
    result = _run_tool(tmp_path, "ty", ["check", *args])

    assert result.returncode == 0, result.stdout + result.stderr


def test_deptry_skips_an_untracked_file_but_not_a_tracked_file_it_prefixes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"pkg/a.py": "import requests\n", "pkg/a": "", "new.py": "import numpy\n"}
    _project(tmp_path, monkeypatch, files, tracked=["pkg/a.py"])

    with context(chdir=tmp_path):
        args = PythonSpace()._deptry_args()
    result = _run_tool(tmp_path, "deptry", args)

    output = result.stdout + result.stderr
    assert result.returncode == 1
    assert "'requests'" in output
    assert "'numpy'" not in output


@pytest.mark.parametrize("subcommand", ["format", "check"])
def test_ruff_skips_untracked_files_and_keeps_the_pyproject_excludes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, subcommand: str
) -> None:
    bad = "import os\nx=1\n"
    drafts = ["new.py", "new dir/a.py", "pkg/[new].py", "a,b.py", "w{z}.py", "!x.py", "-s.py"]
    if sys.platform != "win32":
        drafts += ["b\\sl.py", "s*.py"]
    skipped = ["excluded/a.py", "extended/a.py"]
    checked = ["pkg/new.py", "sxx.py"]
    files = dict.fromkeys([*drafts, *skipped, *checked], bad)
    _project(tmp_path, monkeypatch, files, tracked=[*skipped, *checked])
    with (tmp_path / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write('[tool.ruff]\nexclude = ["excluded"]\nextend-exclude = ["extended"]\n')

    with context(chdir=tmp_path):
        space = PythonSpace()
        args = space._ruff_format_args() if subcommand == "format" else space._ruff_check_args()
    result = _run_tool(tmp_path, "ruff", [subcommand, *args])

    assert result.returncode == 1, result.stdout + result.stderr
    fixed = {name for name in files if (tmp_path / name).read_text(encoding="utf-8") != bad}
    assert fixed == set(checked)


def _complexipy_project(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nested = "".join(f"{'    ' * depth}if a > {depth}:\n" for depth in range(1, 8))
    too_complex = f"def f(a):\n{nested}{'    ' * 8}return 1\n"
    drafts = ["new.py", "src/é.py", "src/my file.py", "src/new dir/a.py", "src/pkg/[n].py"]
    tracked = ["src/a.py", "src/pkg/n.py", "src/my-file.py", "src/gone.py", "src/generated/a.py"]
    _project(project, monkeypatch, dict.fromkeys([*drafts, *tracked], too_complex), tracked)
    (project / "src/gone.py").unlink()
    with (project / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write('[tool.complexipy]\nexclude = ["src/generated/**"]\n')


def test_complexipy_reads_every_tracked_file_and_keeps_the_pyproject_excludes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _complexipy_project(tmp_path, monkeypatch)

    with context(chdir=tmp_path):
        args = bakebook._complexipy_args()
    result = _run_tool(tmp_path, "complexipy", ["--plain", *args])

    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "gone.py" not in output
    reported = {line.split(".py:")[0] + ".py" for line in result.stdout.splitlines() if line}
    assert {name.replace("\\", "/") for name in reported} == {
        "src/a.py",
        "src/pkg/n.py",
        "src/my-file.py",
    }


def test_complexipy_reads_the_src_folder_outside_pre_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _complexipy_project(tmp_path, monkeypatch)
    monkeypatch.setattr(bake_settings, "pre_commit", False)

    with context(chdir=tmp_path):
        assert bakebook._complexipy_args() == ["src", "--failed"]
