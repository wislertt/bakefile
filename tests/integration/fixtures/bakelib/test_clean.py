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


def _repo_with_non_ascii_names(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
    for name in ("café.log", "日本.log", "plain.log"):
        (repo / name).write_text("", encoding="utf-8")
    return repo


def test_dry_run_lists_non_ascii_names_unescaped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    repo = _repo_with_non_ascii_names(tmp_path)
    monkeypatch.chdir(repo)

    with context(chdir=repo, dry_run=True):
        CleanUtils().clean(exclude_patterns=["日本.log"])

    out = strip_ansi(capsys.readouterr().out)
    assert "Would remove café.log" in out
    assert "Would skip 日本.log" in out
    assert "Would remove plain.log" in out


def test_clean_removes_non_ascii_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo_with_non_ascii_names(tmp_path)
    monkeypatch.chdir(repo)

    with context(chdir=repo):
        CleanUtils().clean(exclude_patterns=["日本.log"])

    assert not (repo / "café.log").exists()
    assert not (repo / "plain.log").exists()
    assert (repo / "日本.log").exists()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    monkeypatch.chdir(repo)
    return repo


def _write(repo: Path, *paths: str) -> None:
    for path in paths:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("", encoding="utf-8")


def _files(repo: Path) -> set[str]:
    return {
        path.relative_to(repo).as_posix()
        for path in repo.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(repo).parts
    } - {".gitignore"}


def _clean(folder: Path, *excludes: str, keep_running_venv: bool = False) -> None:
    with context(chdir=folder):
        CleanUtils()._clean(
            exclude_patterns=list(excludes),
            default_excludes=True,
            keep_running_venv=keep_running_venv,
        )


@pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses these names")
@pytest.mark.parametrize(
    ("ignored", "kept"),
    [
        ("report ", "report"),
        (" todo", "todo"),
        ("src\u2028debug.log", "src/main.py"),
        ("a\nWould remove notes", "notes"),
        ('a"b\\c\t.log', "b"),
    ],
)
def test_clean_removes_the_exact_name_git_ignores(repo: Path, ignored: str, kept: str) -> None:
    _write(repo, ignored, kept)
    pattern = ignored.replace("\n", "?").replace("\\", "?").replace(" ", "\\ ")
    (repo / ".gitignore").write_text(f"/{pattern}\n", encoding="utf-8")

    _clean(repo)

    assert _files(repo) == {kept}


@pytest.mark.parametrize("stored", ["cafe\u0301", "caf\u00e9"])
def test_exclude_pattern_matches_a_name_in_either_unicode_form(repo: Path, stored: str) -> None:
    (repo / ".gitignore").write_text("gen/\n", encoding="utf-8")
    _write(repo, f"gen/{stored}.db", "gen/junk")

    _clean(repo, "caf\u00e9.db")

    assert _files(repo) == {f"gen/{stored}.db"}


def test_running_venv_holding_a_git_repository_stays_whole(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / ".gitignore").write_text(".venv/\nbuild/\n", encoding="utf-8")
    _write(repo, ".venv/bin/python", ".venv/lib/a.py", ".venv/src/dep/m.py", "build/out")
    subprocess.run(["git", "init", "--quiet"], cwd=repo / ".venv/src/dep", check=True)
    monkeypatch.setattr(sys, "prefix", str(repo / ".venv"))

    _clean(repo, keep_running_venv=True)

    assert _files(repo) == {".venv/bin/python", ".venv/lib/a.py", ".venv/src/dep/m.py"}


@pytest.mark.parametrize("parent", ["data", ".venv", "node_modules"])
def test_a_git_repository_in_an_ignored_folder_stays_and_the_rest_goes(
    repo: Path, parent: str
) -> None:
    (repo / ".gitignore").write_text(f"{parent}/\n", encoding="utf-8")
    _write(repo, f"{parent}/deep/clone/a", f"{parent}/deep/junk", f"{parent}/junk")
    subprocess.run(["git", "init", "--quiet"], cwd=repo / parent / "deep/clone", check=True)

    _clean(repo)

    assert _files(repo) == {f"{parent}/deep/clone/a"}


def test_a_worktree_whose_repository_is_gone_stays(repo: Path) -> None:
    (repo / ".gitignore").write_text("wts/\n", encoding="utf-8")
    _write(repo, "wts/a/work.py", "wts/junk")
    (repo / "wts/a/.git").write_text("gitdir: /nonexistent/x\n", encoding="utf-8")

    _clean(repo)

    assert _files(repo) == {"wts/a/work.py"}


@pytest.mark.parametrize("tracked", [True, False])
def test_clean_in_an_ignored_folder_removes_nothing_and_says_so(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, tracked: bool
) -> None:
    (repo / ".gitignore").write_text("gen/\n", encoding="utf-8")
    files = {"gen/api/main.py", "gen/api/data/dev.sqlite3", "gen/other/a.py"}
    _write(repo, *files)
    if tracked:
        subprocess.run(["git", "add", "--force", "gen/api/main.py"], cwd=repo, check=True)
    monkeypatch.chdir(repo / "gen" / "api")

    _clean(repo / "gen" / "api")

    assert _files(repo) == files
    assert "git ignores this whole folder" in strip_ansi(capsys.readouterr().out)


def test_a_folder_of_ignored_files_is_listed_once(
    repo: Path, capsys: pytest.CaptureFixture
) -> None:
    (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
    _write(repo, "logs/a.log", "logs/deep/b.log", "mixed/a.log", "mixed/keep.py")

    _clean(repo)

    assert _files(repo) == {"mixed/keep.py"}
    assert strip_ansi(capsys.readouterr().out).count("Removing") == 2


def test_clean_in_an_untracked_folder_of_ignored_files_keeps_what_clean_keeps(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / ".gitignore").write_text("*.log\n.env\nd/\n", encoding="utf-8")
    (repo / ".git/info/exclude").write_text("bakefile.py\n", encoding="utf-8")
    _write(repo, "w/bakefile.py", "w/.env", "w/a.log", "w/d/junk", "w/d/rep/work.py")
    subprocess.run(["git", "init", "--quiet"], cwd=repo / "w/d/rep", check=True)
    monkeypatch.chdir(repo / "w")

    _clean(repo / "w")

    assert _files(repo) == {"w/.env", "w/d/rep/work.py"}


OWN_ALLOW_LIST = "*\n!*.py\n!.gitignore\n"


@pytest.mark.parametrize(
    ("ignore_file", "patterns", "folder"),
    [
        (".gitignore", "*\n!*/\n!*.py\n!.gitignore\n", "."),
        (".gitignore", "w/*\n!w/bakefile.py\n", "w"),
        ("w/.gitignore", OWN_ALLOW_LIST, "w"),
        ("web [x]/.gitignore", OWN_ALLOW_LIST, "web [x]"),
    ],
)
def test_clean_works_where_an_allow_list_ignores_only_the_contents(
    repo: Path, monkeypatch: pytest.MonkeyPatch, ignore_file: str, patterns: str, folder: str
) -> None:
    _write(repo, f"{folder}/bakefile.py", f"{folder}/.env", f"{folder}/junk", ignore_file)
    (repo / ignore_file).write_text(patterns, encoding="utf-8")
    monkeypatch.chdir(repo / folder)

    _clean(repo / folder)

    left = {path.name for path in (repo / folder).iterdir()} - {".git", ".gitignore"}
    assert left == {"bakefile.py", ".env"}


def test_clean_works_at_the_root_of_a_repository_in_an_ignored_folder(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / ".gitignore").write_text("trees/\n", encoding="utf-8")
    _write(repo, "trees/w/main.py", "trees/w/a.log", "trees/w/.gitignore")
    (repo / "trees/w/.gitignore").write_text("*.log\n", encoding="utf-8")
    subprocess.run(["git", "init", "--quiet"], cwd=repo / "trees/w", check=True)
    monkeypatch.chdir(repo / "trees/w")

    _clean(repo / "trees/w")

    assert {path.name for path in (repo / "trees/w").iterdir()} == {".git", ".gitignore", "main.py"}
