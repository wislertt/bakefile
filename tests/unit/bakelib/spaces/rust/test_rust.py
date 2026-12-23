import subprocess
from pathlib import Path
from unittest import mock

import pytest
import typer

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.rust.space import (
    RustSpace,
    _cleanup_rustup_temp,
    _cleanup_rustup_temp_dirs,
    run_rustup_update,
)

_CARGO_TOML_CONTENT = """\
[package]
name = "test-package"
version = "1.2.3"
"""

INSTALL_ACTIVE = "rustup toolchain install --no-update --no-self-update"
INSTALL_STABLE = "rustup toolchain install stable --no-update --no-self-update"


def test_rust_space_is_base_space() -> None:
    assert issubclass(RustSpace, BaseSpace)


class TestRustSpace:
    def test_lint_skips_clippy_by_default(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = RustSpace()
        with mock_ctx:
            space.lint()
        captured = capsys.readouterr()
        assert "cargo sort" in captured.err
        assert "cargo +nightly fmt" in captured.err
        assert "cargo +nightly clippy" not in captured.err

    def test_lint_slow_adds_clippy(self, mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
        space = RustSpace()
        with mock_ctx:
            space.lint(slow=1)
        captured = capsys.readouterr()
        assert "cargo +nightly clippy --all-targets --all-features" in captured.err
        assert "cargo +nightly check" not in captured.err

    def test_update_runs_rustup_and_cargo_update(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        space = RustSpace()
        with mock_ctx:
            space.update()
        captured = capsys.readouterr()
        assert "rustup update" in captured.err
        assert "cargo update" in captured.err

    def test_get_required_cli_tools_includes_rustup_and_cargo(self) -> None:
        space = RustSpace()
        tools = space._get_required_cli_tools()
        assert "rustup" in tools
        assert "cargo" in tools

    def test_package_name_returns_cargo_package_name(self, tmp_path: Path) -> None:
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text(_CARGO_TOML_CONTENT)

        space = RustSpace()
        with mock.patch("bakelib.spaces.rust.space.Path", return_value=cargo_toml):
            assert space._package_name == "test-package"

    def test_version_returns_cargo_version(self, tmp_path: Path) -> None:
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text(_CARGO_TOML_CONTENT)

        space = RustSpace()
        with mock.patch("bakelib.spaces.rust.space.Path", return_value=cargo_toml):
            assert space._version == "1.2.3"

    def test_set_version_updates_cargo_toml(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mock_ctx: Context
    ) -> None:
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text(_CARGO_TOML_CONTENT)

        space = RustSpace()
        monkeypatch.chdir(tmp_path)

        with mock_ctx:
            mock_ctx.obj.dry_run = False
            space._set_version_in_cargo_toml("2.0.0")

        result = cargo_toml.read_text()
        assert 'version = "2.0.0"' in result

    def test_setup_dev_installs_the_toolchain_and_updates_none(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            RustSpace().setup_dev(tier=["tools"])

        err = capsys.readouterr().err
        assert INSTALL_ACTIVE in err
        assert "rustup update" not in err

    @pytest.mark.parametrize(
        ("stderr", "install"),
        [
            ("", INSTALL_ACTIVE),
            (
                "error: override toolchain '1.99' is not installed: the toolchain file",
                INSTALL_ACTIVE,
            ),
            ("error: no active toolchain", INSTALL_STABLE),
        ],
        ids=["pinned", "pinned-but-missing", "no-pin-and-no-default"],
    )
    def test_setup_dev_installs_stable_only_when_rustup_selects_no_toolchain(
        self, real_ctx: Context, stderr: str, install: str
    ) -> None:
        shown = subprocess.CompletedProcess("", 1 if stderr else 0, stdout="", stderr=stderr)
        with real_ctx, mock.patch.object(Context, "run", return_value=shown) as run:
            RustSpace()._setup_rustup()

        assert [call.args[0] for call in run.call_args_list] == [
            "rustup show active-toolchain",
            install,
        ]

    def test_update_installs_the_stable_that_the_version_check_reads(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            RustSpace().update(fast=1)

        err = capsys.readouterr().err
        assert err.index("rustup update") < err.index(INSTALL_STABLE)


class TestCleanupRustupTempDirs:
    def test_tolerates_dir_removed_by_parallel_worker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # xdist workers race on the real ~/.rustup/tmp: another worker's
        # rmtree deletes the dir between our exists() and rmtree (CI flake)
        (tmp_path / ".rustup" / "tmp").mkdir(parents=True)
        (tmp_path / ".rustup" / "downloads").mkdir(parents=True)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setattr(
            "bakelib.spaces.rust.space.shutil.rmtree",
            mock.MagicMock(side_effect=FileNotFoundError(2, "No such file or directory")),
        )

        _cleanup_rustup_temp_dirs()  # must not raise


class TestRunRustupUpdate:
    def _make_result(self, returncode: int = 0, stderr: str = ""):
        return subprocess.CompletedProcess(
            args="rustup update", returncode=returncode, stdout="", stderr=stderr
        )

    def test_timeout_logs_warning(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())

        def mock_run_timeout(*_, **__):
            raise subprocess.TimeoutExpired(cmd="rustup update", timeout=30)

        run_rustup_update(mock_run_timeout, timeout=0.1, max_attempts=1)

        captured = capsys.readouterr()
        assert "`rustup update` timed out after 1 attempts" in strip_ansi(captured.err)

    def test_precleans_temp_dirs_before_first_attempt(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cleanup = mock.MagicMock()
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", cleanup)

        run_rustup_update(lambda *_, **__: self._make_result(), timeout=0.1, max_attempts=1)

        cleanup.assert_called_once()

    def test_error_66_reinstalls_last_toolchain_and_retries(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())
        stderr = (
            "info: syncing channel updates for stable-aarch64-apple-darwin\n"
            "info: syncing channel updates for nightly-aarch64-apple-darwin\n"
            "error: could not rename 'component' file to 'share/man': "
            "Directory not empty (os error 66)\n"
        )
        calls: list[str] = []

        def mock_run(cmd, *_, **__):
            calls.append(cmd)
            if cmd == "rustup update":
                if "rustup toolchain uninstall" in "\n".join(calls):
                    return self._make_result(returncode=0)
                return self._make_result(returncode=1, stderr=stderr)
            return self._make_result(returncode=0)

        run_rustup_update(mock_run, timeout=0.1, max_attempts=1)

        assert calls.count("rustup update") == 2
        assert "rustup toolchain uninstall nightly-aarch64-apple-darwin" in calls
        install_cmd = next(c for c in calls if c.startswith("rustup toolchain install"))
        assert "nightly-aarch64-apple-darwin" in install_cmd
        assert "--profile minimal" in install_cmd
        assert "--component clippy" in install_cmd
        captured = capsys.readouterr()
        assert "os error 66" in strip_ansi(captured.err)

    def test_error_66_only_reinstalls_last_synced_toolchain(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())
        stderr = (
            "info: syncing channel updates for stable-aarch64-apple-darwin\n"
            "info: syncing channel updates for nightly-aarch64-apple-darwin\n"
            "error: Directory not empty (os error 66)\n"
        )
        calls: list[str] = []

        def mock_run(cmd, *_, **__):
            calls.append(cmd)
            if cmd == "rustup update":
                if any(c.startswith("rustup toolchain uninstall") for c in calls):
                    return self._make_result(returncode=0)
                return self._make_result(returncode=1, stderr=stderr)
            return self._make_result(returncode=0)

        run_rustup_update(mock_run, timeout=0.1, max_attempts=1)

        assert not any(
            c.startswith("rustup toolchain uninstall stable-aarch64-apple-darwin") for c in calls
        )

    def test_error_66_repair_then_timeout_logs_warning(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())
        stderr = "info: syncing channel updates for nightly-aarch64-apple-darwin\n"
        stderr += "error: Directory not empty (os error 66)\n"
        calls: list[str] = []

        def mock_run(cmd, *_, **__):
            calls.append(cmd)
            if cmd == "rustup update":
                if any(c.startswith("rustup toolchain uninstall") for c in calls):
                    raise subprocess.TimeoutExpired(cmd=cmd, timeout=0.1)
                return self._make_result(returncode=1, stderr=stderr)
            return self._make_result(returncode=0)

        run_rustup_update(mock_run, timeout=0.1, max_attempts=1)

        assert calls.count("rustup update") == 2
        captured = capsys.readouterr()
        assert "timed out after 1 attempts" in strip_ansi(captured.err)

    def test_error_66_persists_raises_exit(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())
        stderr = "info: syncing channel updates for nightly-aarch64-apple-darwin\n"
        stderr += "error: Directory not empty (os error 66)\n"
        calls: list[str] = []

        def mock_run(cmd, *_, **__):
            calls.append(cmd)
            if cmd == "rustup update":
                return self._make_result(returncode=1, stderr=stderr)
            return self._make_result(returncode=0)

        with pytest.raises(typer.Exit) as exc_info:
            run_rustup_update(mock_run, timeout=0.1, max_attempts=1)

        assert exc_info.value.exit_code == 1
        assert calls.count("rustup update") == 2
        captured = capsys.readouterr()
        assert "failed with exit code 1" in strip_ansi(captured.err)

    def test_other_failure_raises_exit_without_repair(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())

        def mock_run(_cmd, *_, **__):
            return self._make_result(returncode=1, stderr="error: something else\n")

        with pytest.raises(typer.Exit):
            run_rustup_update(mock_run, timeout=0.1, max_attempts=1)

    def test_dry_run_success_returns_without_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", mock.MagicMock())

        run_rustup_update(lambda *_, **__: self._make_result(), timeout=0.1, max_attempts=1)

    def test_cleanup_removes_temp_directories(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Test that _cleanup_rustup_temp removes temp directories."""
        mock_rmtree = mock.MagicMock()
        mock_tmp_path = Path.home() / ".rustup" / "tmp"
        mock_downloads_path = Path.home() / ".rustup" / "downloads"

        # Mock Path.exists to return True for both directories
        def mock_exists(self):
            return self in (mock_tmp_path, mock_downloads_path)

        monkeypatch.setattr(Path, "exists", mock_exists)
        # Mock shutil.rmtree to prevent actual deletion
        monkeypatch.setattr("shutil.rmtree", mock_rmtree)
        # undo the autouse no_rustup_temp_cleanup stub: this test runs the real cleanup
        monkeypatch.setattr(
            "bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", _cleanup_rustup_temp_dirs
        )

        _cleanup_rustup_temp(retry_state=mock.MagicMock())

        # Verify both directories were removed
        assert mock_rmtree.call_count == 2
        mock_rmtree.assert_any_call(mock_tmp_path)
        mock_rmtree.assert_any_call(mock_downloads_path)

        # Verify console logged removals
        captured = capsys.readouterr()
        assert f"Removed {mock_tmp_path}" in captured.out
        assert f"Removed {mock_downloads_path}" in captured.out

    def test_cleanup_skips_nonexistent_directories(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that _cleanup_rustup_temp skips non-existent directories."""
        mock_rmtree = mock.MagicMock()

        # Mock Path.exists to return False for all directories
        def mock_exists(self):
            _ = self
            return False

        monkeypatch.setattr(Path, "exists", mock_exists)
        # Mock shutil.rmtree to prevent actual deletion
        monkeypatch.setattr("shutil.rmtree", mock_rmtree)
        # undo the autouse no_rustup_temp_cleanup stub: this test runs the real cleanup
        monkeypatch.setattr(
            "bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", _cleanup_rustup_temp_dirs
        )

        _cleanup_rustup_temp(retry_state=mock.MagicMock())

        # Verify rmtree was never called
        mock_rmtree.assert_not_called()


class TestDryRun:
    @pytest.fixture
    def rustup_temp_dirs(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        # undo the autouse no_rustup_temp_cleanup stub: these tests run the real cleanup
        monkeypatch.setattr(
            "bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", _cleanup_rustup_temp_dirs
        )
        dirs = [tmp_path / ".rustup" / "tmp", tmp_path / ".rustup" / "downloads"]
        for directory in dirs:
            directory.mkdir(parents=True)
            (directory / "partial").write_text("stale")
        return dirs

    def test_update_keeps_rustup_temp_dirs(
        self, mock_ctx: Context, rustup_temp_dirs: list[Path], capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            RustSpace().update(no_tiers=True, include=["rustup"])

        captured = capsys.readouterr()
        assert all((directory / "partial").exists() for directory in rustup_temp_dirs)
        for directory in rustup_temp_dirs:
            assert f"Would remove {directory.as_posix()}" in strip_ansi(captured.out)
        assert "rustup update" in strip_ansi(captured.err)

    def test_skips_the_retry_wrapper(self, rustup_temp_dirs: list[Path]) -> None:
        calls: list[str] = []

        def run_fn(cmd: str, **_: object) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=0.1)

        with pytest.raises(subprocess.TimeoutExpired):
            run_rustup_update(run_fn, max_attempts=3, dry_run=True)

        assert calls == ["rustup update"]
        assert all((directory / "partial").exists() for directory in rustup_temp_dirs)

    def test_keeps_cargo_toml(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
    ) -> None:
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text(_CARGO_TOML_CONTENT)
        monkeypatch.chdir(tmp_path)

        with mock_ctx:
            RustSpace().version("2.0.0")

        assert cargo_toml.read_text() == _CARGO_TOML_CONTENT
        assert "Would set version 2.0.0 in Cargo.toml" in strip_ansi(capsys.readouterr().out)
