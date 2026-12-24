from pathlib import Path
from unittest import mock

import pytest

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.node import BunSpace, NpmSpace
from bakelib.spaces.python import PythonSpace
from bakelib.spaces.rust import RustSpace
from tests.utils.misc import write_pyproject

_PACKAGE_JSON = """\
{
  "name": "pkg",
  "engines": { "node": ">=20", "version": "ignored" },
  "version"  :  "1.2.3",
  "scripts": {
    "test": "node --test"
  },
  "private": false
}
"""


class SubfolderBunSpace(BunSpace):
    node_project_dir = "nodejs"


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    package = tmp_path / "nodejs"
    package.mkdir()
    (package / "package.json").write_text(_PACKAGE_JSON)
    monkeypatch.chdir(tmp_path)
    return package


class TestPackageJsonVersion:
    def test_reads_package_json_not_git(self, package: Path) -> None:
        with (
            context(chdir=package.parent),
            mock.patch.object(SubfolderBunSpace, "_get_git_version") as git_version,
        ):
            assert SubfolderBunSpace()._version == "1.2.3"

        git_version.assert_not_called()

    def test_sets_only_the_version_value(
        self, package: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with context(chdir=package.parent):
            SubfolderBunSpace().version("2.0.0-rc.1")

        assert (package / "package.json").read_text() == _PACKAGE_JSON.replace(
            '"version"  :  "1.2.3"', '"version"  :  "2.0.0-rc.1"'
        )
        assert "✓ nodejs/package.json: update version 1.2.3 => 2.0.0-rc.1" in strip_ansi(
            capsys.readouterr().err
        )

    def test_writes_the_semver_form(self, package: Path) -> None:
        with context(chdir=package.parent):
            SubfolderBunSpace().version("2.0.0a1")

        assert '"version"  :  "2.0.0-alpha.1"' in (package / "package.json").read_text()

    def test_dry_run_leaves_package_json_unchanged(
        self, package: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with context(chdir=package.parent, dry_run=True):
            SubfolderBunSpace().version("2.0.0")

        assert (package / "package.json").read_text() == _PACKAGE_JSON
        assert "Would set version 2.0.0 in nodejs/package.json" in strip_ansi(
            capsys.readouterr().out
        )

    def test_a_version_that_is_not_a_string_is_a_clear_error(self, package: Path) -> None:
        (package / "package.json").write_text('{"name": "pkg", "version": 1}\n')

        with (
            context(chdir=package.parent),
            pytest.raises(ValueError, match="has no top-level version to set"),
        ):
            SubfolderBunSpace().version("2.0.0")

    @pytest.mark.parametrize("content", [None, '{"name": "app", "private": true}\n'])
    def test_without_a_version_the_version_comes_from_git(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str | None
    ) -> None:
        if content is not None:
            (tmp_path / "package.json").write_text(content)
        monkeypatch.chdir(tmp_path)

        with (
            context(chdir=tmp_path, dry_run=True),
            mock.patch.object(NpmSpace, "_get_git_version", return_value="0.1.0") as git_version,
        ):
            space = NpmSpace()
            assert space._version == "0.1.0"
            space.version("2.0.0")

        git_version.assert_called_once()
        if content is not None:
            assert (tmp_path / "package.json").read_text() == content


class TestMixedBakebook:
    class Everything(RustSpace, PythonSpace, SubfolderBunSpace):
        rust_project_dir = "rust"

        def _get_version_from_pyproject_toml(self) -> str:
            return "1.2.3"

    @pytest.fixture
    def crate(self, package: Path) -> Path:
        crate = package.parent / "rust"
        crate.mkdir()
        (crate / "Cargo.toml").write_text('[package]\nname = "pkg"\nversion = "1.2.3"\n')
        write_pyproject(package.parent)
        return crate

    def test_agrees_when_every_source_has_the_version(self, crate: Path) -> None:
        with context(chdir=crate.parent):
            assert self.Everything()._version == "1.2.3"

    def test_a_package_json_at_another_version_is_a_mismatch(
        self, crate: Path, package: Path
    ) -> None:
        _ = crate
        (package / "package.json").write_text('{"name": "pkg", "version": "1.2.4"}\n')

        with (
            context(chdir=package.parent),
            pytest.raises(ValueError, match=r"Version mismatch: .*package\.json: 1\.2\.4"),
        ):
            _ = self.Everything()._version

    def test_a_mismatch_names_each_file_in_its_project_folder(
        self, crate: Path, package: Path
    ) -> None:
        _ = crate
        (package / "package.json").write_text('{"name": "pkg", "version": "1.2.4"}\n')

        with context(chdir=package.parent), pytest.raises(ValueError) as error:
            _ = self.Everything()._version

        assert str(error.value) == (
            "Version mismatch: rust/Cargo.toml: 1.2.3, pyproject.toml: 1.2.3, "
            "nodejs/package.json: 1.2.4"
        )
