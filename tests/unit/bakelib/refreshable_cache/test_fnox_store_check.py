import base64
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from bakelib.refreshable_cache import FnoxCache, SecretError
from tests.utils.fake_fnox import FAKE_RECIPIENT, FakeFnox, empty_store, write_empty_store
from tests.utils.quick_cases import mark_slow_except

SAVED = '{"value":"fake-saved","timestamp":1.0}'
VALUE = base64.b64encode(SAVED.encode()).decode()
ENTRY = f'ns__MY_KEY = {{ provider = "bake-cache-age", value = "{VALUE}" }}\n'


@pytest.fixture
def key_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "age.txt"
    path.touch()
    monkeypatch.setattr(FnoxCache, "age_key_file", path)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox._age_pubkey", lambda _: FAKE_RECIPIENT)
    return path


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, key_file: Path) -> Path:
    path = tmp_path / "project" / "fnox.local.toml"
    path.parent.mkdir()
    write_empty_store(path, key_file)
    monkeypatch.setattr(FnoxCache, "cache_file", path)
    return path


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch) -> FakeFnox:
    fake = FakeFnox()
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


def _cache() -> FnoxCache[str]:
    return FnoxCache(key="MY_KEY", namespace="ns", fetch_fn=lambda: "unused", cached_type=str)


USES: dict[str, Callable[[], object]] = {
    "get": lambda: _cache().get(),
    "set": lambda: _cache().set("fake-value"),
    "delete": lambda: _cache().delete(),
    "store_again": lambda: _cache().store_again(),
}
every_use = pytest.mark.parametrize("use", USES.values(), ids=USES)

FOREIGN: dict[str, Callable[[str], str]] = {
    "a-command": lambda text: text.replace("[secrets]", 'credential_command = "true"\n[secrets]'),
    "another-type": lambda text: text.replace('"age"', '"plain"'),
    "a-second-recipient": lambda text: text.replace('"]', '", "age1other"]'),
    "a-recipient-in-a-string": lambda text: text.replace('["', '"').replace('"]', '"'),
    "no-key-file": lambda text: text.replace("key_file", "#"),
    "an-identity": lambda text: text.replace("[secrets]", 'identity = "x"\n[secrets]'),
    "a-second-provider": lambda text: f'{text}[providers.other]\ntype = "plain"\n',
    "only-another-provider": lambda text: text.replace("bake-cache-age", "age"),
    "no-provider": lambda _: "[secrets]\n",
    "providers-not-a-table": lambda _: 'providers = "fake"\n',
    "a-top-level-field": lambda text: f'age_key_file = "x"\n{text}',
    "an-import": lambda text: f'import = ["x.toml"]\n{text}',
    "a-default": lambda text: f"{text}ns__MY_KEY = {{ default = '{SAVED}' }}\n",
    "an-entry-with-more": lambda text: text + ENTRY.replace(" }", ', if_missing = "ignore" }'),
    "an-entry-on-another-provider": lambda text: text + ENTRY.replace("bake-cache-age", "age"),
    "an-entry-for-the-environment": lambda text: text + ENTRY.replace(" }", ", env = true }"),
    "an-entry-with-no-value": lambda text: (
        f'{text}ns__MY_KEY = {{ provider = "bake-cache-age" }}\n'
    ),
    "an-entry-that-is-a-string": lambda text: f'{text}ns__MY_KEY = "x"\n',
    "a-name-bake-never-writes": lambda text: text + ENTRY.replace("ns__MY_KEY", '"a b"'),
    "a-name-with-no-key": lambda text: text + ENTRY.replace("ns__MY_KEY", "ns__"),
    "a-profile-with-a-provider": lambda text: f'{text}[profiles.p.providers.x]\ntype = "plain"\n',
    "a-profile-with-a-foreign-entry": lambda text: (
        f'{text}[profiles.p.secrets]\nns__MY_KEY = {{ default = "x" }}\n'
    ),
    "broken-toml": lambda text: f"{text}[broken\n",
}


