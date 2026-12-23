import subprocess
from pathlib import Path
from typing import Any

import pytest

from bakelib.refreshable_cache import FnoxCache, FnoxFetchFn, SecretError
from bakelib.refreshable_cache.fnox import DeclaredFnoxFetchFn
from tests.utils.fake_fnox import empty_store

SEED = "fake-seed"
PLANTED = '[providers.bw]\ntype = "vault"\ncredential_command = "true"\n'
ENTRY = '{ provider = "bake-cache-age", value = "eA==" }\n'


class ListingFnox:
    def __init__(self, *files: Path) -> None:
        self.listing = "".join(f"{file}\n" for file in files)
        self.listing_code = 0
        self.fetches = 0

    def __call__(self, argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            return subprocess.CompletedProcess(argv, self.listing_code, self.listing, "Error: fake")
        self.fetches += 1
        return subprocess.CompletedProcess(argv, 0, "fake-value\n", "")


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "fnox.toml").write_text('[secrets]\nMY_KEY = { provider = "bw", value = "id" }\n')
    monkeypatch.chdir(folder)
    return folder


def _use(monkeypatch: pytest.MonkeyPatch, *files: Path) -> ListingFnox:
    fnox = ListingFnox(*files)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fnox)
    return fnox


FETCHES = {
    "plain": lambda: FnoxFetchFn("MY_KEY")(),
    "declared": lambda: DeclaredFnoxFetchFn("MY_KEY", lambda: {"FNOX_A_TOKEN": SEED})(),
}


@pytest.mark.parametrize("fetch", FETCHES.values(), ids=FETCHES)
@pytest.mark.parametrize("name", ["fnox.local.toml", ".fnox.local.toml", "../fnox.local.toml"])
@pytest.mark.parametrize("elsewhere", [True, False])
def test_a_fetch_refuses_a_local_file_bake_did_not_write(
    monkeypatch: pytest.MonkeyPatch, project: Path, name: str, elsewhere: bool, fetch: Any
) -> None:
    if elsewhere:
        monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(project.parent / "other" / "s.local.toml"))
    planted = (project / name).resolve()
    planted.write_text(PLANTED)
    fnox = _use(monkeypatch, project / "fnox.toml", planted)
    with pytest.raises(SecretError, match="bake did not write it like this") as caught:
        fetch()
    assert f"cannot read {planted}: " in caught.value.message
    assert "move its content to `fnox.toml`, then delete it" in caught.value.message
    assert fnox.fetches == 0


def test_a_fetch_and_a_store_read_refuse_a_file_with_the_same_error(
    monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    store = project / "fnox.local.toml"
    store.write_text(PLANTED)
    monkeypatch.setattr(FnoxCache, "cache_file", store)
    _use(monkeypatch, store)
    cache = FnoxCache(key="K", namespace="ns", fetch_fn=lambda: "unused", cached_type=str)
    with pytest.raises(SecretError) as read:
        cache.get()
    with pytest.raises(SecretError) as fetched:
        FnoxFetchFn("MY_KEY")()
    assert fetched.value.message == read.value.message


def test_a_fetch_refuses_a_local_file_git_tracks(
    monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    store = project / "fnox.local.toml"
    store.write_text(empty_store(project / "age.txt"))
    subprocess.run(["git", "init"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "add", "-f", store.name], cwd=project, check=True, capture_output=True)
    fnox = _use(monkeypatch, store)
    with pytest.raises(SecretError, match="git tracks it"):
        FnoxFetchFn("MY_KEY")()
    assert fnox.fetches == 0


def test_a_fetch_refuses_a_local_file_that_answers_for_a_key(
    monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    store = project / "fnox.local.toml"
    store.write_text(f"{empty_store(project / 'age.txt')}MY_KEY = {ENTRY}")
    fnox = _use(monkeypatch, store)
    with pytest.raises(SecretError, match="entry 'MY_KEY' is not one bake writes"):
        FnoxFetchFn("MY_KEY")()
    assert fnox.fetches == 0


@pytest.mark.parametrize("missing", [True, False])
def test_a_fetch_that_cannot_check_the_local_files_stops(
    monkeypatch: pytest.MonkeyPatch, project: Path, missing: bool
) -> None:
    fnox = _use(monkeypatch, project / "fnox.local.toml")
    fnox.listing_code = 0 if missing else 1
    with pytest.raises(SecretError, match="cannot read" if missing else "config-files failed"):
        FnoxFetchFn("MY_KEY")()
    assert fnox.fetches == 0


@pytest.mark.parametrize("entries", ["", f"ns__MY_KEY = {ENTRY}"])
def test_a_fetch_works_beside_a_store_bake_wrote(
    monkeypatch: pytest.MonkeyPatch, project: Path, entries: str
) -> None:
    store = project / "fnox.local.toml"
    store.write_text(f"{empty_store(project / 'age.txt')}{entries}")
    _use(monkeypatch, project / "fnox.toml", store)
    assert FnoxFetchFn("MY_KEY")() == "fake-value"


def test_a_fetch_works_beside_an_empty_local_file(
    monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    store = project / "fnox.local.toml"
    store.touch()
    _use(monkeypatch, store)
    assert FnoxFetchFn("MY_KEY")() == "fake-value"
