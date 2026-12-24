import subprocess
import sys
from pathlib import Path

import pytest

from bake import context
from bakelib import BaseSpace, MetaBakebook

IGNORED = ".venv/\nnode_modules/\ntarget/\nbuild/\n.env*\n/untracked/\n"
SUB_FILES = {
    "services/api/.venv/bin/python",
    "services/web [x]/node_modules/pkg/index.js",
    "services/web [x]/.env.sit",
    "native/target/debug/app",
    "native/inner/node_modules/pkg.js",
    "untracked/bakefile.py",
}
ROOT_FILES = {"build/out", "services/build/out", ".env.sit", "node_modules/pkg.js"}


class RootSpace(BaseSpace, MetaBakebook):
    pass


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    (repo / ".gitignore").write_text(IGNORED, encoding="utf-8")
    bakefiles = {f"{sub}/bakefile.py" for sub in ("services/api", "services/web [x]", "native")}
    for path in SUB_FILES | ROOT_FILES | bakefiles | {".env"}:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("", encoding="utf-8")
    monkeypatch.chdir(repo)
    return repo


def left(repo: Path) -> set[str]:
    return {path for path in SUB_FILES | ROOT_FILES | {".env"} if (repo / path).exists()}


def root_bakebook() -> RootSpace:
    return RootSpace(sub_bakebooks=["services/*", "native", "untracked"])


def test_root_setup_dev_clean_step_keeps_the_sub_bakebooks(repo: Path) -> None:
    with context(chdir=repo):
        # the step alone: a real setup-dev upgrades this machine's tools
        root_bakebook()._get_setup_dev_steps()["clean"].run()

    assert left(repo) == SUB_FILES | {".env"}


def test_root_setup_dev_clean_step_keeps_a_sub_bakebook_in_an_ignored_parent_folder(
    repo: Path,
) -> None:
    (repo / ".gitignore").write_text("/vendor/\n/target/\n", encoding="utf-8")
    kept = {"vendor/api/bakefile.py", "vendor/api/src/app.py", "vendor/api/node_modules/pkg.js"}
    removed = {"vendor/cache/file", "vendor/notes.txt", "target/sub/bakefile.py"}
    for path in kept | removed:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("", encoding="utf-8")

    with context(chdir=repo):
        RootSpace(sub_bakebooks=["vendor/api", "target/sub"])._get_setup_dev_steps()["clean"].run()

    assert {path for path in kept | removed if (repo / path).exists()} == kept


def test_root_clean_keeps_the_sub_bakebooks(repo: Path) -> None:
    with context(chdir=repo):
        root_bakebook().clean()

    assert left(repo) == SUB_FILES | {".env"}


def test_a_sub_bakebook_still_cleans_its_own_folder(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = repo / "services" / "web [x]"
    monkeypatch.chdir(sub)

    with context(chdir=sub):
        BaseSpace().clean()

    assert left(repo) == (SUB_FILES | ROOT_FILES | {".env"}) - {
        "services/web [x]/node_modules/pkg/index.js",
        "services/web [x]/.env.sit",
    }


@pytest.mark.parametrize(
    ("stored", "declared"),
    [
        ("gen/api", "Gen/Api"),
        ("gen/cafe\u0301", "gen/caf\u00e9"),
        ("gen/cafe\u0301", "gen/*"),
    ],
)
def test_root_clean_keeps_a_sub_bakebook_declared_in_another_spelling(
    repo: Path, stored: str, declared: str
) -> None:
    (repo / ".gitignore").write_text("gen/\n.env*\n", encoding="utf-8")
    kept = {f"{stored}/bakefile.py", f"{stored}/.env.sit"}
    for path in kept | {"gen/junk"}:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("", encoding="utf-8")
    if "*" not in declared and not (repo / declared).exists():
        pytest.skip("this file system tells the two spellings apart")

    with context(chdir=repo):
        RootSpace(sub_bakebooks=[declared]).clean()

    assert {path for path in kept | {"gen/junk"} if (repo / path).exists()} == kept


@pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses these names")
@pytest.mark.parametrize("name", ["api ", "api  ", "a\nb", "a*b\\", "!api"])
def test_root_clean_keeps_a_sub_bakebook_whatever_its_name(repo: Path, name: str) -> None:
    (repo / ".gitignore").write_text("gen/\n", encoding="utf-8")
    kept = {f"gen/{name}/bakefile.py", f"gen/{name}/main.py"}
    for path in kept | {"gen/junk"}:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("", encoding="utf-8")

    with context(chdir=repo):
        RootSpace(sub_bakebooks=["gen/*"]).clean()

    assert {path for path in kept | {"gen/junk"} if (repo / path).exists()} == kept
