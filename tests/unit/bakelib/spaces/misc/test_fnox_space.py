import os
import shutil
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, ClassVar, get_origin

import pytest
import typer

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import (
    FetchFn,
    FnoxCache,
    FnoxFetchFn,
    MemoryCache,
    SecretUtilsFnoxCacheRegistry,
    SecretUtilsKeyringCacheRegistry,
)
from bakelib.refreshable_cache import fnox as fnox_module
from bakelib.spaces.base import BaseSpace, OptIn, SetupDevSteps
from bakelib.spaces.misc.fnox import FnoxSpace
from tests.utils.stepped import plain_text, step_rows


@pytest.fixture(autouse=True)
def _unset_seed_secret() -> Iterator[None]:
    # setup_fnox exports FNOX_X_TOKEN into os.environ; a leak would skip later prompts
    os.environ.pop("FNOX_X_TOKEN", None)
    yield
    os.environ.pop("FNOX_X_TOKEN", None)


def test_vault_uses_fnox_backends() -> None:
    vault = FnoxSpace().vault()
    assert isinstance(vault, SecretUtilsFnoxCacheRegistry)
    assert vault.backends == [MemoryCache, FnoxCache]
    assert vault.namespace == "bakebook"


def test_base_secret_utils_keeps_keyring() -> None:
    assert get_origin(SecretUtils._cache_registry_cls) is SecretUtilsKeyringCacheRegistry


def test_fnox_space_is_base_space() -> None:
    assert issubclass(FnoxSpace, BaseSpace)


def test_mise_tools_include_age_fnox_and_bws() -> None:
    tools = FnoxSpace()._get_mise_tools()
    assert "age" in tools
    assert "fnox" in tools
    assert "bitwarden-secrets-manager" in tools


def test_required_cli_tools_include_age_fnox_and_bws() -> None:
    tools = FnoxSpace()._get_required_cli_tools()
    assert tools["age"] is None
    assert tools["fnox"] is None
    assert tools["bws"] is None


def test_fnox_age_key_file_field_overrides_everything(tmp_path: Path) -> None:
    key_file = tmp_path / "custom" / "key.txt"
    space = FnoxSpace(fnox_age_key_file=key_file)
    assert space._age_key_file() == key_file


def test_fnox_age_key_file_defaults_to_fnox_config_dir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FNOX_AGE_KEY_FILE", raising=False)
    assert FnoxSpace()._age_key_file() == Path.home() / ".config" / "fnox" / "age.txt"


