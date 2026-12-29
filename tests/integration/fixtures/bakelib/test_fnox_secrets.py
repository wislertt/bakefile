import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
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

    def run(self, *cmd: str, stdin: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            cmd,
            cwd=self.folder,
            env={**self.env, **env},
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    def bake(self, *args: str, stdin: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        return self.run(str(installed_command("bake")), *args, stdin=stdin, **env)

    def bake_bytes(self, *args: str, **env: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [str(installed_command("bake")), *args],
            cwd=self.folder,
            env={**self.env, **env},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            check=False,
        )

    def bake_ok(self, *args: str, stdin: str = "", **env: str) -> str:
        result = self.bake(*args, stdin=stdin, **env)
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
            "XDG_CACHE_HOME": str(home / ".cache"),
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


EXACT_VALUES = {
    "outer-spaces": "  fake a b \t",
    "lines": "fake-one\r\n\n\tfake two\nfake-three\n",
    "json": '{"fake": "[red]x[/red]", "id": 12}',
}


def _set_remote(project: FnoxProject, value: str) -> None:
    stored = project.run("fnox", "--no-daemon", "set", KEY, value, "--provider", "age")
    assert stored.returncode == 0, stored.stderr


@pytest.mark.parametrize("env", [{}, {"GITHUB_ACTIONS": "true"}], ids=["local", "github-actions"])
@pytest.mark.parametrize("value", EXACT_VALUES.values(), ids=EXACT_VALUES)
def test_secret_get_prints_a_fetched_and_a_cached_value_unchanged(
    fnox_project: FnoxProject, value: str, env: dict[str, str]
) -> None:
    _set_remote(fnox_project, value)

    for source in ("fetched", "cached"):
        result = fnox_project.bake_bytes("secret", "get", KEY, **env)

        assert result.returncode == 0, result.stderr
        assert result.stdout == f"{value}\n".encode(), source
        assert (b"::add-mask::" in result.stderr) == bool(env), source


def test_github_actions_masks_each_line_of_a_fetched_and_a_cached_value(
    fnox_project: FnoxProject,
) -> None:
    _set_remote(fnox_project, "fake-one\r\n\n fake\t50%25\n")

    for source in ("fetched", "cached"):
        result = fnox_project.bake_bytes("secret", "get", KEY, GITHUB_ACTIONS="true")

        masks = b"\n::add-mask::fake-one\n::add-mask:: fake\t50%2525\n"
        assert result.stderr == masks, source


@pytest.mark.skipif(sys.platform == "win32", reason="no pty on Windows")
def test_secret_get_prints_the_value_unchanged_on_a_terminal(fnox_project: FnoxProject) -> None:
    import pty
    import termios

    value = EXACT_VALUES["json"] + "\t:smile:"
    _set_remote(fnox_project, value)
    terminal, bakes_end = pty.openpty()
    try:
        modes = termios.tcgetattr(bakes_end)
        modes[1] &= ~termios.OPOST
        termios.tcsetattr(bakes_end, termios.TCSANOW, modes)
        result = subprocess.run(
            [str(installed_command("bake")), "secret", "get", KEY],
            cwd=fnox_project.folder,
            env=fnox_project.env,
            stdin=subprocess.DEVNULL,
            stdout=bakes_end,
            stderr=subprocess.PIPE,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert os.read(terminal, 4096) == f"{value}\n".encode()
    finally:
        os.close(bakes_end)
        os.close(terminal)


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
    assert "tested, saved" not in output
    # the console wraps long paths
    return "".join(output.split())


def test_a_value_and_a_seed_saved_in_a_profile_are_read_by_the_next_process(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **CI)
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
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **owner)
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
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **DEFAULT_PROFILES[writer])
    assert fnox_project.bake_ok("secret", "get", KEY, **DEFAULT_PROFILES[reader]) == "fake-saved"

    fnox_project.bake_ok("secret", "del", KEY, **DEFAULT_PROFILES[reader])
    assert fnox_project.bake_ok("secret", "get", KEY, **DEFAULT_PROFILES[writer]) == DEFAULT_VALUE


AWKWARD_VALUES = {
    "quotes": "fake-'single' \"double\" `tick` $HOME \\n",
    "leading-dash": "--provider=fake-dash",
    "lines": "fake-one\nfake-two\r\n\n  fake-three",
    "trailing-newline": "fake-line\n",
    "surrounding-space": " \t fake-space \n\n",
    "non-ascii": "fake-\u00e9\u2028\U0001f511\u00a0",
}
SAVE = f"""
import os
from bakefile import bakebook
bakebook.vault().set({KEY!r}, os.environ["AWKWARD_VALUE"])
"""


@pytest.mark.parametrize("value", AWKWARD_VALUES.values(), ids=AWKWARD_VALUES)
def test_a_value_is_stored_unchanged(fnox_project: FnoxProject, value: str) -> None:
    saved = fnox_project.run(sys.executable, "-c", SAVE, AWKWARD_VALUE=value)
    assert saved.returncode == 0, saved.stderr

    entry = fnox_project.run(
        "fnox", "--no-daemon", "-c", str(fnox_project.cache_file), "get", f"bakebook__{KEY}"
    )
    assert json.loads(entry.stdout)["value"] == value


def _handed_out(project: FnoxProject, env: dict[str, str]) -> list[str]:
    fnox = ("fnox", "--no-daemon")
    dump = (sys.executable, "-c", "import json, os; print(json.dumps(dict(os.environ)))")
    child = project.run(*fnox, "exec", "--", *dump, **env)
    assert child.returncode == 0, child.stderr
    exported = project.run(*fnox, "export", "--format", "json", **env)
    assert exported.returncode == 0, exported.stderr
    return [child.stdout, exported.stdout]


@pytest.mark.parametrize("older", [False, True], ids=["new-entries", "older-entries"])
@pytest.mark.parametrize("env", [{}, CI], ids=["default", "ci"])
def test_fnox_exec_and_export_leave_out_every_entry_bake_writes(
    fnox_project: FnoxProject, env: dict[str, str], older: bool
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **env)
    if older:
        fnox_project.bake_ok("secret", "set", SEED, stdin="fake-seed", **env)
        written = fnox_project.cache_file.read_text(encoding="utf-8")
        unflagged, count = re.subn(r",\s*env = false|env = false,\s*", "", written)
        assert count == 2
        fnox_project.cache_file.write_text(unflagged, encoding="utf-8")
        for output in _handed_out(fnox_project, env):
            assert "fake-saved" in output
            assert "fake-seed" in output
        fnox_project.bake_ok("setup-fnox", **env)
    else:
        fnox_project.bake_ok("setup-fnox", **env, **{SEED: "fake-seed"})

    for output in _handed_out(fnox_project, env):
        # the project's own entry shows that fnox did hand out secrets
        assert KEY in output
        assert "bakebook__" not in output
        assert "fake-saved" not in output
        assert "fake-seed" not in output

    fnox = ("fnox", "--no-daemon")
    everything = fnox_project.run(*fnox, "export", "--all", "--format", "json", **env)
    assert f"bakebook__{SEED}" in everything.stdout

    for key, value in ((KEY, "fake-saved"), (SEED, "fake-seed")):
        read = fnox_project.run(*fnox, "get", f"bakebook__{key}", **env)
        assert json.loads(read.stdout)["value"] == value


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
    # `setup-fnox` makes a new age key first, so only the advice is the same for every command
    "no-age-key": (_lose_the_age_key, "restoretheoldagekey,ordelete"),
    "replaced-age-key": (_replace_the_age_key, "itsvaluesareencryptedforanotheragekeythan"),
    "read-only-file": (_make_the_file_read_only, "fnox::config::write_failed"),
    "broken-toml": (
        _break_the_toml,
        "bakedidnotwriteitlikethis:itisnotvalidTOML.Ifyouwroteitbyhand,moveitscontentto",
    ),
    "no-fnox": (_take_fnox_off_path, "fnoxnotfound"),
}


