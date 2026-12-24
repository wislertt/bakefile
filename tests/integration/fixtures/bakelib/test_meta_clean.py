import subprocess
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