class TestEnsureAgeKey:
    def test_skips_keygen_when_key_exists(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        key_file = tmp_path / "age.txt"
        key_file.write_text("AGE-SECRET-KEY-1...")
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space._ensure_age_key()
        err = strip_ansi(capsys.readouterr().err)
        assert "age-keygen" not in err
        assert str(key_file) in err

    def test_keygen_runs_when_key_missing(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        key_file = tmp_path / "cfg" / "age.txt"
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space._ensure_age_key()
        err = strip_ansi(capsys.readouterr().err)
        assert "age-keygen" in err
        assert str(key_file) in err
        assert f"age key: {key_file}" in err

    def test_dry_run_does_not_create_key_dir(self, mock_ctx: Context, tmp_path: Path) -> None:
        key_file = tmp_path / "cfg" / "age.txt"
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space._ensure_age_key()
        assert not key_file.parent.exists()


class TestAssertAgeKey:
    def test_success_when_key_exists(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        key_file = tmp_path / "age.txt"
        key_file.write_text("AGE-SECRET-KEY-1...")
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space._assert_age_key()
        err = strip_ansi(capsys.readouterr().err)
        assert str(key_file) in err
        assert "not found" not in err

    def test_error_when_key_missing(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        key_file = tmp_path / "missing.txt"
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space._assert_age_key()
        err = strip_ansi(capsys.readouterr().err)
        assert "not found" in err
        assert "bake setup-fnox" in err


class TestSetupDevSteps:
    def test_setup_dev_ensures_age_key(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        key_file = tmp_path / "cfg" / "age.txt"
        monkeypatch.chdir(tmp_path)
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space.setup_dev(no_tiers=True, include=["fnox-*"])
        err = strip_ansi(capsys.readouterr().err)
        assert "age-keygen" in err


class TestSetupFnoxCommand:
    def test_runs_age_step_and_skips_seed_secrets_when_empty(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, tmp_path: Path
    ) -> None:
        key_file = tmp_path / "age.txt"
        key_file.write_text("AGE-SECRET-KEY-1...")
        space = FnoxSpace(fnox_age_key_file=key_file)
        with mock_ctx:
            space.setup_fnox()
        err = strip_ansi(capsys.readouterr().err)
        assert f"age key: {key_file}" in err


class TestEnsureAgeKeyRealRun:
    def test_creates_key_and_parent_dir_when_not_dry_run(self, tmp_path: Path) -> None:
        _require_real_bins()
        key_file = tmp_path / "cfg" / "age.txt"
        with context(chdir=tmp_path, dry_run=False):
            FnoxSpace(fnox_age_key_file=key_file)._ensure_age_key()
        assert key_file.exists()


def _require_real_bins() -> None:
    assert shutil.which("fnox") is not None, "fnox binary required"
    assert shutil.which("age-keygen") is not None, "age-keygen binary required"


def _patch_fnox_store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # point FnoxCache class overrides at a disposable age key + store
    monkeypatch.chdir(tmp_path)
    key_file = tmp_path / "age.txt"
    subprocess.run(
        ["age-keygen", "-pq=false", "-o", str(key_file)], capture_output=True, check=True
    )
    monkeypatch.setattr(FnoxCache, "age_key_file", key_file)
    monkeypatch.setattr(FnoxCache, "cache_file", tmp_path / "fnox.local.toml")


def _seed_store(value: str = "tok-value-123") -> None:
    cache = FnoxCache(
        key="FNOX_X_TOKEN", namespace="bakebook", fetch_fn=lambda: "", cached_type=str
    )
    cache.set(value)


def _patch_prompt(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.typer.prompt", lambda *_a, **_k: answer)


def _demo_space(age_key_file: Path | None = None) -> FnoxSpace[str | None]:
    class Demo(FnoxSpace[str | None]):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_X_TOKEN": "Tok"}

    return Demo(fnox_age_key_file=age_key_file)


def _forbid_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no_prompt(*_a: object, **_k: object) -> str:
        raise AssertionError("setup-dev must not prompt for a seed secret")

    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.typer.prompt", _no_prompt)


def _seed_secret_row(err: str) -> str:
    [row] = [row for row in step_rows(err) if row.split()[1] == "fnox-seed-secrets"]
    return " ".join(row.split())


class TestSeedSecretStepInSetupDev:
    @pytest.mark.parametrize(
        ("source", "row"),
        [
            ("env", "✓ fnox-seed-secrets ready"),
            ("cache", "✓ fnox-seed-secrets ready"),
            ("missing", "✓ fnox-seed-secrets not set up, run `bake setup-fnox`"),
        ],
        ids=["env", "cache", "missing"],
    )
    def test_reports_without_prompting_and_the_tally_passes(
        self,
        source: str,
        row: str,
        real_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        if source == "env":
            monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        elif source == "cache":
            _seed_store()
        _forbid_prompt(monkeypatch)
        space = _demo_space(tmp_path / "age.txt")
        try:
            with real_ctx:
                space.setup_dev(no_tiers=True, include=["fnox-seed-secrets"])
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)
        assert _seed_secret_row(capsys.readouterr().err) == row
        [entry] = real_ctx.summary.entries
        assert entry.severity == "success"
        assert plain_text(entry).startswith("setup-dev  1 passed, 9 not run in ")

    def test_bws_access_token_makes_fnox_bws_access_token_ready(
        self,
        real_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_BWS_ACCESS_TOKEN", raising=False)
        monkeypatch.setenv("BWS_ACCESS_TOKEN", "from-env")
        _forbid_prompt(monkeypatch)

        class Bws(FnoxSpace[str | None]):
            fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_BWS_ACCESS_TOKEN": "Bws"}

        with real_ctx:
            Bws(fnox_age_key_file=tmp_path / "age.txt").setup_dev(
                no_tiers=True, include=["fnox-seed-secrets"]
            )
        assert _seed_secret_row(capsys.readouterr().err) == "✓ fnox-seed-secrets ready"
        assert "FNOX_BWS_ACCESS_TOKEN" not in os.environ

    def test_dry_run_shows_the_row_and_prompts_nothing(
        self,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        _forbid_prompt(monkeypatch)
        with mock_ctx:
            _demo_space(tmp_path / "age.txt").setup_dev(
                no_tiers=True, include=["fnox-seed-secrets"]
            )
        err = strip_ansi(capsys.readouterr().err).splitlines()
        assert err[-2:] == ["● fnox-seed-secrets", "not set up, run `bake setup-fnox`"]
        assert mock_ctx.summary.entries == ()


class TestCheckSetupDevSeedSecrets:
    @pytest.mark.parametrize(
        ("source", "line"),
        [
            ("env", "fnox-seed-secrets: ready"),
            ("cache", "fnox-seed-secrets: ready"),
            ("missing", "fnox-seed-secrets: not set up, run `bake setup-fnox`"),
        ],
        ids=["env", "cache", "missing"],
    )
    def test_reports_without_failing(
        self,
        source: str,
        line: str,
        mock_ctx: Context,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        if source == "env":
            monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        elif source == "cache":
            _seed_store()

        class Demo(FnoxSpace[str | None]):
            fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_X_TOKEN": "Tok"}

        space = Demo(fnox_age_key_file=tmp_path / "age.txt")
        try:
            with mock_ctx:
                space.check_setup_dev(fast=2)
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)
        lines = strip_ansi(capsys.readouterr().err).splitlines()
        assert f"✓ age key: {tmp_path / 'age.txt'}" in lines
        assert line in lines
        assert not [line for line in lines if "FNOX_X_TOKEN" in line]


def test_bws_access_token_in_env_wins_over_a_cached_fnox_bws_access_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _require_real_bins()
    _patch_fnox_store(monkeypatch, tmp_path)
    monkeypatch.setattr(MemoryCache, "_storage", {})
    FnoxCache(
        key="FNOX_BWS_ACCESS_TOKEN", namespace="bakebook", fetch_fn=lambda: "", cached_type=str
    ).set("cached-token")
    monkeypatch.delenv("FNOX_BWS_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("BWS_ACCESS_TOKEN", "from-env")

    class Bws(FnoxSpace[str | None]):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_BWS_ACCESS_TOKEN": "Bws"}

    try:
        Bws().vault()
        assert "FNOX_BWS_ACCESS_TOKEN" not in os.environ
    finally:
        os.environ.pop("FNOX_BWS_ACCESS_TOKEN", None)


class TestSetupFnoxRunsTheSeedSecretStepsAction:
    def test_a_replaced_step_changes_what_setup_fnox_does(
        self, mock_ctx: Context, tmp_path: Path
    ) -> None:
        acted: list[str] = []

        class Replaced(FnoxSpace[str | None]):
            def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
                opt_in = OptIn(
                    check=lambda: False, action=lambda: acted.append("own"), command="setup-fnox"
                )
                return (
                    super()._get_setup_dev_steps(**options).replace("fnox-seed-secrets", run=opt_in)
                )

        (tmp_path / "age.txt").write_text("AGE-SECRET-KEY-1...")
        with mock_ctx:
            Replaced(fnox_age_key_file=tmp_path / "age.txt").setup_fnox()
        assert acted == ["own"]

    def test_a_dropped_step_leaves_setup_fnox_making_only_the_age_key(
        self, mock_ctx: Context, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class Dropped(FnoxSpace[str | None]):
            fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_X_TOKEN": "Tok"}

            def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
                return super()._get_setup_dev_steps(**options).remove("fnox-seed-secrets")

        (tmp_path / "age.txt").write_text("AGE-SECRET-KEY-1...")
        with mock_ctx:
            Dropped(fnox_age_key_file=tmp_path / "age.txt").setup_fnox()
        err = strip_ansi(capsys.readouterr().err)
        assert f"age key: {tmp_path / 'age.txt'}" in err
        assert "FNOX_X_TOKEN" not in err


class TestSetupFnoxSeedSecrets:
    def test_cached_value_skips_prompt(
        self,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        _seed_store()

        def _no_prompt(*_a: object, **_k: object) -> str:
            raise AssertionError("must not prompt when value is cached")

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.typer.prompt", _no_prompt)
        try:
            with context(chdir=tmp_path, dry_run=False):
                _demo_space(tmp_path / "age.txt").setup_fnox()
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)
        assert "FNOX_X_TOKEN: cached" in strip_ansi(capsys.readouterr().err)

    def test_dry_run_reports_prompt_without_asking(
        self,
        capsys: pytest.CaptureFixture,
        mock_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        with mock_ctx:
            _demo_space(tmp_path / "age.txt").setup_fnox()
        err = strip_ansi(capsys.readouterr().err)
        assert "Would prompt for FNOX_X_TOKEN" in err

    def test_dry_run_reports_env_value_without_asking(
        self,
        capsys: pytest.CaptureFixture,
        mock_ctx: Context,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        with mock_ctx:
            _demo_space(tmp_path / "age.txt").setup_fnox()
        err = strip_ansi(capsys.readouterr().err)
        assert "Would store FNOX_X_TOKEN from env (dry run)" in err
        assert "Would prompt" not in err

    def test_no_terminal_skips_secret(
        self,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        space = _demo_space(tmp_path / "age.txt")
        with context(chdir=tmp_path, dry_run=False):
            space.setup_fnox()
        err = strip_ansi(capsys.readouterr().err)
        assert "Skipped FNOX_X_TOKEN" in err
        assert "will fail auth until it is set" in err
        assert "will be stored" not in err

    def test_empty_paste_skips_secret(
        self,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        _patch_prompt(monkeypatch, "")
        space = _demo_space(tmp_path / "age.txt")
        with context(chdir=tmp_path, dry_run=False):
            space.setup_fnox()
        assert not space.vault().has_value("FNOX_X_TOKEN")
        assert "FNOX_X_TOKEN" not in os.environ
        assert "Skipped FNOX_X_TOKEN" in strip_ansi(capsys.readouterr().err)


class TestSeedSecrets:
    def test_vault_registers_seed_secret_as_tracked_key(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        _seed_store()
        try:
            vault = _demo_space().vault()
            assert "FNOX_X_TOKEN" in vault
            assert ("FNOX_X_TOKEN", True) in vault.list_entries()
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)

    def test_vault_exports_seed_secret_to_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        _seed_store()
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        try:
            _demo_space().vault()
            assert os.environ["FNOX_X_TOKEN"] == "tok-value-123"
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)

    def test_env_wins_over_store(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        _seed_store()
        monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        try:
            _demo_space().vault()
            assert os.environ["FNOX_X_TOKEN"] == "from-env"
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)

    def test_missing_store_registers_key_without_export(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _require_real_bins()
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        vault = _demo_space().vault()
        assert "FNOX_X_TOKEN" in vault
        assert ("FNOX_X_TOKEN", False) in vault.list_entries()
        assert "FNOX_X_TOKEN" not in os.environ

    def test_setup_fnox_prompts_and_stores_on_miss(
        self,
        capsys: pytest.CaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        _patch_prompt(monkeypatch, "pasted-value")
        space = _demo_space(tmp_path / "age.txt")
        with context(chdir=tmp_path, dry_run=False):
            space.setup_fnox()
        assert space.vault().has_value("FNOX_X_TOKEN")
        err = strip_ansi(capsys.readouterr().err)
        assert "Tok will be stored age-encrypted as FNOX_X_TOKEN" in err
        assert "FNOX_X_TOKEN: cached" in err

    def test_setup_fnox_exports_freshly_stored_secret(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        _patch_prompt(monkeypatch, "pasted-value")
        space = _demo_space(tmp_path / "age.txt")
        try:
            with context(chdir=tmp_path, dry_run=False):
                space.setup_fnox()
            assert os.environ["FNOX_X_TOKEN"] == "pasted-value"
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)

    def test_setup_fnox_keeps_env_over_freshly_stored_secret(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        _patch_prompt(monkeypatch, "pasted-value")
        with context(chdir=tmp_path, dry_run=False):
            _demo_space(tmp_path / "age.txt").setup_fnox()
        assert os.environ["FNOX_X_TOKEN"] == "from-env"

    def test_setup_fnox_stores_env_value_without_a_terminal(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        monkeypatch.setattr(MemoryCache, "_storage", {})
        monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        space = _demo_space(tmp_path / "age.txt")
        with context(chdir=tmp_path, dry_run=False):
            space.setup_fnox()
        monkeypatch.delenv("FNOX_X_TOKEN")
        monkeypatch.setattr(MemoryCache, "_storage", {})
        assert space.vault().get("FNOX_X_TOKEN") == "from-env"
        err = strip_ansi(capsys.readouterr().err)
        assert "FNOX_X_TOKEN: cached" in err
        assert "Skipped" not in err
        assert "will be stored" not in err


def _reader_space() -> FnoxSpace[str]:
    class Reader(FnoxSpace[str]):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_X_TOKEN": "Tok"}

        def get_secret_fetch_fns(self) -> tuple[FetchFn[str], ...]:
            return (*super().get_secret_fetch_fns(), FnoxFetchFn(key="REMOTE_KEY"))

    return Reader()


class TestReadWithoutSeedSecret:
    @pytest.fixture(autouse=True)
    def _fresh_reader_store(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        _require_real_bins()
        _patch_fnox_store(monkeypatch, tmp_path)
        # MemoryCache is process-wide; earlier tests may have stored the seed secret
        monkeypatch.setattr(MemoryCache, "_storage", {})
        real_run = fnox_module.run

        def remote_auth_fails(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if argv[-2:] == ["get", "REMOTE_KEY"]:
                return subprocess.CompletedProcess(argv, 1, "", "Error: auth_failed: no token")
            return real_run(argv, **kwargs)

        monkeypatch.setattr(fnox_module, "run", remote_auth_fails)

    def test_failed_read_names_missing_seed_secret_and_setup_fnox(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        with pytest.raises(typer.Exit):
            _reader_space().get_secret("REMOTE_KEY")
        err = strip_ansi(capsys.readouterr().err)
        assert "fnox get REMOTE_KEY failed" in err
        assert "Seed secret FNOX_X_TOKEN is not set" in err
        assert "bake setup-fnox" in err

    def test_cached_seed_secret_is_not_reported_missing(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _seed_store()
        monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
        try:
            with pytest.raises(typer.Exit):
                _reader_space().get_secret("REMOTE_KEY")
        finally:
            os.environ.pop("FNOX_X_TOKEN", None)
        err = strip_ansi(capsys.readouterr().err)
        assert "fnox get REMOTE_KEY failed" in err
        assert "Seed secret" not in err
        assert "env wins over the store" in err

    def test_env_seed_secret_is_not_reported_missing(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        with pytest.raises(typer.Exit):
            _reader_space().get_secret("REMOTE_KEY")
        err = strip_ansi(capsys.readouterr().err)
        assert "Seed secret" not in err
        assert "env wins over the store" in err
