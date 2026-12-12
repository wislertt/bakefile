import dataclasses
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import typer

from bake.ui.logger import strip_ansi
from bakelib.refreshable_cache import FetchDeclinedError, FnoxFetchFn
from bakelib.refreshable_cache.fnox import SeedSecretFetchFn
from bakelib.refreshable_cache.registry import RefreshableCacheRegistry
from bakelib.refreshable_cache.utils import UserInputFetchFn, can_prompt


def _real_bin(name: str) -> str | None:
    found = shutil.which(name)
    if found is None:
        return None
    # mise shims fail outside a mise-configured dir; `mise which` resolves
    # the real binary so the tests work from a tmp cwd
    if "shims" not in Path(found).parts:
        return found
    result = subprocess.run(["mise", "which", name], capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


FNOX_REAL = _real_bin("fnox")
AGE_KEYGEN_REAL = _real_bin("age-keygen")


@pytest.fixture
def tools_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    assert FNOX_REAL is not None
    assert AGE_KEYGEN_REAL is not None
    extra = os.pathsep.join({str(Path(FNOX_REAL).parent), str(Path(AGE_KEYGEN_REAL).parent)})
    monkeypatch.setenv("PATH", f"{extra}{os.pathsep}{os.environ['PATH']}")


def _setup_project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    key_file = tmp_path / "age.txt"
    subprocess.run(
        ["age-keygen", "-pq=false", "-o", str(key_file)], capture_output=True, check=True
    )
    pubkey = subprocess.run(
        ["age-keygen", "-y", str(key_file)], capture_output=True, text=True, check=True
    ).stdout.strip()
    provider_block = (
        f'[providers.age]\ntype = "age"\n'
        f'key_file = "{key_file.as_posix()}"\nrecipients = ["{pubkey}"]\n'
    )
    (tmp_path / "fnox.toml").write_text(provider_block)


class TestArgvShape:
    def test_base_argv(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: list[list[str]] = []

        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            seen.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout="v\n", stderr="")

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        FnoxFetchFn(key="MY_KEY")()
        assert seen == [["fnox", "--no-daemon", "get", "MY_KEY"]]

    def test_profile_flag_passed_when_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: list[list[str]] = []

        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            seen.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout="v\n", stderr="")

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        FnoxFetchFn(key="MY_KEY", profile="dev")()
        assert seen == [["fnox", "--no-daemon", "--profile", "dev", "get", "MY_KEY"]]


class TestContract:
    def test_is_frozen_dataclass(self) -> None:
        fetch = FnoxFetchFn(key="MY_KEY")
        with pytest.raises(dataclasses.FrozenInstanceError):
            fetch.key = "OTHER"  # ty: ignore[invalid-assignment]

    def test_carries_key_for_cache_registration(self) -> None:
        assert FnoxFetchFn(key="MY_KEY").key == "MY_KEY"


