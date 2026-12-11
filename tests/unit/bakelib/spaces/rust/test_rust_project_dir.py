from pathlib import Path

import pytest

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.rust import RustSpace
from tests.utils.runs import Run

_CRATE_CARGO_TOML = """\
[package]
name = "member"
version = "1.2.3"
"""

_RUST_LINT_STEPS = ["cargo-sort", "cargo-fmt", "clippy"]


class SubfolderSpace(RustSpace):
    rust_project_dir = "rust"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "rust").mkdir()
    (tmp_path / "rust" / "Cargo.toml").write_text(_CRATE_CARGO_TOML)
    (tmp_path / "rust" / "Cargo.lock").write_text("version = 4\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _cargo_runs(runs: list[Run]) -> list[Run]:
    return [run for run in runs if run.cmd.startswith(("cargo", "rustc", "rustup run"))]


class TestSubfolderCrate:
    def test_lint_runs_cargo_in_the_project_folder(self, project: Path, runs: list[Run]) -> None:
        with context(chdir=project, dry_run=True):
            SubfolderSpace().lint(no_tiers=True, include=_RUST_LINT_STEPS)

        assert len(runs) == len(_RUST_LINT_STEPS)
        assert {run.cwd for run in runs} == {"rust"}

    def test_update_runs_cargo_and_the_version_check_in_the_project_folder(
        self, project: Path, runs: list[Run]
    ) -> None:
        with context(chdir=project, dry_run=True):
            SubfolderSpace().update(no_tiers=True, include=["cargo-update", "rust-version-check"])

        assert sorted(_cargo_runs(runs), key=lambda run: run.cmd) == [
            Run("cargo update", "rust"),
            Run("rustc --version", "rust"),
            Run("rustup run stable rustc --version", "rust"),
        ]

    def test_reads_the_project_version_and_name(self, project: Path) -> None:
        with context(chdir=project):
            space = SubfolderSpace()

            assert (space._version, space._package_name) == ("1.2.3", "member")

    def test_sets_the_version_in_the_project_manifest(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with context(chdir=project):
            SubfolderSpace().version("9.9.9")

        assert 'version = "9.9.9"' in (project / "rust" / "Cargo.toml").read_text()
        assert "rust/Cargo.toml: update member version 1.2.3 => 9.9.9" in strip_ansi(
            capsys.readouterr().out
        )

    def test_ci_caches_the_project_target_and_hashes_its_lockfile(self, project: Path) -> None:
        with context(chdir=project):
            space = SubfolderSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert "rust/target" in paths
        assert "target" not in paths
        assert "rust/Cargo.lock" in key_files
        assert "Cargo.lock" not in key_files

    def test_ci_finds_a_workspace_lockfile_above_the_project_folder(self, project: Path) -> None:
        (project / "rust" / "Cargo.lock").unlink()
        (project / "Cargo.lock").write_text("version = 4\n")

        with context(chdir=project):
            space = SubfolderSpace()
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert "target" in paths
        assert "rust/target" not in paths
        assert "Cargo.lock" in key_files


class TestDefaultProjectFolder:
    def test_runs_cargo_at_the_bakebook_root(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runs: list[Run]
    ) -> None:
        (tmp_path / "Cargo.toml").write_text(_CRATE_CARGO_TOML)
        monkeypatch.chdir(tmp_path)

        with context(chdir=tmp_path, dry_run=True):
            space = RustSpace()
            space.lint(no_tiers=True, include=_RUST_LINT_STEPS)
            space.update(no_tiers=True, include=["cargo-update"])
            paths, key_files = space._get_ci_cache_paths(), space._get_ci_cache_key_files()

        assert {run.cwd for run in runs} == {None}
        assert "target" in paths
        assert "Cargo.lock" in key_files
