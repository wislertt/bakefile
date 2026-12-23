import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from bake import Context
from bakelib.spaces.rust import RustSpace
from bakelib.spaces.rust._migrations import RemoveMiseRustup
from bakelib.utils._mise import mise_file_listing

LISTING = "mise list --local --current --json"
RUSTUP = "aqua:rust-lang/rustup"
OTHER_RUST_TOOLS = ["aqua:cargo-bins/cargo-binstall", "cargo:cargo-sort", "rust"]


class FakeMise:
    def __init__(self, *files: Path, tool: str = RUSTUP, edits: bool = True) -> None:
        self.files = list(files)
        self.tool = tool
        self.edits = edits
        self.changes: list[str] = []

    def run(self, cmd: str, **_: Any) -> subprocess.CompletedProcess[str]:
        if cmd != LISTING:
            self.changes.append(cmd)
            if self.edits:
                self.files.pop(0)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        # mise names only the file that wins
        listed: dict[str, list[object]] = {tool: [] for tool in OTHER_RUST_TOOLS}
        if self.files:
            listed[self.tool] = [{"source": {"type": "mise.toml", "path": str(self.files[0])}}]
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(listed), stderr="")


class TestRemoveMiseRustup:
    @pytest.fixture(autouse=True)
    def repo(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        repo = tmp_path / "repo"
        repo.mkdir()
        monkeypatch.chdir(repo)
        monkeypatch.setattr("bakelib.spaces.rust._migrations.mise_file_listing", mise_file_listing)
        monkeypatch.setattr("bakelib.utils._mise.shutil.which", lambda name: f"/bin/{name}")
        return repo

    @staticmethod
    def _use(monkeypatch: pytest.MonkeyPatch, mise: FakeMise) -> FakeMise:
        monkeypatch.setattr(Context, "run", lambda _ctx, cmd, **kwargs: mise.run(cmd, **kwargs))
        return mise

    @pytest.mark.parametrize(
        ("file", "applies"),
        [
            (".mise.toml", True),
            ("mise.local.toml", True),
            (".config/mise.toml", True),
            ("../mise.toml", False),
            (None, False),
        ],
    )
    def test_applies_while_a_config_of_the_repo_lists_rustup(
        self,
        file: str | None,
        applies: bool,
        repo: Path,
        mock_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._use(monkeypatch, FakeMise(*([(repo / file).resolve()] if file else [])))

        assert RemoveMiseRustup().check(mock_ctx) is applies

    def test_a_rustup_with_options_counts(
        self, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._use(monkeypatch, FakeMise(repo / "mise.toml", tool=f"{RUSTUP}[bin=rustup]"))

        assert RemoveMiseRustup().check(mock_ctx)

    def test_apply_edits_each_config_of_the_repo_and_no_parent(
        self, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = [repo / "mise.local.toml", repo / ".mise.toml", repo.parent / "mise.toml"]
        mise = self._use(monkeypatch, FakeMise(*files))

        RemoveMiseRustup().apply(mock_ctx)

        assert mise.changes == [
            f"mise unuse --path mise.local.toml {RUSTUP}",
            f"mise unuse --path .mise.toml {RUSTUP}",
        ]

    def test_apply_edits_a_config_once_when_mise_still_lists_it(
        self, repo: Path, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # as in a dry run
        mise = self._use(monkeypatch, FakeMise(repo / "mise.toml", edits=False))

        RemoveMiseRustup().apply(mock_ctx)

        assert mise.changes == [f"mise unuse --path mise.toml {RUSTUP}"]

    def test_without_mise_nothing_applies(
        self, mock_ctx: Context, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.utils._mise.shutil.which", lambda _name: None)

        assert not RemoveMiseRustup().check(mock_ctx)


def test_a_rust_space_ships_the_migration() -> None:
    migrations = RustSpace().collect_migrations()

    assert isinstance(migrations["remove-mise-rustup"], RemoveMiseRustup)
    assert "migrate-prettier-config" in migrations
