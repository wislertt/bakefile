import json
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context, context
from bake.ui.logger import strip_ansi
from bakelib.spaces.rust import RustSpace
from bakelib.utils._mise import local_mise_tools, mise_file_listing
from tests.utils.runs import Run

LISTING = "mise list --local --current --json"
ENABLE = "mise settings add --local idiomatic_version_file_enable_tools rust"
SETTING = '[settings]\nidiomatic_version_file_enable_tools = ["rust"]\n'
CARGO_TOOLS = [
    "mise use 'cargo:cargo-audit'",
    "mise use 'cargo:cargo-sort'",
    "mise use 'cargo:cargo-tarpaulin'",
]
# in the order mise prefers them
CONFIGS = ("mise.local.toml", ".mise.toml", "mise.toml", ".config/mise.toml")
RUST_KEYS = {"rust", "core:rust"}


def _rust_config() -> Path | None:
    for config in map(Path, CONFIGS):
        if (
            config.exists()
            and RUST_KEYS & tomllib.loads(config.read_text()).get("tools", {}).keys()
        ):
            return config
    return None


class SubfolderSpace(RustSpace):
    rust_project_dir = "rust"


class FakeMise:
    def __init__(
        self, pin_folder: str | None = None, *, refuses: bool = False, edits: bool = True
    ) -> None:
        self.pin_folder = pin_folder
        self.refuses = refuses
        self.edits = edits
        self.setting_on = False
        self.runs: list[Run] = []

    def run(self, cmd: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        cwd = kwargs.get("cwd")
        self.runs.append(Run(cmd, cwd, env=kwargs.get("env")))
        self.setting_on |= cmd == ENABLE
        if cmd.startswith("mise unuse --path ") and self.edits:
            Path(cmd.split()[3]).write_text("")
        if cmd != LISTING:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if self.refuses:
            raise typer.Exit(1)
        reads_pins = self.setting_on or "MISE_IDIOMATIC_VERSION_FILE_ENABLE_TOOLS" in (
            kwargs.get("env") or {}
        )
        pinned = reads_pins and self.pin_folder == (cwd or ".")
        listed: dict[str, list[object]] = {"rust": []} if pinned else {}
        # mise names only the file that wins, and calls core:rust rust
        if (config := _rust_config()) is not None:
            listed["rust"] = [{"source": {"type": "mise.toml", "path": str(config.absolute())}}]
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(listed), stderr="")

    @property
    def changes(self) -> list[Run]:
        shown = ("mise use 'rust'", "mise use 'cargo:", "mise install", ENABLE)
        return [run for run in self.runs if run.cmd.startswith(shown)]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "rust").mkdir()
    (tmp_path / "mise.toml").write_text('[tools]\njq = "1"\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("shutil.which", lambda name, *_, **__: f"/bin/{name}")
    for module in ("bakelib.utils._mise", "bakelib.spaces.rust.space"):
        monkeypatch.setattr(f"{module}.local_mise_tools", local_mise_tools)
    monkeypatch.setattr("bakelib.spaces.rust.space.mise_file_listing", mise_file_listing)
    return tmp_path


def _use(monkeypatch: pytest.MonkeyPatch, mise: FakeMise) -> FakeMise:
    monkeypatch.setattr(Context, "run", lambda _ctx, cmd, **kwargs: mise.run(cmd, **kwargs))
    return mise


def _setup_dev(repo: Path, space: RustSpace) -> None:
    with context(chdir=repo, dry_run=True):
        space.setup_dev(no_tiers=True, include=["mise-tools"])


def test_a_pinned_rust_is_installed_before_the_cargo_tools_and_not_added(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise(pin_folder="."))

    _setup_dev(repo, RustSpace())

    assert [run.cmd for run in mise.changes] == [
        ENABLE,
        "mise install",
        *CARGO_TOOLS,
        "mise install",
    ]


def test_without_a_pin_rust_is_added_before_the_cargo_tools(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise())

    _setup_dev(repo, RustSpace())

    assert [run.cmd for run in mise.changes] == [
        ENABLE,
        "mise use 'rust'",
        *CARGO_TOOLS,
        "mise install",
    ]


def test_a_pin_in_the_project_folder_is_installed_from_that_folder(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise(pin_folder="rust"))

    _setup_dev(repo, SubfolderSpace())

    assert mise.changes == [
        Run(ENABLE),
        Run("mise install", "rust"),
        *map(Run, CARGO_TOOLS),
        Run("mise install"),
        # the root install drops the folder's rust from mise.lock; only naming it adds it back
        Run("mise install rust", "rust"),
    ]


@pytest.mark.parametrize(
    ("config", "enables"),
    [
        (SETTING, False),
        ('[settings]\nidiomatic_version_file_enable_tools = ["node"]\n', True),
        (None, True),
    ],
    ids=["set", "set-for-another-tool", "no-config"],
)
def test_the_version_file_setting_is_added_unless_it_lists_rust(
    config: str | None, enables: bool, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "mise.toml").unlink()
    if config is not None:
        (repo / "mise.toml").write_text(config)
    mise = _use(monkeypatch, FakeMise(pin_folder="."))

    _setup_dev(repo, RustSpace())

    assert (ENABLE in [run.cmd for run in mise.runs]) is enables


PIN = '[toolchain]\nchannel = "1.89.0"\n'
UNUSE = "mise unuse --path mise.toml rust"


@pytest.mark.parametrize("folder", [".", "rust"])
def test_a_rust_latest_that_would_beat_the_pin_is_removed_first(
    folder: str, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "mise.toml").write_text('[tools]\nrust = "latest"\n')
    (repo / folder / "rust-toolchain.toml").write_text(PIN)
    mise = _use(monkeypatch, FakeMise(pin_folder=folder))

    _setup_dev(repo, RustSpace() if folder == "." else SubfolderSpace())

    ran = [run.cmd for run in mise.runs]
    assert [cmd for cmd in ran if cmd != LISTING][:2] == [UNUSE, ENABLE]
    assert ran.count(UNUSE) == 1
    assert "mise use 'rust'" not in ran
    # a pin in a subfolder also goes back into mise.lock
    assert (mise.runs[-1] == Run("mise install rust", "rust")) is (folder == "rust")


def test_a_rust_latest_is_removed_from_every_config_of_the_repo(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / ".config").mkdir()
    for config in CONFIGS:
        (repo / config).write_text('[tools]\n"core:rust" = "latest"\n')
    (repo / "rust-toolchain.toml").write_text(PIN)
    mise = _use(monkeypatch, FakeMise(pin_folder="."))

    _setup_dev(repo, RustSpace())

    assert [run.cmd for run in mise.runs if run.cmd.startswith("mise unuse")] == [
        f"mise unuse --path {config} rust" for config in CONFIGS
    ]


@pytest.mark.parametrize("file", ["rust-toolchain.toml", ".tool-versions"])
def test_a_rust_from_another_kind_of_file_stays(
    file: str, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / ".tool-versions").write_text("rust latest\n")
    (repo / "rust-toolchain.toml").write_text(PIN)
    monkeypatch.setattr(
        "bakelib.spaces.rust.space.mise_file_listing", lambda _ctx, _tool: Path(file)
    )
    mise = _use(monkeypatch, FakeMise(pin_folder="."))

    _setup_dev(repo, RustSpace())

    assert not [run.cmd for run in mise.runs if run.cmd.startswith("mise unuse")]


def test_a_dry_run_shows_the_removal_once(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (repo / "mise.toml").write_text('[tools]\nrust = "latest"\n')
    (repo / "rust-toolchain.toml").write_text(PIN)
    mise = _use(monkeypatch, FakeMise(pin_folder=".", edits=False))

    _setup_dev(repo, RustSpace())

    assert [run.cmd for run in mise.runs].count(UNUSE) == 1


@pytest.mark.parametrize(
    ("config", "entry", "shown"),
    [
        ("mise.toml", 'rust = "1.88.0"', "rust = '1.88.0'"),
        ("mise.toml", 'rust = ["latest", "1.88.0"]', "rust = ['latest', '1.88.0']"),
        ("mise.toml", 'rust = { version = "latest", profile = "minimal" }', "'version': 'latest'"),
        ("mise.toml", '"core:rust" = "1.88.0"', "core:rust = '1.88.0'"),
        ("mise.toml", 'rust = "latest"\n"core:rust" = "1.88.0"', "core:rust = '1.88.0'"),
        ("mise.local.toml", 'rust = "1.88.0"', "rust = '1.88.0'"),
    ],
    ids=["version", "list", "options", "core", "both-keys", "local-file"],
)
def test_another_rust_beside_the_pin_stops_before_any_change(
    config: str,
    entry: str,
    shown: str,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (repo / config).write_text(f"[tools]\n{entry}\n")
    (repo / "rust" / "rust-toolchain.toml").write_text(PIN)
    mise = _use(monkeypatch, FakeMise(pin_folder="rust"))

    with pytest.raises(typer.Exit):
        _setup_dev(repo, SubfolderSpace())

    assert {run.cmd for run in mise.runs} == {LISTING}
    err = " ".join(strip_ansi(capsys.readouterr().err).split())
    for part in (config, shown, "rust/rust-toolchain.toml", "1.89.0"):
        assert part in err


@pytest.mark.parametrize(
    "pin",
    [None, '[toolchain]\ncomponents = ["clippy"]\n', "", "not toml"],
    ids=["no-file", "no-channel", "empty", "broken"],
)
def test_without_a_pinned_channel_the_listed_rust_stays(
    pin: str | None, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "mise.toml").write_text('[tools]\nrust = "latest"\n')
    if pin is not None:
        (repo / "rust-toolchain.toml").write_text(pin)
    mise = _use(monkeypatch, FakeMise(pin_folder="."))

    _setup_dev(repo, RustSpace())

    assert UNUSE not in [run.cmd for run in mise.runs]


@pytest.mark.parametrize(
    ("folder", "files", "warns"),
    [
        (".", ["rust-toolchain"], True),
        ("rust", ["rust/rust-toolchain"], True),
        ("rust", ["rust-toolchain"], True),
        (".", ["rust-toolchain", "rust-toolchain.toml"], False),
        (".", [], False),
    ],
    ids=["root", "subfolder", "above-the-subfolder", "beside-the-toml", "no-pin"],
)
def test_a_pin_only_in_the_legacy_file_warns_that_mise_does_not_read_it(
    folder: str,
    files: list[str],
    warns: bool,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for file in files:
        (repo / file).write_text(PIN)
    _use(monkeypatch, FakeMise())

    _setup_dev(repo, RustSpace() if folder == "." else SubfolderSpace())

    err = " ".join(strip_ansi(capsys.readouterr().err).split())
    assert (f"mise does not read {files[0] if files else ''}," in err) is warns
    assert ("rename the file to rust-toolchain.toml" in err) is warns


def test_a_config_mise_refuses_stops_setup_dev_before_it_changes_anything(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "mise.toml").write_text(f'{SETTING}[env]\nFOO = "bar"\n')
    mise = _use(monkeypatch, FakeMise(pin_folder=".", refuses=True))

    with pytest.raises(typer.Exit):
        _setup_dev(repo, RustSpace())

    assert [run.cmd for run in mise.runs] == [LISTING]
    assert "MISE_TRUSTED_CONFIG_PATHS" not in (mise.runs[0].env or {})


def test_update_runs_rustup_in_the_project_folder_where_mise_finds_its_version(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise(pin_folder="rust"))

    with context(chdir=repo, dry_run=True):
        SubfolderSpace().update(no_tiers=True, include=["mise-upgrade", "rustup"])

    assert {run.cwd for run in mise.runs if run.cmd.startswith("rustup ")} == {"rust"}
    assert mise.changes[-1] == Run("mise install rust", "rust")


def test_update_locks_a_subfolder_pin_again_after_the_migrations(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise(pin_folder="rust"))
    mise.setting_on = True
    monkeypatch.setattr(RustSpace, "_apply_pending_migrations", lambda _: mise.run("migrations"))

    with context(chdir=repo, dry_run=True):
        SubfolderSpace().post_update(no_tiers=True, include=["apply-migrations"])

    ran = [run for run in mise.runs if run.cmd != LISTING]
    assert ran == [Run("migrations"), Run("mise install rust", "rust")]


def test_update_locks_a_subfolder_pin_again_after_the_release_age_line(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise(pin_folder="rust"))
    mise.setting_on = True

    with context(chdir=repo, dry_run=True):
        SubfolderSpace().post_update(no_tiers=True, include=["release-age"])

    assert Run("mise lock") in mise.runs
    assert mise.runs[-1] == Run("mise install rust", "rust")


def test_update_installs_no_rust_that_the_project_folder_does_not_list(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mise = _use(monkeypatch, FakeMise(pin_folder="rust"))

    with context(chdir=repo, dry_run=True):
        SubfolderSpace().post_update(no_tiers=True, include=["apply-migrations"])

    assert mise.changes == []
