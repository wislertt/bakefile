import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from tests.utils.startup_trace import installed_command

KEY = "DEMO_TOKEN"
SEED = "FNOX_DEMO_SEED"
DEFAULT_VALUE = "fake-default-value"
CI_VALUE = "fake-ci-value"
REPO_ROOT = Path(__file__).parents[4]

BAKEFILE = f"""
from bakelib import FnoxSpace


class DemoBakebook(FnoxSpace):
    fnox_secrets = ("{KEY}",)
    fnox_seed_secrets = {{"{SEED}": "demo seed"}}


bakebook = DemoBakebook()
"""


def _real_tool(name: str) -> Path:
    # a mise shim does not resolve under a scratch HOME
    mise = shutil.which("mise")
    assert mise is not None, "mise is not on PATH"
    found = subprocess.run(
        [mise, "which", name], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    assert found.returncode == 0, found.stderr
    return Path(found.stdout.strip())


@dataclass(frozen=True)
class FnoxProject:
    folder: Path
    env: dict[str, str]

    @property
    def cache_file(self) -> Path:
        return self.folder / "fnox.local.toml"

    @property
    def key_file(self) -> Path:
        return Path(self.env["HOME"]) / ".config" / "fnox" / "age.txt"

    def run(self, *cmd: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            cmd,
            cwd=self.folder,
            env={**self.env, **env},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    def bake(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run(str(installed_command("bake")), *args, **env)

    def bake_ok(self, *args: str, **env: str) -> str:
        result = self.bake(*args, **env)
        assert result.returncode == 0, result.stderr
        return strip_ansi(result.stdout).strip()

    def get_secret(self, *flags: str, **env: str) -> subprocess.CompletedProcess[str]:
        result = self.bake(*flags, "secret", "get", KEY, **env)
        assert result.returncode == 0, result.stderr
        return result

    def make_age_key(self, key_file: Path) -> str:
        key_file.unlink(missing_ok=True)
        keygen = self.run("age-keygen", "-pq=false", "-o", str(key_file))
        assert keygen.returncode == 0, keygen.stderr
        return self.run("age-keygen", "-y", str(key_file)).stdout.strip()


@pytest.fixture
def fnox_project(tmp_path: Path, isolate_virtual_env: None) -> FnoxProject:
    _ = isolate_virtual_env
    fnox, age_keygen = _real_tool("fnox"), _real_tool("age-keygen")
    home, folder = tmp_path / "home", tmp_path / "project"
    (home / ".config" / "fnox").mkdir(parents=True)
    folder.mkdir()
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("FNOX_", "BWS_", "BAKE_FNOX_")) and name != KEY
    }
    project = FnoxProject(
        folder,
        {
            **inherited,
            "HOME": str(home),
            "USERPROFILE": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "PATH": os.pathsep.join([str(fnox.parent), str(age_keygen.parent), os.environ["PATH"]]),
            "PYTHONIOENCODING": "utf-8",
        },
    )
    project.make_age_key(project.key_file)
    # the stand-in for the remote has its own key, so replacing bake's leaves it readable
    remote_key = home / "remote-age.txt"
    recipient = project.make_age_key(remote_key)
    (folder / "bakefile.py").write_text(BAKEFILE)
    (folder / "fnox.toml").write_text(
        f'[providers.age]\ntype = "age"\nkey_file = "{remote_key.as_posix()}"\n'
        f'recipients = ["{recipient}"]\n'
    )
    for profile, value in (("default", DEFAULT_VALUE), ("ci", CI_VALUE)):
        stored = project.run(
            str(fnox), "--no-daemon", "-P", profile, "set", KEY, value, "--provider", "age"
        )
        assert stored.returncode == 0, stored.stderr
    assert "fake-" not in (folder / "fnox.toml").read_text()
    return project


@pytest.mark.parametrize(
    ("env", "expected"),
    [({}, DEFAULT_VALUE), ({"FNOX_PROFILE": "ci"}, CI_VALUE)],
    ids=["default", "ci"],
)
def test_secret_get_prints_the_value_of_the_active_profile(
    fnox_project: FnoxProject, env: dict[str, str], expected: str
) -> None:
    result = fnox_project.get_secret("-vv", **env)

    assert strip_ansi(result.stdout).strip() == expected
    assert "fake-" not in result.stderr


def test_secret_get_debug_log_never_shows_the_value(fnox_project: FnoxProject) -> None:
    for source in ("Cache miss", "Cache hit"):
        result = fnox_project.get_secret("-vvv")
        log = strip_ansi(result.stderr)

        assert strip_ansi(result.stdout).strip() == DEFAULT_VALUE
        assert f"{source} for key '{KEY}'" in log
        assert "fake-" not in log


DEFAULT_PROFILES = {
    "unset": {},
    "empty": {"FNOX_PROFILE": ""},
    "default": {"FNOX_PROFILE": "default"},
}
CI = {"FNOX_PROFILE": "ci"}


def _error(result: subprocess.CompletedProcess[str]) -> str:
    output = strip_ansi(result.stdout + result.stderr)
    assert result.returncode == 1, output
    assert "fake-" not in output
    assert f"'{KEY}' set" not in output
    assert f"{SEED}: cached" not in output
    # the console wraps long paths
    return "".join(output.split())


def test_a_value_and_a_seed_saved_in_a_profile_are_read_by_the_next_process(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved", **CI)
    fnox_project.bake_ok("setup-fnox", **CI, **{SEED: "fake-seed"})

    assert fnox_project.bake_ok("secret", "get", KEY, **CI) == "fake-saved"
    assert fnox_project.bake_ok("secret", "get", SEED, **CI) == "fake-seed"


@pytest.mark.parametrize(
    ("owner", "other", "others_value"),
    [(CI, {}, DEFAULT_VALUE), ({}, CI, CI_VALUE)],
    ids=["ci", "default"],
)
def test_a_value_of_one_profile_is_not_returned_or_deleted_in_another(
    fnox_project: FnoxProject, owner: dict[str, str], other: dict[str, str], others_value: str
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved", **owner)
    fnox_project.bake_ok("setup-fnox", **owner, **{SEED: "fake-seed"})

    fnox_project.bake_ok("secret", "del", KEY, **other)
    assert fnox_project.bake_ok("secret", "get", KEY, **other) == others_value
    fnox_project.bake_ok("secret", "del", KEY, **other)
    assert f"'{SEED}'notset" in _error(fnox_project.bake("secret", "get", SEED, **other))

    assert fnox_project.bake_ok("secret", "get", KEY, **owner) == "fake-saved"
    assert fnox_project.bake_ok("secret", "get", SEED, **owner) == "fake-seed"


@pytest.mark.parametrize(
    ("writer", "reader"), [("unset", "empty"), ("empty", "default"), ("default", "unset")]
)
def test_unset_empty_and_default_profiles_share_one_table(
    fnox_project: FnoxProject, writer: str, reader: str
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved", **DEFAULT_PROFILES[writer])
    assert fnox_project.bake_ok("secret", "get", KEY, **DEFAULT_PROFILES[reader]) == "fake-saved"

    fnox_project.bake_ok("secret", "del", KEY, **DEFAULT_PROFILES[reader])
    assert fnox_project.bake_ok("secret", "get", KEY, **DEFAULT_PROFILES[writer]) == DEFAULT_VALUE


def _lose_the_age_key(project: FnoxProject) -> dict[str, str]:
    project.key_file.unlink()
    return {}


def _replace_the_age_key(project: FnoxProject) -> dict[str, str]:
    project.make_age_key(project.key_file)
    return {}


def _make_the_file_read_only(project: FnoxProject) -> dict[str, str]:
    project.cache_file.chmod(0o400)
    return {}


def _break_the_toml(project: FnoxProject) -> dict[str, str]:
    with project.cache_file.open("a", encoding="utf-8") as file:
        file.write("[broken\n")
    return {}


def _take_fnox_off_path(_project: FnoxProject) -> dict[str, str]:
    age_keygen = _real_tool("age-keygen")
    return {"PATH": os.pathsep.join([str(age_keygen.parent), os.defpath])}


BROKEN_STORES = {
    "no-age-key": (_lose_the_age_key, "fnox::encryption::age::"),
    "replaced-age-key": (_replace_the_age_key, "fnox::encryption::age::"),
    "read-only-file": (_make_the_file_read_only, "fnox::config::write_failed"),
    "broken-toml": (_break_the_toml, "fnox::config::invalid_toml"),
    "no-fnox": (_take_fnox_off_path, "fnoxnotfound"),
}


@pytest.mark.parametrize(
    "args", [("secret", "set", KEY, "fake-new"), ("setup-fnox",)], ids=["set", "setup-fnox"]
)
@pytest.mark.parametrize(("damage", "cause"), BROKEN_STORES.values(), ids=BROKEN_STORES)
def test_a_save_the_store_did_not_take_exits_1(
    fnox_project: FnoxProject,
    damage: Callable[[FnoxProject], dict[str, str]],
    cause: str,
    args: tuple[str, ...],
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    env = damage(fnox_project)

    assert cause in _error(fnox_project.bake(*args, **{SEED: "fake-seed"}, **env))


def test_set_with_no_age_key_and_no_cache_file_exits_1(fnox_project: FnoxProject) -> None:
    fnox_project.key_file.unlink()

    assert "agekeynotfound" in _error(fnox_project.bake("secret", "set", KEY, "fake-new"))


def test_the_second_way_out_of_a_replaced_age_key_ends_in_a_working_get(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("setup-fnox", **{SEED: "fake-seed"})
    fnox_project.make_age_key(fnox_project.key_file)

    error = _error(fnox_project.bake("secret", "get", SEED))
    assert "restoretheoldagekey" in error
    assert f"ordelete{fnox_project.cache_file}andrun`bakesetup-fnox`" in error

    fnox_project.cache_file.unlink()
    fnox_project.bake_ok("setup-fnox", **{SEED: "fake-new-seed"})
    assert fnox_project.bake_ok("secret", "get", SEED) == "fake-new-seed"
    for source in ("Cache miss", "Cache hit"):
        result = fnox_project.get_secret("-vvv")
        assert strip_ansi(result.stdout).strip() == DEFAULT_VALUE
        assert f"{source} for key '{KEY}'" in strip_ansi(result.stderr)


@pytest.fixture(params=["", "1"], ids=["plain", "hyperlink"])
def printed_project(request: pytest.FixtureRequest, fnox_project: FnoxProject) -> FnoxProject:
    env = {name: value for name, value in fnox_project.env.items() if name != "FORCE_HYPERLINK"}
    if request.param:
        env["FORCE_HYPERLINK"] = request.param
    return FnoxProject(fnox_project.folder, env)


def _list(project: FnoxProject, **env: str) -> list[str]:
    result = project.bake("secret", "list", **env)
    assert result.returncode == 0, result.stderr
    assert "fake-" not in result.stdout + result.stderr
    assert "cannot be read" not in result.stdout + result.stderr
    return [line.strip() for line in strip_ansi(result.stdout).splitlines()[1:]]


NOTHING_STORED = [f"{KEY} (fetched): not cached", f"{SEED} (typed): not set"]


def test_no_command_takes_a_missing_entry_for_an_unreadable_store(
    printed_project: FnoxProject,
) -> None:
    printed_project.bake_ok("secret", "set", KEY, "fake-saved")
    printed_project.bake_ok("secret", "del", KEY)
    assert printed_project.cache_file.exists()

    assert _list(printed_project) == NOTHING_STORED
    printed_project.bake_ok("secret", "del", KEY)
    got = printed_project.get_secret()
    assert (got.stdout.strip(), got.stderr) == (DEFAULT_VALUE, "")

    printed_project.bake_ok("secret", "del", KEY)
    refreshed = printed_project.bake("secret", "refresh", KEY)
    assert refreshed.returncode == 0, refreshed.stderr
    assert "cannot" not in refreshed.stdout + refreshed.stderr
    assert _list(printed_project)[0] == f"{KEY} (fetched): cached"


@pytest.mark.parametrize("noise", [{"NO_GRAPHICS": "1"}, {"RUST_LOG": "debug"}, {"COLUMNS": "20"}])
def test_a_missing_entry_is_recognised_however_fnox_prints_it(
    fnox_project: FnoxProject, noise: dict[str, str]
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    fnox_project.bake_ok("secret", "del", KEY)

    fnox_project.bake_ok("secret", "del", KEY, **noise)
    assert _list(fnox_project, **noise) == NOTHING_STORED


@pytest.mark.parametrize(("owner", "other"), [(CI, {}), ({}, CI)], ids=["ci", "default"])
def test_list_shows_only_the_active_profile(
    printed_project: FnoxProject, owner: dict[str, str], other: dict[str, str]
) -> None:
    printed_project.bake_ok("secret", "set", KEY, "fake-saved", **owner)
    printed_project.bake_ok("setup-fnox", **owner, **{SEED: "fake-seed"})

    assert _list(printed_project, **other) == NOTHING_STORED
    assert _list(printed_project, **owner) == [
        f"{KEY} (fetched): cached",
        f"{SEED} (typed): stored, not tested",
    ]


def test_get_warns_once_when_the_read_failed_and_the_save_worked(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    _write_a_foreign_entry(fnox_project, KEY)

    result = fnox_project.get_secret()

    assert result.stdout.strip() == DEFAULT_VALUE
    assert "".join(strip_ansi(result.stderr).split()).count("notinbake'sformat") == 1
    assert "fake-" not in result.stderr
    healed = fnox_project.get_secret()
    assert (healed.stdout.strip(), healed.stderr) == (DEFAULT_VALUE, "")


UNREADABLE = {name: broken for name, broken in BROKEN_STORES.items() if name != "read-only-file"}


@pytest.mark.parametrize(("damage", "cause"), UNREADABLE.values(), ids=UNREADABLE)
def test_every_reading_command_gives_the_cause_of_an_unreadable_store(
    fnox_project: FnoxProject, damage: Callable[[FnoxProject], dict[str, str]], cause: str
) -> None:
    fnox_project.bake_ok("setup-fnox", **{SEED: "fake-seed"})
    env = damage(fnox_project)

    for args in (("list",), ("get", SEED), ("refresh", SEED), ("refresh", KEY), ("refresh",)):
        error = _error(fnox_project.bake("secret", *args, **env))
        assert cause in error, args
        assert str(fnox_project.cache_file) in error, args
        assert "notset" not in error, args


REFUSED_DELETES = {
    name: BROKEN_STORES[name] for name in ("read-only-file", "broken-toml", "no-fnox")
}


@pytest.mark.parametrize(("damage", "cause"), REFUSED_DELETES.values(), ids=REFUSED_DELETES)
def test_a_delete_the_store_refused_exits_1(
    fnox_project: FnoxProject, damage: Callable[[FnoxProject], dict[str, str]], cause: str
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    env = damage(fnox_project)

    for args in ((KEY,), ()):
        assert cause in _error(fnox_project.bake("secret", "del", *args, **env)), args


def _write_a_foreign_entry(project: FnoxProject, key: str) -> None:
    stored = project.run(
        *("fnox", "--no-daemon", "-c", str(project.cache_file)),
        *("set", f"bakebook__{key}", "fake-foreign", "--provider", "bake-cache-age"),
    )
    assert stored.returncode == 0, stored.stderr


LOST_KEYS = {name: BROKEN_STORES[name][0] for name in ("no-age-key", "replaced-age-key")}


@pytest.mark.parametrize("damage", LOST_KEYS.values(), ids=LOST_KEYS)
def test_a_lost_age_key_never_costs_the_stored_value(
    fnox_project: FnoxProject, damage: Callable[[FnoxProject], dict[str, str]]
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    old_key, stored = fnox_project.key_file.read_bytes(), fnox_project.cache_file.read_bytes()
    damage(fnox_project)

    for args in (("set", KEY, "fake-new"), ("refresh", KEY)):
        assert "restoretheoldagekey" in _error(fnox_project.bake("secret", *args)), args
    result = fnox_project.get_secret()
    assert result.stdout.strip() == DEFAULT_VALUE
    assert strip_ansi(result.stderr).count("fnox::encryption::age::") == 1

    assert fnox_project.cache_file.read_bytes() == stored
    fnox_project.key_file.write_bytes(old_key)
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-saved"


@pytest.mark.parametrize("damage", LOST_KEYS.values(), ids=LOST_KEYS)
def test_a_refused_save_of_a_new_key_leaves_the_store_as_it_was(
    fnox_project: FnoxProject, damage: Callable[[FnoxProject], dict[str, str]]
) -> None:
    fnox_project.bake_ok("secret", "set", SEED, "fake-seed")
    old_key, stored = fnox_project.key_file.read_bytes(), fnox_project.cache_file.read_bytes()
    files = sorted(fnox_project.folder.iterdir())
    damage(fnox_project)

    assert "restoretheoldagekey" in _error(fnox_project.bake("secret", "set", KEY, "fake-new"))

    assert fnox_project.cache_file.read_bytes() == stored
    assert sorted(fnox_project.folder.iterdir()) == files
    fnox_project.key_file.write_bytes(old_key)
    assert fnox_project.bake_ok("secret", "get", KEY) == DEFAULT_VALUE


def _damage_the_entry(project: FnoxProject, key: str) -> None:
    lines = project.cache_file.read_text().splitlines(keepends=True)
    damaged = [
        line.replace('value = "', 'value = "zz', 1) if line.startswith(f"bakebook__{key}") else line
        for line in lines
    ]
    assert damaged != lines
    project.cache_file.write_text("".join(damaged))


@pytest.mark.parametrize("args", [("set", KEY, "fake-new"), ("refresh", KEY)], ids=lambda a: a[0])
def test_a_save_repairs_a_damaged_entry(fnox_project: FnoxProject, args: tuple[str, ...]) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    fnox_project.bake_ok("secret", "set", SEED, "fake-seed")
    _damage_the_entry(fnox_project, KEY)
    advice = _error(fnox_project.bake("secret", "list"))
    assert "bakesecretsetKEY" in advice
    assert "bakesecretrefreshKEY" in advice

    fnox_project.bake_ok("secret", *args)

    expected = "fake-new" if args[0] == "set" else DEFAULT_VALUE
    assert fnox_project.bake_ok("secret", "get", KEY) == expected
    assert fnox_project.bake_ok("secret", "get", SEED) == "fake-seed"


def test_deleting_a_damaged_entry_makes_the_store_readable_again(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    fnox_project.bake_ok("secret", "set", SEED, "fake-seed")
    _damage_the_entry(fnox_project, KEY)
    assert "bakesecretdelKEY" in _error(fnox_project.bake("secret", "list"))

    fnox_project.bake_ok("secret", "del", KEY)

    fnox_project.bake_ok("secret", "list")
    assert fnox_project.bake_ok("secret", "get", SEED) == "fake-seed"


SAVES_MANY = """
from bake import command
from bakelib import FnoxSpace
from bakelib.refreshable_cache import NullFetchFn

NAMES = [f"{writer}_{n}" for writer in ("A", "B") for n in range(8)]


class DemoBakebook(FnoxSpace):
    def get_secret_fetch_fns(self):
        return tuple(NullFetchFn[str | None](name) for name in NAMES)

    @command()
    def save_many(self, writer: str) -> None:
        for name in NAMES:
            if name.startswith(writer):
                self.vault().set(name, f"fake-{name}")

    @command()
    def show_all(self) -> None:
        print(*(self.get_secret(name) for name in NAMES))


bakebook = DemoBakebook()
"""


def test_two_processes_saving_at_once_lose_no_value(fnox_project: FnoxProject) -> None:
    (fnox_project.folder / "bakefile.py").write_text(SAVES_MANY)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda writer: fnox_project.bake_ok("save-many", writer), ("A", "B")))
    expected = [f"fake-{writer}_{n}" for writer in ("A", "B") for n in range(8)]
    assert fnox_project.bake_ok("show-all").split() == expected


@pytest.mark.skipif(sys.platform == "win32", reason="Windows files have no POSIX mode")
def test_a_save_keeps_a_symlinked_store_with_a_relative_key_file(
    fnox_project: FnoxProject,
) -> None:
    project = fnox_project
    project.bake_ok("secret", "set", KEY, "fake-old")
    real = project.folder.parent / "elsewhere" / "store.toml"
    real.parent.mkdir()
    (project.folder / "age.txt").write_bytes(project.key_file.read_bytes())
    text = project.cache_file.read_text().replace(str(project.key_file), "age.txt")
    assert 'key_file = "age.txt"' in text
    project.cache_file.unlink()
    real.write_text(text)
    real.chmod(0o600)
    project.cache_file.symlink_to(real)
    (project.folder / "bakefile.py").write_text(
        "from pathlib import Path\n"
        + BAKEFILE.replace(
            "    fnox_secrets",
            "    fnox_age_key_file: Path | None = Path('age.txt')\n    fnox_secrets",
        )
    )

    project.bake_ok("secret", "set", KEY, "fake-new")

    assert project.bake_ok("secret", "get", KEY) == "fake-new"
    assert project.cache_file.is_symlink()
    assert real.stat().st_mode & 0o777 == 0o600
    assert [file.name for file in real.parent.iterdir()] == ["store.toml"]


KEY_LOST_DURING_REFRESH = f"""
from pathlib import Path

from bake import command
from bakelib import FnoxSpace

KEY_FILE = Path.home() / ".config" / "fnox" / "age.txt"
ASIDE = KEY_FILE.with_suffix(".aside")


class DemoBakebook(FnoxSpace):
    fnox_secrets = ("{KEY}",)

    @command()
    def refresh_a_value_in_memory(self) -> None:
        self.vault().set("{KEY}", "fake-saved")
        KEY_FILE.rename(ASIDE)
        try:
            self.secret_refresh("{KEY}")
        finally:
            print("key gone:", self.get_secret("{KEY}"))

    @command()
    def refresh_a_value_in_the_file(self) -> None:
        KEY_FILE.rename(ASIDE)
        try:
            self.secret_refresh("{KEY}")
        finally:
            ASIDE.rename(KEY_FILE)
            print("key back:", self.get_secret("{KEY}"))


bakebook = DemoBakebook()
"""


@pytest.mark.parametrize(
    ("task", "expected"),
    [
        ("refresh-a-value-in-memory", "key gone: fake-saved"),
        ("refresh-a-value-in-the-file", "key back: fake-saved"),
    ],
    ids=["memory", "file"],
)
def test_a_process_whose_refresh_was_refused_never_returns_the_new_value(
    fnox_project: FnoxProject, task: str, expected: str
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    old_key = fnox_project.key_file.read_bytes()
    (fnox_project.folder / "bakefile.py").write_text(KEY_LOST_DURING_REFRESH)

    result = fnox_project.bake(task)

    assert result.returncode == 1, result.stderr
    assert "fnox::encryption::age::" in "".join(strip_ansi(result.stderr).split())
    assert strip_ansi(result.stdout).strip() == expected
    fnox_project.key_file.write_bytes(old_key)
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-saved"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows folders have no POSIX mode")
def test_a_store_in_a_folder_bake_cannot_enter_is_unreadable(fnox_project: FnoxProject) -> None:
    folder = fnox_project.folder / "locked"
    store = folder / "store.toml"
    env = {"BAKE_FNOX_CACHE_FILE": str(store)}
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved", **env)
    folder.chmod(0)
    try:
        for args in (("del", KEY), ("del",), ("list",), ("set", KEY, "fake-new")):
            error = _error(fnox_project.bake("secret", *args, **env))
            assert "Permissiondenied" in error, args
            assert str(store) in error, args
        assert fnox_project.get_secret(**env).stdout.strip() == DEFAULT_VALUE
    finally:
        folder.chmod(0o700)
    assert fnox_project.bake_ok("secret", "get", KEY, **env) == "fake-saved"


def _identity(key_file: Path) -> str:
    lines = key_file.read_text(encoding="utf-8").splitlines()
    return next(line for line in lines if line.startswith("AGE-SECRET-KEY-"))


def test_an_age_key_in_the_environment_does_not_replace_the_stores_own(
    fnox_project: FnoxProject,
) -> None:
    other = fnox_project.folder / "other-age.txt"
    fnox_project.make_age_key(other)
    env = {"FNOX_AGE_KEY": _identity(other)}

    fnox_project.bake_ok("secret", "set", KEY, "fake-saved", **env)
    assert fnox_project.bake_ok("secret", "get", KEY, **env) == "fake-saved"
    assert _list(fnox_project, **env)[0] == f"{KEY} (fetched): cached"


def test_a_fetch_still_uses_the_age_key_in_the_environment(fnox_project: FnoxProject) -> None:
    remote_key = Path(fnox_project.env["HOME"]) / "remote-age.txt"
    env = {"FNOX_AGE_KEY": _identity(remote_key)}
    remote_key.unlink()

    assert fnox_project.get_secret(**env).stdout.strip() == DEFAULT_VALUE


def test_the_global_fnox_config_never_answers_for_the_store(fnox_project: FnoxProject) -> None:
    fnox_project.bake_ok("setup-fnox", **{SEED: "fake-seed"})
    (fnox_project.key_file.parent / "config.toml").write_text(
        f'[secrets]\nbakebook__{KEY} = {{ default = "fake-global" }}\n', encoding="utf-8"
    )

    assert _list(fnox_project)[0] == f"{KEY} (fetched): not cached"
    result = fnox_project.get_secret()
    assert (result.stdout.strip(), result.stderr) == (DEFAULT_VALUE, "")


def test_another_age_key_file_for_an_existing_store_is_refused(fnox_project: FnoxProject) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    other = fnox_project.folder / "other-age.txt"
    fnox_project.make_age_key(other)
    bakefile = fnox_project.folder / "bakefile.py"
    original = bakefile.read_text()
    bakefile.write_text(
        original.replace("DemoBakebook()", f"DemoBakebook(fnox_age_key_file={str(other)!r})")
    )

    error = _error(fnox_project.bake("secret", "set", KEY, "fake-new"))
    for path in (fnox_project.key_file, other, fnox_project.cache_file):
        assert str(path) in error

    bakefile.write_text(original)
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-saved"


def test_an_age_key_file_with_two_identities_writes_no_store(fnox_project: FnoxProject) -> None:
    other = fnox_project.folder / "other-age.txt"
    fnox_project.make_age_key(other)
    with fnox_project.key_file.open("a", encoding="utf-8") as file:
        file.write(other.read_text(encoding="utf-8"))

    error = _error(fnox_project.bake("secret", "set", KEY, "fake-new"))

    assert f"{fnox_project.key_file}holds2identities" in error
    assert not fnox_project.cache_file.exists()


def _forbid_reading_the_file(project: FnoxProject) -> dict[str, str]:
    project.cache_file.chmod(0)
    return {}


@pytest.mark.parametrize(
    ("damage", "cause"),
    [
        pytest.param(_break_the_toml, "fnox::config::invalid_toml", id="broken-toml"),
        pytest.param(
            _forbid_reading_the_file,
            "fnox::config::read_failed",
            id="unreadable",
            marks=pytest.mark.skipif(
                sys.platform == "win32", reason="Windows files have no POSIX mode"
            ),
        ),
    ],
)
def test_a_default_cache_file_fnox_cannot_load_also_stops_the_fetch(
    fnox_project: FnoxProject, damage: Callable[[FnoxProject], dict[str, str]], cause: str
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, "fake-saved")
    damage(fnox_project)

    error = _error(fnox_project.bake("secret", "get", KEY))

    assert cause in error
    assert str(fnox_project.cache_file) in error
