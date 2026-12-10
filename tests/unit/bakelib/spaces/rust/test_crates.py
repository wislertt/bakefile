"""Tests for the CratesPublisher error classification."""

import subprocess
from pathlib import Path

import pytest

from bake import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.rust.crates import CratesPublisher


def _result(returncode: int, stderr: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout="", stderr=stderr)


class TestIsAlreadyExistsError:
    """Tests for CratesPublisher._is_already_exists_error."""

    def test_detects_single_line_already_exists_error(self) -> None:
        publisher = CratesPublisher("crates")
        stderr = "error: failed to publish\ncaused by: crate `bake` already exists on crates.io\n"

        assert publisher._is_already_exists_error(_result(1, stderr)) is True

    def test_detects_wrapped_already_exists_error(self) -> None:
        publisher = CratesPublisher("crates")
        stderr = "error: failed to publish\ncaused by: crate `bake` already exists\non crates.io\n"

        assert publisher._is_already_exists_error(_result(1, stderr)) is True

    def test_ignores_auth_failure(self) -> None:
        publisher = CratesPublisher("crates")
        stderr = "error: failed to publish\n  status 403 Forbidden\n"

        assert publisher._is_already_exists_error(_result(1, stderr)) is False

    def test_ignores_clean_success(self) -> None:
        publisher = CratesPublisher("crates")
        stderr = "    Publishing bake v0.1.0\n    Uploaded bake v0.1.0\n"

        assert publisher._is_already_exists_error(_result(0, stderr)) is False


class TestPrePublishSetup:
    @pytest.fixture
    def stale(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        folder = tmp_path / "target/package"
        folder.mkdir(parents=True)
        (folder / "old").write_text("stale")
        monkeypatch.chdir(tmp_path)
        return folder

    def test_dry_run_keeps_the_folder(self, stale: Path, capsys: pytest.CaptureFixture) -> None:
        ctx = context(chdir=stale.parent, dry_run=True)
        with ctx:
            CratesPublisher._pre_publish_setup(ctx)

        assert (stale / "old").exists()
        assert "Would remove target/package" in strip_ansi(capsys.readouterr().out)

    def test_removes_the_folder(self, stale: Path) -> None:
        ctx = context(chdir=stale.parent)
        with ctx:
            CratesPublisher._pre_publish_setup(ctx)

        assert not stale.exists()
