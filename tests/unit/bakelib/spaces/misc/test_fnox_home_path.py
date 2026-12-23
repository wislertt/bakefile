from pathlib import Path

import pytest
from typer.testing import CliRunner

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import FnoxSpace
from bakelib.refreshable_cache import FnoxCache, MemoryCache, SecretError
from tests.utils.fake_fnox import FakeFnox

HOME_KEY = "~/.config/fnox/mine.txt"


class Book(FnoxSpace):
    fnox_secrets = ("API_KEY",)


class HomeKeyBook(Book):
    fnox_age_key_file: Path | None = Path(HOME_KEY)


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.setenv("BAKE_FNOX_CACHE_FILE", str(folder / "fnox.local.toml"))
    monkeypatch.setattr(
        "bakelib.refreshable_cache.fnox.run", FakeFnox(remote={"API_KEY": "fake-api"})
    )
    return folder


def _bake(book: type[Book], project: Path, *args: str, stdin: str = "") -> str:
    MemoryCache._storage.clear()
    with context(chdir=project, dry_run=False) as ctx:
        result = CliRunner().invoke(book()._app, args, input=stdin, obj=ctx.obj)
    assert result.exit_code == 0, result.output
    return strip_ansi(result.output)


@pytest.mark.parametrize("source", ["environment", "class"])
def test_a_key_file_under_the_home_sign_works_in_every_command(
    monkeypatch: pytest.MonkeyPatch, isolate_home: Path, project: Path, source: str
) -> None:
    book = HomeKeyBook if source == "class" else Book
    if source == "environment":
        monkeypatch.setenv("FNOX_AGE_KEY_FILE", HOME_KEY)
    key_file, store = isolate_home / ".config" / "fnox" / "mine.txt", project / "fnox.local.toml"

    _bake(book, project, "setup-fnox")
    assert key_file.exists()
    assert not (project / "~").exists()

    _bake(book, project, "secret", "set", "API_KEY", stdin="fake-mine\n")
    assert f'key_file = "{key_file.as_posix()}"' in store.read_text(encoding="utf-8")
    assert "fake-mine" in _bake(book, project, "secret", "get", "API_KEY")
    assert "API_KEY (fetched): cached" in _bake(book, project, "secret", "list")
    _bake(book, project, "secret", "del", "API_KEY")
    assert "API_KEY (fetched): not cached" in _bake(book, project, "secret", "list")


def test_a_store_that_names_its_key_file_under_the_home_sign_still_works(
    isolate_home: Path, project: Path
) -> None:
    store = project / "fnox.local.toml"
    _bake(HomeKeyBook, project, "setup-fnox")
    _bake(HomeKeyBook, project, "secret", "set", "API_KEY", stdin="fake-mine\n")
    key_file = (isolate_home / ".config" / "fnox" / "mine.txt").as_posix()
    text = store.read_text(encoding="utf-8")
    store.write_text(text.replace(key_file, HOME_KEY), encoding="utf-8")
    assert HOME_KEY in store.read_text(encoding="utf-8")

    assert "fake-mine" in _bake(HomeKeyBook, project, "secret", "get", "API_KEY")
    _bake(HomeKeyBook, project, "secret", "set", "API_KEY", stdin="fake-next\n")
    assert "fake-next" in _bake(HomeKeyBook, project, "secret", "get", "API_KEY")


def test_a_store_that_names_the_home_of_an_unknown_user_is_refused(
    monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    _bake(HomeKeyBook, project, "setup-fnox")
    _bake(HomeKeyBook, project, "secret", "set", "API_KEY", stdin="fake-mine\n")
    store = project / "fnox.local.toml"
    lines = store.read_text(encoding="utf-8").splitlines(keepends=True)
    unknown = 'key_file = "~no-such-user/age.txt"\n'
    store.write_text(
        "".join(unknown if line.startswith("key_file") else line for line in lines),
        encoding="utf-8",
    )
    monkeypatch.setattr(FnoxCache, "age_key_file", Path(HOME_KEY))
    cache = FnoxCache[str](key="API_KEY", fetch_fn=lambda: "unused", cached_type=str)
    with pytest.raises(SecretError, match=r"~no-such-user/age\.txt, but the age key is now"):
        cache.get()