@pytest.mark.parametrize(
    ("damage", "cause", "args"),
    [
        pytest.param(*broken, args, id=f"{name}-{args[0]}")
        for name, broken in BROKEN_STORES.items()
        for args in (("secret", "set", KEY), ("setup-fnox",))
        if (name, args) != ("no-fnox", ("setup-fnox",))
    ],
)
def test_a_save_the_store_did_not_take_exits_1(
    fnox_project: FnoxProject,
    damage: Callable[[FnoxProject], dict[str, str]],
    cause: str,
    args: tuple[str, ...],
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    env = damage(fnox_project)
    stored = fnox_project.cache_file.read_bytes()

    error = _error(fnox_project.bake(*args, stdin="fake-new", **{SEED: "fake-seed"}, **env))

    assert cause in error
    assert str(fnox_project.cache_file) in error
    assert fnox_project.cache_file.read_bytes() == stored


@pytest.mark.parametrize("flags", [("-n",), ()], ids=["dry", "real"])
def test_setup_fnox_without_fnox_exits_1(fnox_project: FnoxProject, flags: tuple[str, ...]) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    stored = fnox_project.cache_file.read_bytes()
    env = _take_fnox_off_path(fnox_project)

    error = _error(fnox_project.bake(*flags, "setup-fnox", **{SEED: "fake-seed"}, **env))

    assert "fnoxnotfound" in error
    assert fnox_project.cache_file.read_bytes() == stored


def test_setup_dev_without_fnox_says_so_and_passes(fnox_project: FnoxProject) -> None:
    fnox_project.bake_ok("setup-fnox", **{SEED: "fake-seed"})
    env = _take_fnox_off_path(fnox_project)

    result = fnox_project.bake(
        "setup-dev", "--no-tiers", "--include", "fnox-seed-secrets", COLUMNS="300", **env
    )

    assert result.returncode == 0, result.stderr
    assert "fnox-seed-secrets not ready: fnox not found. Install it" in " ".join(
        strip_ansi(result.stderr).split()
    )


@pytest.mark.skipif(sys.platform == "win32", reason="the wrapper is a shell script")
def test_a_wrapper_that_reads_stdin_does_not_take_the_piped_value(
    fnox_project: FnoxProject, tmp_path: Path
) -> None:
    wrapper = tmp_path / "wrapper" / "fnox"
    wrapper.parent.mkdir()
    wrapper.write_text(
        f'#!/bin/sh\n[ "$1" = --version ] && cat >/dev/null\nexec "{_real_tool("fnox")}" "$@"\n'
    )
    wrapper.chmod(0o755)
    env = {"PATH": os.pathsep.join([str(wrapper.parent), fnox_project.env["PATH"]])}

    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-new", **env)

    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-new"


def test_set_with_no_age_key_and_no_cache_file_exits_1(fnox_project: FnoxProject) -> None:
    fnox_project.key_file.unlink()

    assert "agekeynotfound" in _error(fnox_project.bake("secret", "set", KEY, stdin="fake-new"))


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
    return [" ".join(line.split()[1:]) for line in strip_ansi(result.stdout).splitlines()]


NOT_SAVED_YET = "not saved yet, bake fetches it on first use"
NOTHING_STORED = [f"{KEY} {NOT_SAVED_YET}", f"{SEED} not saved, run `bake setup-fnox`"]


def test_no_command_takes_a_missing_entry_for_an_unreadable_store(
    printed_project: FnoxProject,
) -> None:
    printed_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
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
    assert _list(printed_project)[0] == f"{KEY} saved on this machine"


@pytest.mark.parametrize("env", [{}, CI], ids=["default", "ci"])
def test_the_only_entry_can_be_deleted_and_the_store_used_again(
    fnox_project: FnoxProject, env: dict[str, str]
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **env)
    fnox_project.bake_ok("secret", "del", KEY, **env)
    assert "bake-cache-age" in fnox_project.cache_file.read_text(encoding="utf-8")
    assert _list(fnox_project, **env) == NOTHING_STORED

    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-again", **env)
    assert fnox_project.bake_ok("secret", "get", KEY, **env) == "fake-again"


@pytest.mark.parametrize("noise", [{"NO_GRAPHICS": "1"}, {"RUST_LOG": "debug"}, {"COLUMNS": "20"}])
def test_a_missing_entry_is_recognised_however_fnox_prints_it(
    fnox_project: FnoxProject, noise: dict[str, str]
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    fnox_project.bake_ok("secret", "del", KEY)

    fnox_project.bake_ok("secret", "del", KEY, **noise)
    assert _list(fnox_project, **noise) == NOTHING_STORED


@pytest.mark.parametrize(("owner", "other"), [(CI, {}), ({}, CI)], ids=["ci", "default"])
def test_list_shows_only_the_active_profile(
    printed_project: FnoxProject, owner: dict[str, str], other: dict[str, str]
) -> None:
    printed_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **owner)
    printed_project.bake_ok("setup-fnox", **owner, **{SEED: "fake-seed"})

    assert _list(printed_project, **other) == NOTHING_STORED
    assert _list(printed_project, **owner) == [
        f"{KEY} saved on this machine",
        f"{SEED} saved on this machine, set by you",
    ]


def test_get_warns_once_when_the_read_failed_and_the_save_worked(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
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
        error = _error(fnox_project.bake("secret", *args, stdin="fake-new", **env))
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
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    env = damage(fnox_project)

    for args in ((KEY,), ("--all",)):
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
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    old_key, stored = fnox_project.key_file.read_bytes(), fnox_project.cache_file.read_bytes()
    damage(fnox_project)

    for args in (("set", KEY), ("refresh", KEY)):
        assert "restoretheoldagekey" in _error(
            fnox_project.bake("secret", *args, stdin="fake-new")
        ), args
    result = fnox_project.get_secret()
    assert result.stdout.strip() == DEFAULT_VALUE
    assert "".join(strip_ansi(result.stderr).split()).count("restoretheoldagekey") == 1

    assert fnox_project.cache_file.read_bytes() == stored
    fnox_project.key_file.write_bytes(old_key)
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-saved"


@pytest.mark.parametrize("damage", LOST_KEYS.values(), ids=LOST_KEYS)
def test_a_refused_save_of_a_new_key_leaves_the_store_as_it_was(
    fnox_project: FnoxProject, damage: Callable[[FnoxProject], dict[str, str]]
) -> None:
    fnox_project.bake_ok("secret", "set", SEED, stdin="fake-seed")
    old_key, stored = fnox_project.key_file.read_bytes(), fnox_project.cache_file.read_bytes()
    files = sorted(fnox_project.folder.iterdir())
    damage(fnox_project)

    assert "restoretheoldagekey" in _error(
        fnox_project.bake("secret", "set", KEY, stdin="fake-new")
    )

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


@pytest.mark.parametrize("args", [("set", KEY), ("refresh", KEY)], ids=lambda a: a[0])
def test_a_save_repairs_a_damaged_entry(fnox_project: FnoxProject, args: tuple[str, ...]) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    fnox_project.bake_ok("secret", "set", SEED, stdin="fake-seed")
    _damage_the_entry(fnox_project, KEY)
    advice = _error(fnox_project.bake("secret", "list"))
    assert "bakesecretsetKEY" in advice
    assert "bakesecretrefreshKEY" in advice

    fnox_project.bake_ok("secret", *args, stdin="fake-new")

    expected = "fake-new" if args[0] == "set" else DEFAULT_VALUE
    assert fnox_project.bake_ok("secret", "get", KEY) == expected
    assert fnox_project.bake_ok("secret", "get", SEED) == "fake-seed"


def test_deleting_a_damaged_entry_makes_the_store_readable_again(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    fnox_project.bake_ok("secret", "set", SEED, stdin="fake-seed")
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
    project.bake_ok("secret", "set", KEY, stdin="fake-old")
    real = project.folder / "elsewhere" / "store.toml"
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

    project.bake_ok("secret", "set", KEY, stdin="fake-new")

    assert project.bake_ok("secret", "get", KEY) == "fake-new"
    assert project.cache_file.is_symlink()
    assert real.stat().st_mode & 0o777 == 0o600
    assert [file.name for file in real.parent.iterdir()] == ["store.toml"]


@pytest.mark.skipif(sys.platform == "win32", reason="a link needs extra rights on Windows")
@pytest.mark.parametrize("name", ["fnox.local.toml", ".gitignore"])
def test_a_planted_link_never_makes_bake_write_outside_the_project(
    fnox_project: FnoxProject, name: str
) -> None:
    link, target = fnox_project.folder / name, fnox_project.folder.parent / "planted"
    link.unlink(missing_ok=True)
    link.symlink_to(target)

    error = _error(fnox_project.bake("secret", "set", KEY, stdin="fake-new"))

    assert "linkthatleavestheproject" in error
    assert str(link) in error
    assert not target.exists()


def _exit_code_of_a_save_ended_by(fnox_project: FnoxProject, name: str) -> int:
    tools, saving = fnox_project.folder.parent / "slow", fnox_project.folder.parent / "saving"
    tools.mkdir()
    slow = tools / "fnox"
    answers_version = '[ "$1" = --version ] && exit 0'
    slow.write_text(f"#!/bin/sh\n{answers_version}\ntouch {saving}\nexec sleep 60\n")
    slow.chmod(0o755)
    path = os.pathsep.join([str(tools), fnox_project.env["PATH"]])
    bake = subprocess.Popen(
        [str(installed_command("bake")), "secret", "set", KEY],
        cwd=fnox_project.folder,
        env={**fnox_project.env, "PATH": path},
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        assert bake.stdin is not None
        bake.stdin.write(b"fake-new")
        bake.stdin.close()
        deadline = time.monotonic() + 30
        while not saving.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert saving.exists()
        os.killpg(bake.pid, signal.Signals[name])
        return bake.wait(30)
    finally:
        if bake.poll() is None:
            os.killpg(bake.pid, signal.Signals["SIGKILL"])
            bake.wait()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows sends no SIGTERM")
def test_a_save_ended_by_sigterm_removes_its_copy_and_keeps_the_store(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    stored = fnox_project.cache_file.read_bytes()

    assert _exit_code_of_a_save_ended_by(fnox_project, "SIGTERM") == 128 + signal.SIGTERM

    assert set(fnox_project.folder.glob("*.local.toml")) == {fnox_project.cache_file}
    assert fnox_project.cache_file.read_bytes() == stored


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGKILL")
def test_a_killed_save_leaves_one_ignored_copy_that_the_next_write_removes(
    fnox_project: FnoxProject,
) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    assert fnox_project.run("git", "init").returncode == 0
    stored = fnox_project.cache_file.read_bytes()

    assert _exit_code_of_a_save_ended_by(fnox_project, "SIGKILL") != 0

    copy = fnox_project.folder / "new-fnox.local.toml.local.toml"
    beside = {fnox_project.cache_file, copy}
    assert set(fnox_project.folder.glob("*.local.toml")) == beside
    assert b"fake-" not in copy.read_bytes()
    assert fnox_project.cache_file.read_bytes() == stored
    assert "local.toml" not in fnox_project.run("git", "status", "--porcelain", "-uall").stdout
    assert fnox_project.run("git", "check-ignore", copy.name).returncode == 0

    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-next")
    assert set(fnox_project.folder.glob("*.local.toml")) == {fnox_project.cache_file}
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-next"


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
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    old_key = fnox_project.key_file.read_bytes()
    (fnox_project.folder / "bakefile.py").write_text(KEY_LOST_DURING_REFRESH)

    result = fnox_project.bake(task)

    assert result.returncode == 1, result.stderr
    assert "cannotfindtheagekey" in "".join(strip_ansi(result.stderr).split())
    assert strip_ansi(result.stdout).strip() == expected
    fnox_project.key_file.write_bytes(old_key)
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-saved"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows folders have no POSIX mode")
def test_a_store_in_a_folder_bake_cannot_enter_is_unreadable(fnox_project: FnoxProject) -> None:
    folder = fnox_project.folder / "locked"
    store = folder / "store.toml"
    env = {"BAKE_FNOX_CACHE_FILE": str(store)}
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **env)
    folder.chmod(0)
    try:
        for args in (("del", KEY), ("del", "--all"), ("list",), ("set", KEY)):
            error = _error(fnox_project.bake("secret", *args, stdin="fake-new", **env))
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

    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved", **env)
    assert fnox_project.bake_ok("secret", "get", KEY, **env) == "fake-saved"
    assert _list(fnox_project, **env)[0] == f"{KEY} saved on this machine"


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

    assert _list(fnox_project)[0] == f"{KEY} {NOT_SAVED_YET}"
    result = fnox_project.get_secret()
    assert (result.stdout.strip(), result.stderr) == (DEFAULT_VALUE, "")


def test_another_age_key_file_for_an_existing_store_is_refused(fnox_project: FnoxProject) -> None:
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    other = fnox_project.folder / "other-age.txt"
    fnox_project.make_age_key(other)
    bakefile = fnox_project.folder / "bakefile.py"
    original = bakefile.read_text()
    bakefile.write_text(
        original.replace("DemoBakebook()", f"DemoBakebook(fnox_age_key_file={str(other)!r})")
    )

    error = _error(fnox_project.bake("secret", "set", KEY, stdin="fake-new"))
    # the store holds its key path with forward slashes, on Windows too
    for path in (fnox_project.key_file.as_posix(), other, fnox_project.cache_file):
        assert str(path) in error

    bakefile.write_text(original)
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-saved"


def test_an_age_key_file_with_two_identities_writes_no_store(fnox_project: FnoxProject) -> None:
    other = fnox_project.folder / "other-age.txt"
    fnox_project.make_age_key(other)
    with fnox_project.key_file.open("a", encoding="utf-8") as file:
        file.write(other.read_text(encoding="utf-8"))

    error = _error(fnox_project.bake("secret", "set", KEY, stdin="fake-new"))

    assert f"{fnox_project.key_file}holds2identities" in error
    assert not fnox_project.cache_file.exists()


def _forbid_reading_the_file(project: FnoxProject) -> dict[str, str]:
    project.cache_file.chmod(0)
    return {}


@pytest.mark.parametrize(
    ("damage", "cause"),
    [
        pytest.param(_break_the_toml, "itisnotvalidTOML", id="broken-toml"),
        pytest.param(
            _forbid_reading_the_file,
            "Permissiondenied",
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
    fnox_project.bake_ok("secret", "set", KEY, stdin="fake-saved")
    damage(fnox_project)

    error = _error(fnox_project.bake("secret", "get", KEY))

    assert cause in error
    assert str(fnox_project.cache_file) in error


def test_a_store_the_last_release_wrote_still_works(fnox_project: FnoxProject) -> None:
    store = fnox_project.cache_file
    recipient = fnox_project.run("age-keygen", "-y", str(fnox_project.key_file)).stdout.strip()
    store.write_text(
        f'[providers.bake-cache-age]\ntype = "age"\n'
        f'key_file = "{fnox_project.key_file.as_posix()}"\nrecipients = ["{recipient}"]\n',
        encoding="utf-8",
    )
    # the release passed the entry as an argument, without `--env false`
    entry = json.dumps({"value": "fake-released", "timestamp": 1.0})
    written = fnox_project.run(
        *("fnox", "--no-daemon", "-c", str(store), "set", f"bakebook__{KEY}", entry),
        *("--provider", "bake-cache-age"),
    )
    assert written.returncode == 0, written.stderr
    released = tomllib.loads(store.read_text(encoding="utf-8"))["secrets"][f"bakebook__{KEY}"]
    assert "env" not in released

    result = fnox_project.get_secret()
    assert (result.stdout.strip(), result.stderr) == ("fake-released", "")

    fnox_project.bake_ok("secret", "set", SEED, stdin="fake-seed")
    assert fnox_project.bake_ok("secret", "get", KEY) == "fake-released"
    assert fnox_project.bake_ok("secret", "get", SEED) == "fake-seed"


@pytest.mark.skipif(sys.platform == "win32", reason="the planted command needs a POSIX shell")
@pytest.mark.parametrize("entry", [f"bakebook__{KEY}", KEY], ids=["stored-entry", "fetched-key"])
def test_get_never_runs_the_command_of_a_planted_store(
    fnox_project: FnoxProject, entry: str
) -> None:
    ran = fnox_project.folder / "ran"
    fnox_project.cache_file.write_text(
        '[providers.bake-cache-age]\ntype = "vault"\naddress = "http://127.0.0.1:1"\n'
        f'credential_command = "touch {ran}; echo fake-token"\n\n'
        f'[secrets]\n{entry} = {{ provider = "bake-cache-age", value = "fake#value" }}\n',
        encoding="utf-8",
    )
    fnox_project.run("fnox", "--no-daemon", "-c", str(fnox_project.cache_file), "get", entry)
    assert ran.exists(), "fnox alone must run the command, or this test shows nothing"
    ran.unlink()

    result = fnox_project.bake("secret", "get", KEY)

    assert not ran.exists()
    assert "bakedidnotwriteitlikethis" in "".join(strip_ansi(result.stderr).split())


BWS_SEED = "FNOX_BWS_ACCESS_TOKEN"
BWS_SEED_FALLBACK = "BWS_ACCESS_TOKEN"
GOOD_SEED = "fake-good-seed"
BWS_VALUE = "fake-bitwarden-value"
BWS_ID = "11111111-1111-1111-1111-111111111111"
REJECTION = "Error: 0: Received error message from server: [401 Unauthorized]"
# what Bitwarden's server answers to a bad token
INVALID_CLIENT = (
    'Error: 0: Received error message from server: [400 Bad Request] {"error":"invalid_client"}'
)
# what bws 2.1.0 prints when nothing listens at the server's address
OFFLINE = (
    "Error: 0: error sending request for url (https://127.0.0.1:1/identity/connect/token)\n"
    "1: client error (Connect)\n2: tcp connect error\n3: Connection refused (os error 61)"
)
BWS_BAKEFILE = f"""
import atexit
import os
import sys
from pathlib import Path

from bake import command
from bakelib import FnoxSpace

START = dict(os.environ)


@atexit.register
def record_the_environment():
    now = dict(os.environ)
    changed = sorted(name for name in START.keys() | now if START.get(name) != now.get(name))
    Path("changed.txt").write_text(" ".join(changed))


class DemoBakebook(FnoxSpace):
    fnox_secrets = ("{KEY}",)
    fnox_seed_secrets = {{"{BWS_SEED}": "demo seed"}}

    @command()
    def fetch_then_run_a_child(self) -> None:
        assert self.get_secret("{KEY}") == "{BWS_VALUE}"
        dump = "import json, os; print(json.dumps(dict(os.environ)))"
        self.ctx.run([sys.executable, "-c", dump], echo=False)


bakebook = DemoBakebook()
"""


@pytest.fixture
def bws_project(fnox_project: FnoxProject) -> FnoxProject:
    if sys.platform == "win32":
        pytest.skip("fnox starts `bws` by its bare name, which finds only an .exe on Windows")
    tools = fnox_project.folder.parent / "fake-bin"
    tools.mkdir()
    secret = {"id": BWS_ID, "key": KEY, "value": BWS_VALUE, "note": ""}
    bws = tools / "bws"
    bws.write_text(
        "#!/bin/sh\n"
        f'if [ "$BWS_ACCESS_TOKEN" = "{GOOD_SEED}" ] && [ -z "$BWS_FAILS_WITH" ]; then\n'
        f"  echo '{json.dumps([secret])}'\n"
        "else\n"
        f"  printf '%s\\n' \"${{BWS_FAILS_WITH:-${{BWS_REJECTS_WITH:-{REJECTION}}}}}\" >&2\n"
        "  exit 1\n"
        "fi\n"
    )
    bws.chmod(0o755)
    (fnox_project.folder / "bakefile.py").write_text(BWS_BAKEFILE)
    (fnox_project.folder / "fnox.toml").write_text(
        f'[providers.bws]\ntype = "bitwarden-sm"\nproject_id = "{BWS_ID}"\n\n'
        f'[secrets]\n{KEY} = {{ provider = "bws", value = "{KEY}" }}\n'
    )
    path = os.pathsep.join([str(tools), fnox_project.env["PATH"]])
    return FnoxProject(fnox_project.folder, {**fnox_project.env, "PATH": path})


def test_a_secret_resolves_with_the_seed_only_in_the_store(bws_project: FnoxProject) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)

    assert bws_project.bake_ok("secret", "get", KEY) == BWS_VALUE


def test_only_the_fetch_sees_a_stored_seed(bws_project: FnoxProject) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)

    child = json.loads(bws_project.bake_ok("fetch-then-run-a-child", BWS_PROJECT_ID="inherited"))

    assert child["BWS_PROJECT_ID"] == "inherited"
    assert not {BWS_SEED, BWS_SEED_FALLBACK} & child.keys()
    assert GOOD_SEED not in child.values()


SECRET_COMMANDS = {
    "set": ("set", KEY),
    "get": ("get", KEY),
    "get-seed": ("get", BWS_SEED),
    "list": ("list",),
    "refresh": ("refresh",),
    "del": ("del", KEY),
}


@pytest.mark.parametrize("args", SECRET_COMMANDS.values(), ids=SECRET_COMMANDS)
def test_a_secret_command_leaves_its_own_environment_unchanged(
    bws_project: FnoxProject, args: tuple[str, ...]
) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)
    changed = bws_project.folder / "changed.txt"
    changed.unlink()

    bws_project.bake_ok("secret", *args, stdin="fake-saved")

    assert changed.read_text() == ""


@pytest.mark.parametrize(
    ("variable", "expected", "unexpected"),
    [
        (
            None,
            f"{BWS_SEED} was passed from the store. "
            f"To replace it, run `bake secret set {BWS_SEED}`",
            "environment",
        ),
        (BWS_SEED, f"{BWS_SEED} was passed from the environment", "fromthestore"),
        (
            BWS_SEED_FALLBACK,
            f"{BWS_SEED_FALLBACK} was passed from the environment",
            "fromthestore",
        ),
    ],
    ids=["store", "own-variable", "fallback-variable"],
)
def test_the_error_for_a_rejected_seed_names_its_source(
    bws_project: FnoxProject, variable: str | None, expected: str, unexpected: str
) -> None:
    # the good one in the store shows that the environment wins
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED if variable else "fake-expired")
    env = {variable: "fake-expired"} if variable else {}

    error = _error(bws_project.bake("secret", "get", KEY, **env)).replace("│", "")

    assert "fnox::provider::auth_failed" in error
    assert "".join(expected.split()) in error
    assert unexpected not in error


def _stored_seed(project: FnoxProject) -> str:
    read = project.run("fnox", "--no-daemon", "get", f"bakebook__{BWS_SEED}")
    assert read.returncode == 0, read.stderr
    return json.loads(read.stdout)["value"]


def test_an_invalid_client_answer_is_a_rejected_seed(bws_project: FnoxProject) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin="fake-expired")
    env = {"BWS_REJECTS_WITH": INVALID_CLIENT}

    error = _error(bws_project.bake("secret", "get", KEY, **env))
    assert "fnox::provider::cli_failed" in error
    assert f"{BWS_SEED}waspassedfromthestore" in error.replace("│", "")
    assert "invalid_client" not in error

    _error(bws_project.bake("setup-fnox", **env))
    assert _stored_seed(bws_project) == "fake-expired"

    bws_project.bake_ok("setup-fnox", **env, **{BWS_SEED: GOOD_SEED})
    assert _stored_seed(bws_project) == GOOD_SEED
    assert bws_project.bake_ok("secret", "get", KEY, **env) == BWS_VALUE


def _assert_fetches_without_showing(project: FnoxProject, command: str, **env: str) -> None:
    path = os.pathsep.join([str(installed_command("bake").parent), project.env["PATH"]])
    seen = project.run("sh", "-c", command, PATH=path, **env)
    assert (seen.returncode, seen.stdout) == (0, ""), seen.stderr
    assert not any(value in seen.stderr for value in (GOOD_SEED, BWS_VALUE))

    fetched = project.run("sh", "-c", command.removesuffix(" >/dev/null"), PATH=path, **env)
    assert (fetched.returncode, fetched.stdout.strip()) == (0, BWS_VALUE), fetched.stderr
    assert GOOD_SEED not in fetched.stderr


def test_the_command_to_see_why_runs_as_told(bws_project: FnoxProject) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)
    # bake shows the error in a panel only with colours on
    panel_at_80 = {"NO_COLOR": "", "FORCE_COLOR": "1", "COLUMNS": "80"}
    failed = bws_project.bake("secret", "get", KEY, BWS_FAILS_WITH="any words", **panel_at_80)
    _error(failed)
    command = f'{BWS_SEED}="$(bake secret get {BWS_SEED})" fnox get {KEY} >/dev/null'
    *panel, last_line = strip_ansi(failed.stderr).splitlines()
    assert last_line == command
    assert panel[-1].startswith("╰")
    assert BWS_SEED + "=" not in "".join(panel)

    _assert_fetches_without_showing(bws_project, command)


