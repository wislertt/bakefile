from pathlib import Path

import pytest

from bake import Context, context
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
        self, project: Path, capsys: pytest.CaptureFixture, runs: list[Run]
    ) -> None:
        with context(chdir=project):
            SubfolderSpace().version("9.9.9")

        assert 'version = "9.9.9"' in (project / "rust" / "Cargo.toml").read_text()
        assert "✓ rust/Cargo.toml: update member version 1.2.3 => 9.9.9" in strip_ansi(
            capsys.readouterr().err
        )
        assert runs == [Run("cargo update --workspace", "rust")]

    def test_setting_the_version_without_a_lockfile_runs_no_cargo(
        self, project: Path, runs: list[Run]
    ) -> None:
        (project / "rust" / "Cargo.lock").unlink()

        with context(chdir=project):
            SubfolderSpace().version("9.9.9")

        assert runs == []

    def test_a_failed_relock_leaves_the_manifest_at_its_old_version(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fail(*_args: object, **_kwargs: object) -> None:
            raise RuntimeError("cargo failed")

        monkeypatch.setattr(Context, "run", fail)

        with context(chdir=project):
            space = SubfolderSpace()
            with pytest.raises(RuntimeError), space._version_bump_context("9.9.9"):
                pass

        assert (project / "rust" / "Cargo.toml").read_text() == _CRATE_CARGO_TOML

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


class TestReleaseAgeFolder:
    # cargo reads .cargo/config.toml from its own folder up, so a run at the root misses a member's
    @pytest.mark.parametrize(
        ("bakebook_folder", "root_manifest", "folder"),
        [
            (".", '[workspace]\nmembers = ["rust"]\n', "."),
            (".", '[package]\nname = "other"\nversion = "1.0.0"\n', "rust"),
            (".", None, "rust"),
            ("rust", '[workspace]\nmembers = ["rust"]\n', "rust"),
        ],
        ids=["workspace", "no-workspace", "no-manifest-above", "workspace-above-the-bakebook"],
    )
    def test_the_line_goes_to_the_workspace_root_within_the_bakebook_folder(
        self,
        bakebook_folder: str,
        root_manifest: str | None,
        folder: str,
        project: Path,
        monkeypatch: pytest.MonkeyPatch,
        runs: list[Run],
    ) -> None:
        if root_manifest is not None:
            (project / "Cargo.toml").write_text(root_manifest)
        monkeypatch.chdir(project / bakebook_folder)
        project_dir = "rust" if bakebook_folder == "." else "."
        attrs = {"rust_project_dir": project_dir, "release_age_days": 1}
        space = type("ReleaseAgeSpace", (RustSpace,), attrs)()

        with context(chdir=project / bakebook_folder):
            space.setup_dev(no_tiers=True, include=["release-age"])
            space.lint(no_tiers=True, include=["release-age"])

        written = list(project.rglob(".cargo/config.toml"))
        assert written == [project / folder / ".cargo" / "config.toml"]
        assert runs == [
            Run("cargo update --workspace", None if project_dir == "." else project_dir)
        ]