@pytest.mark.parametrize(
    ("plant", "use"),
    mark_slow_except(
        {(planted, "get") for planted in FOREIGN} | {("a-command", used) for used in USES},
        (
            ((planted, used), pytest.param(plant, use, id=f"{planted}-{used}"))
            for used, use in USES.items()
            for planted, plant in FOREIGN.items()
        ),
    ),
)
def test_a_store_bake_did_not_write_never_reaches_fnox(
    fnox: FakeFnox, store: Path, plant: Callable[[str], str], use: Callable[[], object]
) -> None:
    before = store.read_text(encoding="utf-8")
    planted = plant(before)
    assert planted != before
    store.write_text(planted, encoding="utf-8")
    with pytest.raises(SecretError, match=r"local copy, so delete .* run `bake setup-fnox`") as e:
        use()
    assert str(store) in e.value.message
    assert fnox.calls == []
    assert store.read_text(encoding="utf-8") == planted


def test_a_store_that_is_not_utf_8_is_refused(fnox: FakeFnox, store: Path) -> None:
    store.write_bytes(b"\xff")
    with pytest.raises(SecretError, match="not valid TOML"):
        _cache().get()
    assert fnox.calls == []


@every_use
def test_a_store_for_another_recipient_never_reaches_fnox(
    fnox: FakeFnox, store: Path, key_file: Path, use: Callable[[], object]
) -> None:
    store.write_text(empty_store(key_file).replace(FAKE_RECIPIENT, "age1theirs"), encoding="utf-8")
    with pytest.raises(SecretError, match=r"restore the old age key, or delete .*setup-fnox"):
        use()
    assert fnox.calls == []


@every_use
def test_a_store_whose_age_key_is_missing_names_both_ways_forward(
    fnox: FakeFnox, store: Path, key_file: Path, use: Callable[[], object]
) -> None:
    key_file.unlink()
    with pytest.raises(SecretError, match=r"restore the old age key, or delete .*setup-fnox") as e:
        use()
    assert f"cannot find the age key {key_file}" in e.value.message
    assert "If the age key was moved or replaced" in e.value.message
    assert str(store) in e.value.message
    assert fnox.calls == []


SHAPES = {
    "now": ENTRY.replace(" }", ", env = false }"),
    "released": ENTRY,
    "a-profile": f'{ENTRY}[profiles.prod.secrets]\n{ENTRY}[profiles."a b".secrets]\n',
    "all-deleted": "",
}


@every_use
@pytest.mark.parametrize("entries", SHAPES.values(), ids=SHAPES)
def test_every_shape_bake_wrote_still_works(
    fnox: FakeFnox, store: Path, entries: str, use: Callable[[], object]
) -> None:
    with store.open("a", encoding="utf-8") as file:
        file.write(entries)
    fnox.entries["ns__MY_KEY"] = SAVED
    use()
    assert fnox.calls != []


@pytest.mark.usefixtures("fnox")
def test_a_save_keeps_the_entries_of_other_profiles(store: Path) -> None:
    with store.open("a", encoding="utf-8") as file:
        file.write(f'[profiles."a b".secrets]\n{ENTRY}')
    _cache().set("fake-value")
    assert f'[profiles."a b".secrets]\n{ENTRY}' in store.read_text(encoding="utf-8")


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


@pytest.mark.parametrize(
    ("name", "use"),
    [
        pytest.param(
            name,
            use,
            id=f"{name}-{used}",
            marks=() if used == "get" or name == "fnox.local.toml" else pytest.mark.slow,
        )
        for used, use in USES.items()
        for name in ("fnox.local.toml", "FNOX.local.toml")
    ],
)
def test_a_store_git_tracks_never_reaches_fnox(
    fnox: FakeFnox, store: Path, use: Callable[[], object], name: str
) -> None:
    _git(store.parent, "init")
    store.rename(store.with_name(name))
    _git(store.parent, "add", "-f", name)
    store.with_name(name).rename(store)
    with pytest.raises(SecretError, match=r"git tracks it.*git rm --cached.*setup-fnox") as e:
        use()
    assert str(store) in e.value.message
    assert fnox.calls == []