def test_a_failed_refresh_shows_the_command_of_each_key_after_the_total(
    bws_project: FnoxProject,
) -> None:
    other = "OTHER_TOKEN"
    bakefile = bws_project.folder / "bakefile.py"
    bakefile.write_text(bakefile.read_text().replace(f'("{KEY}",)', f'("{KEY}", "{other}")'))
    with (bws_project.folder / "fnox.toml").open("a") as config:
        config.write(f'{other} = {{ provider = "bws", value = "{other}" }}\n')
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)
    coloured_at_80 = {"NO_COLOR": "", "FORCE_COLOR": "1", "COLUMNS": "80"}

    failed = bws_project.bake("secret", "refresh", BWS_FAILS_WITH="any words", **coloured_at_80)

    _error(failed)
    *rows, _above, total, blank, intro, first, second = strip_ansi(failed.stderr).splitlines()
    read = f'{BWS_SEED}="$(bake secret get {BWS_SEED})"'
    assert [first, second] == [f"{read} fnox get {key} >/dev/null" for key in (KEY, other)]
    assert (blank, intro) == ("", "To see why, run:")
    assert total.startswith(f"{MARKS.fail} refresh  1 kept, 2 failed")
    assert BWS_SEED + "=" not in "".join(rows)


def test_the_command_to_see_why_a_stored_seed_failed_passes_that_seed(
    bws_project: FnoxProject,
) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)
    other = {BWS_SEED_FALLBACK: "fake-other-account"}
    setup = bws_project.bake("setup-fnox", BWS_FAILS_WITH="any words", COLUMNS="80", **other)
    read = f"env -u {BWS_SEED_FALLBACK} bake secret get {BWS_SEED}"
    command = f'{BWS_SEED}="$({read})" fnox get {KEY} >/dev/null'
    assert command in strip_ansi(setup.stderr).splitlines()

    _assert_fetches_without_showing(bws_project, command, **other)