@pytest.mark.usefixtures("tools_on_path")
def test_real_roundtrip(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _setup_project(monkeypatch, tmp_path)

    # BEFORE set: provider block only, no secret entry, key on disk
    config_before = (tmp_path / "fnox.toml").read_text()
    key_before = (tmp_path / "age.txt").read_text()
    assert "MY_KEY" not in config_before
    assert "AGE-SECRET-KEY-1" in key_before

    subprocess.run(
        ["fnox", "--no-daemon", "set", "MY_KEY", "try-value-123", "--provider", "age"],
        capture_output=True,
        text=True,
        check=True,
    )

    # AFTER set: fnox rewrote fnox.toml with an age-encrypted entry.
    # plaintext absent = encryption actually happened
    config_after = (tmp_path / "fnox.toml").read_text()
    assert "MY_KEY" in config_after
    assert 'provider = "age"' in config_after
    assert "try-value-123" not in config_after
    assert (tmp_path / "age.txt").read_text() == key_before

    assert FnoxFetchFn(key="MY_KEY")() == "try-value-123"

    # AFTER fetch: files unchanged, plaintext only in memory/stdout
    assert (tmp_path / "fnox.toml").read_text() == config_after
    assert (tmp_path / "age.txt").read_text() == key_before


@pytest.mark.usefixtures("tools_on_path")
def test_real_missing_key_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _setup_project(monkeypatch, tmp_path)
    with pytest.raises(typer.Exit):
        FnoxFetchFn(key="MY_KEY")()
    err = strip_ansi(capsys.readouterr().err)
    assert "fnox get MY_KEY failed" in err
    assert "seed secret is missing" not in err  # plain miss is not an auth failure


def test_missing_binary_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PATH", raising=False)
    with pytest.raises(RuntimeError, match="fnox not found"):
        FnoxFetchFn(key="MY_KEY")()


class TestSeedSecretFetchFn:
    def test_declines_with_hint_without_terminal(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        with pytest.raises(FetchDeclinedError):
            SeedSecretFetchFn(key="FNOX_X_TOKEN", label="Tok")()
        err = strip_ansi(capsys.readouterr().err)
        assert "FNOX_X_TOKEN needs a terminal" in err
        assert "bake setup-fnox" in err

    def test_refresh_without_terminal_keeps_stored_value_and_continues(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        registry = RefreshableCacheRegistry[str](
            namespace="test-seed-secret-refresh", cached_type=str
        )
        registry.insert_cache(
            "FNOX_X_TOKEN", fetch_fn=SeedSecretFetchFn(key="FNOX_X_TOKEN", label="Tok")
        )
        registry.insert_cache("OTHER", fetch_fn=lambda: "fresh")
        registry.set("FNOX_X_TOKEN", "stored")
        registry.set("OTHER", "old")
        try:
            registry.refresh_all()
            assert registry.get("FNOX_X_TOKEN") == "stored"
            assert registry.get("OTHER") == "fresh"
        finally:
            registry.delete_all()

    def test_prompts_on_terminal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr(
            "bakelib.refreshable_cache.utils.typer.prompt", lambda *_a, **_k: "pasted"
        )
        assert SeedSecretFetchFn(key="FNOX_X_TOKEN", label="Tok")() == "pasted"

    def test_empty_input_declines(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.typer.prompt", lambda *_a, **_k: "")
        with pytest.raises(FetchDeclinedError):
            SeedSecretFetchFn(key="FNOX_X_TOKEN", label="Tok")()


class TestUserInputFetchFn:
    def test_no_terminal_declines_with_neutral_hint(
        self, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        with pytest.raises(FetchDeclinedError):
            UserInputFetchFn(key="DB_PASSWORD")()
        err = strip_ansi(capsys.readouterr().err)
        assert "DB_PASSWORD needs a terminal to prompt for DB_PASSWORD" in err
        assert "bake setup-fnox" not in err

    def test_label_defaults_to_key_in_prompt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        prompts: list[str] = []

        def fake_prompt(text: str, **_k: object) -> str:
            prompts.append(text)
            return "v"

        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.typer.prompt", fake_prompt)
        assert UserInputFetchFn(key="DB_PASSWORD")() == "v"
        assert UserInputFetchFn(key="DB_PASSWORD", label="DB pw")() == "v"
        assert prompts == [
            "Paste your DB_PASSWORD (empty to skip)",
            "Paste your DB pw (empty to skip)",
        ]

    def test_empty_input_declines(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.typer.prompt", lambda *_a, **_k: "")
        with pytest.raises(FetchDeclinedError):
            UserInputFetchFn(key="DB_PASSWORD")()

    def test_env_value_skips_the_prompt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def no_prompt(*_a: object, **_k: object) -> str:
            raise AssertionError("must not prompt when the key is in env")

        monkeypatch.setenv("DB_PASSWORD", "from-env")
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.typer.prompt", no_prompt)
        assert UserInputFetchFn(key="DB_PASSWORD")() == "from-env"

    def test_empty_env_value_falls_back_to_the_prompt(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DB_PASSWORD", "")
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.typer.prompt", lambda *_a, **_k: "v")
        assert UserInputFetchFn(key="DB_PASSWORD")() == "v"

    def test_seed_secret_is_a_user_input_fetch_fn(self) -> None:
        assert issubclass(SeedSecretFetchFn, UserInputFetchFn)
        assert SeedSecretFetchFn(key="K").label == "seed secret"


@pytest.mark.parametrize("is_tty", [True, False])
def test_can_prompt_follows_stdin_tty(monkeypatch: pytest.MonkeyPatch, is_tty: bool) -> None:
    class _Stdin:
        def isatty(self) -> bool:
            return is_tty

    monkeypatch.setattr("sys.stdin", _Stdin())
    assert can_prompt() is is_tty


class TestAuthFailedHint:
    def test_returns_hint_when_auth_failed_marker_present(self) -> None:
        from bakelib.refreshable_cache.fnox import _auth_failed_hint

        hint = _auth_failed_hint("Error: auth_failed: provider rejected token")
        assert hint is not None
        assert "bake setup-fnox" in hint
        assert "env wins over the store" in hint

    def test_returns_none_for_other_errors(self) -> None:
        from bakelib.refreshable_cache.fnox import _auth_failed_hint

        assert _auth_failed_hint("Error: decryption failed") is None


class TestFetchFailureOutput:
    def test_failure_prints_summary(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="Error: no such secret")

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(typer.Exit):
            FnoxFetchFn(key="MY_KEY")()

    def test_auth_failure_prints_seed_secret_hint(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                argv, 1, stdout="", stderr="Error: auth_failed: provider rejected the token"
            )

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(typer.Exit):
            FnoxFetchFn(key="MY_KEY")()
        err = strip_ansi(capsys.readouterr().err)
        assert "fnox get MY_KEY failed" in err
        assert "seed secret is missing" in err
        assert "env wins over the store" in err


class TestMissingSeedSecretOutput:
    @staticmethod
    def _fail(monkeypatch: pytest.MonkeyPatch, stderr: str) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)

    def _fail_auth(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._fail(monkeypatch, "Error: auth_failed: provider rejected the token")

    def test_names_each_unset_seed_secret_and_setup_fnox(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        self._fail_auth(monkeypatch)
        monkeypatch.delenv("FNOX_A_TOKEN", raising=False)
        monkeypatch.delenv("FNOX_B_TOKEN", raising=False)
        with pytest.raises(typer.Exit):
            FnoxFetchFn(key="MY_KEY", seed_secrets=("FNOX_A_TOKEN", "FNOX_B_TOKEN"))()
        err = strip_ansi(capsys.readouterr().err)
        assert "Seed secrets FNOX_A_TOKEN, FNOX_B_TOKEN are not set" in err
        assert "bake setup-fnox" in err
        assert "env wins over the store" not in err

    def test_env_value_counts_as_set(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        self._fail_auth(monkeypatch)
        monkeypatch.setenv("FNOX_A_TOKEN", "from-env")
        with pytest.raises(typer.Exit):
            FnoxFetchFn(key="MY_KEY", seed_secrets=("FNOX_A_TOKEN",))()
        err = strip_ansi(capsys.readouterr().err)
        assert "Seed secret" not in err
        assert "env wins over the store" in err

    def test_bws_access_token_counts_for_fnox_bws_access_token(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        self._fail_auth(monkeypatch)
        monkeypatch.delenv("FNOX_BWS_ACCESS_TOKEN", raising=False)
        monkeypatch.setenv("BWS_ACCESS_TOKEN", "from-env")
        with pytest.raises(typer.Exit):
            FnoxFetchFn(key="MY_KEY", seed_secrets=("FNOX_BWS_ACCESS_TOKEN",))()
        err = strip_ansi(capsys.readouterr().err)
        assert "Seed secret" not in err
        assert "env wins over the store" in err

    def test_other_failure_does_not_blame_an_unset_seed_secret(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        self._fail(monkeypatch, "Error: secret not found: MY_KEY")
        monkeypatch.delenv("FNOX_A_TOKEN", raising=False)
        with pytest.raises(typer.Exit):
            FnoxFetchFn(key="MY_KEY", seed_secrets=("FNOX_A_TOKEN",))()
        err = strip_ansi(capsys.readouterr().err)
        assert "fnox get MY_KEY failed: Error: secret not found: MY_KEY" in err
        assert "Seed secret" not in err