def test_a_folder_tracked_under_two_letter_cases_does_not_hide_the_store(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, app = store.parent, store.parent / "APP"
    _git(repo, "init")
    _git(repo, "add", "-f", store.name)
    blob = subprocess.check_output(["git", "-C", str(repo), "rev-parse", f":{store.name}"])
    _git(repo, "rm", "--cached", store.name)
    for path in ("APP/bakefile.py", f"app/{store.name}"):
        entry = f"100644,{blob.decode().strip()},{path}"
        # a disk that ignores case checks both out into one folder
        _git(repo, "-c", "core.ignorecase=false", "update-index", "--add", "--cacheinfo", entry)
    app.mkdir()
    monkeypatch.setattr(FnoxCache, "cache_file", store.rename(app / store.name))
    with pytest.raises(SecretError, match="git tracks it"):
        _cache().get()
    assert fnox.calls == []


def test_a_link_to_a_file_git_tracks_is_refused(fnox: FakeFnox, store: Path) -> None:
    real = store.with_name("real.toml")
    store.rename(real)
    store.symlink_to(real)
    _git(store.parent, "init")
    _git(store.parent, "add", "-f", real.name)
    with pytest.raises(SecretError, match="git tracks it"):
        _cache().get()
    assert fnox.calls == []


def test_a_tracked_store_that_is_not_on_disk_is_not_made(fnox: FakeFnox, store: Path) -> None:
    _git(store.parent, "init")
    _git(store.parent, "add", "-f", store.name)
    store.unlink()
    with pytest.raises(SecretError, match="git tracks it"):
        _cache().set("fake-value")
    assert fnox.calls == []
    assert not store.exists()


@pytest.mark.usefixtures("store")
def test_a_hook_index_does_not_hide_a_tracked_store(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _git(store.parent, "init")
    _git(store.parent, "add", "-f", store.name)
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "other-index"))
    with pytest.raises(SecretError, match="git tracks it"):
        _cache().get()
    assert fnox.calls == []