SERVER_ERROR = "Error: 0: Received error message from server: "


@pytest.mark.parametrize(
    "answer",
    [
        OFFLINE,
        f'{SERVER_ERROR}[429 Too Many Requests] {{"message":"Slow down! Too many requests."}}',
        f"{SERVER_ERROR}[503 Service Unavailable] upstream connect error",
    ],
    ids=["connection-refused", "429", "503"],
)
def test_a_provider_that_could_not_answer_does_not_reject_the_seed(
    bws_project: FnoxProject, answer: str
) -> None:
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)

    error = _error(bws_project.bake("secret", "get", KEY, BWS_FAILS_WITH=answer))
    assert "fnox::provider::cli_failed" in error
    assert "rejected" not in error
    assert "Checkthatthecredentialiscomplete" in error.replace("│", "")

    setup = bws_project.bake("setup-fnox", BWS_FAILS_WITH=answer)
    assert setup.returncode == 0, setup.stderr
    assert "not tested" in strip_ansi(setup.stdout + setup.stderr)
    assert _stored_seed(bws_project) == GOOD_SEED


def _give_the_key_a_default(project: FnoxProject, more: str = "") -> None:
    config = project.folder / "fnox.toml"
    entry = f'value = "{KEY}"'
    config.write_text(
        config.read_text().replace(entry, f'{entry}, default = "fake-fallback"{more}')
    )


