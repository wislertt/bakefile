from pathlib import Path

import pytest

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.rust import RustSpace

_WORKSPACE_CARGO_TOML = """\
[workspace]
resolver = "3"
members = ["rust"]

[workspace.package]
version = "2.0.0"
edition = "2024"

[workspace.dependencies]
serde = { version = "1.0.0" }
"""

_MEMBER_CARGO_TOML = """\
[package]
name = "member"
version = "1.2.3"
edition.workspace = true

[dependencies]
serde = { version = "1.0.0" }
"""

_INHERITING_MEMBER_CARGO_TOML = """\
[package]
name = "member"
version.workspace = true
edition.workspace = true
"""


class MemberSpace(RustSpace):
    rust_project_dir = "rust"


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "Cargo.toml").write_text(_WORKSPACE_CARGO_TOML)
    (tmp_path / "rust").mkdir()
    (tmp_path / "rust" / "Cargo.toml").write_text(_MEMBER_CARGO_TOML)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def inheriting(workspace: Path) -> Path:
    (workspace / "rust" / "Cargo.toml").write_text(_INHERITING_MEMBER_CARGO_TOML)
    return workspace


class TestCrateUnderAVirtualRoot:
    def test_reads_the_crate_version_and_name(self, workspace: Path) -> None:
        with context(chdir=workspace):
            space = MemberSpace()

            assert (space._version, space._package_name) == ("1.2.3", "member")

    def test_sets_the_crate_version(self, workspace: Path) -> None:
        with context(chdir=workspace):
            MemberSpace().version("9.9.9")

        assert (workspace / "rust" / "Cargo.toml").read_text() == _MEMBER_CARGO_TOML.replace(
            'version = "1.2.3"', 'version = "9.9.9"'
        )
        assert (workspace / "Cargo.toml").read_text() == _WORKSPACE_CARGO_TOML

    def test_the_virtual_root_itself_is_a_clear_error(self, workspace: Path) -> None:
        with context(chdir=workspace), pytest.raises(ValueError, match=r"has no \[package\]"):
            _ = RustSpace()._version


class TestCrateInheritingTheWorkspaceVersion:
    def test_reads_the_workspace_version(self, inheriting: Path) -> None:
        with context(chdir=inheriting):
            assert MemberSpace()._version == "2.0.0"

    def test_sets_the_workspace_version(
        self, inheriting: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with context(chdir=inheriting):
            MemberSpace().version("9.9.9")

        assert (inheriting / "rust" / "Cargo.toml").read_text() == _INHERITING_MEMBER_CARGO_TOML
        assert (inheriting / "Cargo.toml").read_text() == _WORKSPACE_CARGO_TOML.replace(
            'version = "2.0.0"', 'version = "9.9.9"'
        )
        assert "✓ Cargo.toml: update member version 2.0.0 => 9.9.9" in strip_ansi(
            capsys.readouterr().err
        )

    def test_dry_run_leaves_the_manifests_unchanged(
        self, inheriting: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with context(chdir=inheriting, dry_run=True):
            MemberSpace().version("9.9.9")

        assert (inheriting / "rust" / "Cargo.toml").read_text() == _INHERITING_MEMBER_CARGO_TOML
        assert (inheriting / "Cargo.toml").read_text() == _WORKSPACE_CARGO_TOML
        assert "Would set version 9.9.9 in Cargo.toml" in strip_ansi(capsys.readouterr().err)

    def test_a_root_package_inherits_from_its_own_workspace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "Cargo.toml").write_text(_INHERITING_MEMBER_CARGO_TOML + _WORKSPACE_CARGO_TOML)
        monkeypatch.chdir(tmp_path)

        with context(chdir=tmp_path):
            space = RustSpace()
            assert space._version == "2.0.0"
            space.version("9.9.9")

        assert 'version = "9.9.9"\nedition = "2024"' in (tmp_path / "Cargo.toml").read_text()

    def test_a_workspace_above_the_bakebook_is_named_by_its_full_path(
        self, inheriting: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        crate = inheriting / "rust"
        monkeypatch.chdir(crate)

        with context(chdir=crate, dry_run=True):
            RustSpace().version("9.9.9")

        manifest = (inheriting / "Cargo.toml").resolve().as_posix()
        assert f"Would set version 9.9.9 in {manifest}" in strip_ansi(capsys.readouterr().err)


class TestNoVersion:
    def test_no_workspace_above_is_a_clear_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "rust").mkdir()
        (tmp_path / "rust" / "Cargo.toml").write_text(_INHERITING_MEMBER_CARGO_TOML)
        monkeypatch.chdir(tmp_path)

        with (
            context(chdir=tmp_path),
            pytest.raises(ValueError, match=r"no Cargo\.toml at or above"),
        ):
            _ = MemberSpace()._version

    def test_a_workspace_without_a_version_is_a_clear_error(self, inheriting: Path) -> None:
        (inheriting / "Cargo.toml").write_text('[workspace]\nmembers = ["rust"]\n')

        with (
            context(chdir=inheriting),
            pytest.raises(ValueError, match=r"Cargo.toml sets no version in \[workspace.package\]"),
        ):
            _ = MemberSpace()._version

    def test_a_crate_without_a_version_is_a_clear_error(self, workspace: Path) -> None:
        (workspace / "rust" / "Cargo.toml").write_text('[package]\nname = "member"\n')

        with (
            context(chdir=workspace),
            pytest.raises(ValueError, match=r"rust/Cargo.toml sets no version in \[package\]"),
        ):
            _ = MemberSpace()._version

    def test_a_version_it_cannot_rewrite_is_a_clear_error(self, workspace: Path) -> None:
        manifest = 'package = { name = "member", version = "1.2.3" }\n'
        (workspace / "rust" / "Cargo.toml").write_text(manifest)

        with context(chdir=workspace), pytest.raises(ValueError, match="has no version"):
            MemberSpace().version("9.9.9")