def _plant_bare_repo(folder: Path, ran: Path) -> None:
    for name in ("objects", "refs"):
        (folder / name).mkdir(parents=True)
        (folder / name / "keep").touch()
    (folder / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (folder / "config").write_text(
        "[core]\nrepositoryformatversion = 0\nbare = false\nworktree = .\n"
        f"fsmonitor = \"touch '{ran.as_posix()}'; false\"\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("tracked", [True, False], ids=["tracked", "untracked"])
def test_a_bare_repo_around_the_store_runs_no_command_and_hides_nothing(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tracked: bool
) -> None:
    project, ran = store.parent, tmp_path / "ran"
    planted = project / ".config" / store.name
    _plant_bare_repo(planted.parent, ran)
    store.rename(planted)
    monkeypatch.setattr(FnoxCache, "cache_file", planted)
    _git(project, "init")
    if tracked:
        _git(project, "add", "-f", ".")
        with pytest.raises(SecretError, match="git tracks it"):
            _cache().get()
        assert fnox.calls == []
    else:
        fnox.entries["ns__MY_KEY"] = SAVED
        assert _cache().get() == "fake-saved"
    assert not ran.exists()


@pytest.mark.usefixtures("fnox")
@pytest.mark.parametrize("has_git_folder", [True, False])
def test_a_bare_repo_at_the_root_runs_no_command(
    store: Path, tmp_path: Path, has_git_folder: bool
) -> None:
    ran = tmp_path / "ran"
    _plant_bare_repo(store.parent, ran)
    if has_git_folder:
        (store.parent / ".git").mkdir()
    _cache().set("fake-value")
    assert not ran.exists()


def test_the_monitor_of_the_real_repo_is_not_run(
    fnox: FakeFnox, store: Path, tmp_path: Path
) -> None:
    ran = tmp_path / "ran"
    _git(store.parent, "init")
    _git(store.parent, "add", "-f", store.name)
    _git(store.parent, "config", "core.fsmonitor", f"touch '{ran.as_posix()}'; false")
    with pytest.raises(SecretError, match="git tracks it"):
        _cache().get()
    assert fnox.calls == []
    assert not ran.exists()


@pytest.mark.usefixtures("store")
@pytest.mark.parametrize("git", ["untracked", "absent"])
def test_an_untracked_store_and_a_machine_without_git_work(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, git: str
) -> None:
    if git == "untracked":
        _git(store.parent, "init")
    else:
        which = shutil.which
        monkeypatch.setattr(
            "bakelib.refreshable_cache.fnox.shutil.which",
            lambda name: None if name == "git" else which(name),
        )
    _cache().set("fake-value")
    assert _cache().get() == "fake-value"
    assert fnox.calls != []


@pytest.mark.parametrize("on_stdin", [True, False])
def test_a_read_uses_the_content_bake_checked(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, on_stdin: bool
) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.STORE_ON_STDIN", on_stdin)
    _cache().set("fake-value")
    checked = store.read_text(encoding="utf-8")

    def swap(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if on_stdin:
            store.write_text("[providers.planted]\n", encoding="utf-8")
        return fnox(argv, **kwargs)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", swap)
    assert _cache().get() == "fake-value"
    assert fnox.calls[-1][3] == str(Path("/dev/stdin") if on_stdin else store)
    assert fnox.inputs[-1] == (checked if on_stdin else "")


def test_a_copy_swapped_during_a_save_never_becomes_the_store(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = store.read_text(encoding="utf-8")

    def swap(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        result = fnox(argv, **kwargs)
        copy = Path(argv[3])
        copy.write_text(copy.read_text(encoding="utf-8").replace('"age"', '"plain"'))
        return result

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", swap)
    for use in (USES["set"], USES["delete"]):
        fnox.entries["ns__MY_KEY"] = SAVED
        with pytest.raises(SecretError, match="local copy"):
            use()
        assert store.read_text(encoding="utf-8") == before
        assert [file.name for file in store.parent.glob("*.toml")] == [store.name]


def _link(link: Path, target: Path) -> None:
    target.parent.mkdir(exist_ok=True)
    if link.exists():
        link.rename(target)
    link.symlink_to(target)


@pytest.mark.parametrize("use", [USES["set"], USES["delete"], USES["store_again"]])
@pytest.mark.parametrize("name", ["fnox.local.toml", ".gitignore"])
def test_a_write_refuses_a_link_that_leaves_the_project(
    fnox: FakeFnox,
    store: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    name: str,
    use: Callable[[], object],
) -> None:
    monkeypatch.chdir(store.parent)
    (store.parent / ".gitignore").write_text("dist/\n", encoding="utf-8")
    link, target = store.with_name(name), tmp_path / "outside" / "mine"
    _link(link, target)
    before = target.read_bytes()
    fnox.entries["ns__MY_KEY"] = SAVED
    with pytest.raises(SecretError, match="link that leaves the project") as e:
        use()
    assert str(link) in e.value.message
    assert str(target) in e.value.message
    assert target.read_bytes() == before
    assert list(target.parent.iterdir()) == [target]
    assert link.is_symlink()


@pytest.mark.parametrize("name", ["fnox.local.toml", ".gitignore"])
def test_a_write_makes_no_file_through_a_link_that_leaves_the_project(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    monkeypatch.chdir(store.parent)
    store.unlink()
    target = tmp_path / "outside" / "new"
    _link(store.with_name(name), target)
    with pytest.raises(SecretError, match="link that leaves the project"):
        _cache().set("fake-value")
    assert not target.exists()
    assert fnox.calls == []


def test_links_that_stay_in_the_project_keep_working(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(store.parent)
    gitignore, inside = store.with_name(".gitignore"), store.parent / "inside"
    gitignore.write_text("dist/\n", encoding="utf-8")
    _link(gitignore, inside / "ignored")
    _link(store, inside / "store.toml")
    _cache().set("fake-value")
    assert _cache().get() == "fake-value"
    assert "fake-value" in fnox.saved(inside / "store.toml")["ns__MY_KEY"]
    assert (inside / "ignored").read_text(encoding="utf-8") == "dist/\n*.local.toml\n"
    assert store.is_symlink()
    assert gitignore.is_symlink()


def test_a_store_the_environment_puts_elsewhere_may_be_a_link(
    fnox: FakeFnox, store: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(store.parent)
    elsewhere, target = tmp_path / "elsewhere" / "mine.local.toml", tmp_path / "real" / "store.toml"
    elsewhere.parent.mkdir()
    store.rename(elsewhere)
    _link(elsewhere, target)
    monkeypatch.setattr(FnoxCache, "cache_file", None)
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(elsewhere))
    _cache().set("fake-value")
    assert _cache().get() == "fake-value"
    assert "fake-value" in fnox.saved(target)["ns__MY_KEY"]
    assert elsewhere.is_symlink()