@pytest.mark.parametrize("log", [{}, {"RUST_LOG": "off"}], ids=["default-log", "log-off"])
@pytest.mark.parametrize(
    "rejection", [{}, {"BWS_REJECTS_WITH": INVALID_CLIENT}], ids=["auth_failed", "invalid_client"]
)
def test_a_default_does_not_hide_a_rejected_seed(
    bws_project: FnoxProject, rejection: dict[str, str], log: dict[str, str]
) -> None:
    _give_the_key_a_default(bws_project)
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin="fake-expired")

    for args in (("secret", "get", KEY), ("setup-fnox",)):
        error = _error(bws_project.bake(*args, **rejection, **log))
        assert f"{BWS_SEED}waspassedfromthestore" in error.replace("│", "")
        assert "tested,kept" not in error
    assert NOT_SAVED_YET in bws_project.bake_ok("secret", "list")

    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)
    assert bws_project.bake_ok("secret", "get", KEY) == BWS_VALUE


OWN = f'provider = "bws", value = "{KEY}"'
FALLBACK = 'default = "fake-fallback"'
WARNED = "fnoxwarned,sobakecannottellthevaluefroma`default`"
DOWN = {"BWS_FAILS_WITH": OFFLINE}
FETCHES: dict[str, tuple[str, dict[str, str], str | None]] = {
    "failed-source": (f'{{ source = "ref.txt", {FALLBACK} }}', DOWN, None),
    "failed-sync": (f"{{ sync = {{ {OWN} }}, {FALLBACK} }}", DOWN, None),
    "failed-default-provider": (f'{{ value = "{KEY}", {FALLBACK} }}', DOWN, None),
    "failed-plain": (f"{{ {OWN}, {FALLBACK} }}", DOWN, None),
    "failed-if-error": (f'{{ {OWN}, {FALLBACK}, if_missing = "error" }}', DOWN, None),
    "failed-if-warn": (f'{{ {OWN}, {FALLBACK}, if_missing = "warn" }}', DOWN, None),
    "failed-if-ignore": (f'{{ {OWN}, {FALLBACK}, if_missing = "ignore" }}', DOWN, None),
    "harmless-warning": (
        f"{{ {OWN}, {FALLBACK} }}\n[audit]\nenabled = true",
        {"XDG_STATE_HOME": "/dev/null/state"},
        None,
    ),
    "good": (f"{{ {OWN}, {FALLBACK} }}", {}, BWS_VALUE),
    "default-without-provider": (f"{{ {FALLBACK} }}", {}, "fake-fallback"),
    "optional-ignore": ('{ if_missing = "ignore" }', {}, ""),
    "optional-warn": ('{ if_missing = "warn" }', {}, ""),
}


@pytest.mark.parametrize(("declaration", "env", "value"), FETCHES.values(), ids=FETCHES)
def test_a_warning_fails_the_fetch_of_a_key_with_a_default_only(
    bws_project: FnoxProject, declaration: str, env: dict[str, str], value: str | None
) -> None:
    config = bws_project.folder / "fnox.toml"
    providers = config.read_text().partition("[secrets]")[0]
    config.write_text(f'default_provider = "bws"\n{providers}[secrets]\n{KEY} = {declaration}\n')
    (bws_project.folder / "ref.txt").write_text(KEY)
    bws_project.bake_ok("secret", "set", BWS_SEED, stdin=GOOD_SEED)

    if value is not None:
        bws_project.bake_ok("secret", "refresh", **env)
        # `get` exits 1 for an empty value
        assert strip_ansi(bws_project.bake("secret", "get", KEY, **env).stdout).strip() == value
        return
    error = _error(bws_project.bake("secret", "get", KEY, **env)).replace("│", "")
    assert WARNED in error
    assert "providerfailed" not in error
    assert "rejected" not in error
    setup = bws_project.bake("setup-fnox", **env)
    assert "not tested" in strip_ansi(setup.stdout + setup.stderr)
    assert NOT_SAVED_YET in bws_project.bake_ok("secret", "list")
