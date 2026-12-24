import dataclasses
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib.refreshable_cache import FetchDeclinedError, FnoxFetchFn, SecretError
from bakelib.refreshable_cache.fnox import (
    FNOX_DOES_NOT_RUN,
    FNOX_ERROR_CODES,
    FNOX_NEXT_STEPS,
    FNOX_REASONS,
    ProviderRejectedError,
    SeedSecretFetchFn,
    fetch_from_fnox,
)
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
        assert seen == [["fnox", "config-files"], ["fnox", "--no-daemon", "get", "MY_KEY"]]


def test_a_fetch_drops_only_the_newline_fnox_adds(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, stdout="  a\tb \r\n\nc\n\n", stderr="")

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
    assert FnoxFetchFn(key="MY_KEY")() == "  a\tb \r\n\nc\n"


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
def test_real_missing_key_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _setup_project(monkeypatch, tmp_path)
    with pytest.raises(SecretError) as caught:
        FnoxFetchFn(key="MY_KEY")()
    err = caught.value.message
    assert "fnox get MY_KEY failed" in err
    assert "credential" not in err  # plain miss is not an auth failure


def test_missing_binary_raises_clear_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PATH", raising=False)
    with pytest.raises(SecretError, match="fnox not found"):
        FnoxFetchFn(key="MY_KEY")()


class TestSeedSecretFetchFn:
    def test_declines_and_names_setup_fnox_without_asking(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setenv("FNOX_X_TOKEN", "from-env")
        with pytest.raises(FetchDeclinedError) as caught:
            SeedSecretFetchFn(key="FNOX_X_TOKEN")()
        hint = "Run `bake setup-fnox`, which asks for a seed secret, tests it and stores it."
        assert hint in caught.value.message

    def test_refresh_keeps_stored_value_and_continues(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        registry = RefreshableCacheRegistry[str](
            namespace="test-seed-secret-refresh", cached_type=str
        )
        registry.insert_cache("FNOX_X_TOKEN", fetch_fn=SeedSecretFetchFn(key="FNOX_X_TOKEN"))
        registry.insert_cache("OTHER", fetch_fn=lambda: "fresh")
        registry.set("FNOX_X_TOKEN", "stored")
        registry.set("OTHER", "old")
        try:
            registry.refresh_all()
            assert registry.get("FNOX_X_TOKEN") == "stored"
            told = strip_ansi(capsys.readouterr().err)
            assert "any stored value is kept" in told
            assert "To test or replace it, run `bake setup-fnox`." in told
            assert "asks for a seed secret" not in told
            assert registry.get("OTHER") == "fresh"
        finally:
            registry.delete_all()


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

        def fake_prompt(_key: str, text: str) -> str:
            prompts.append(text)
            return "v"

        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", fake_prompt)
        assert UserInputFetchFn(key="DB_PASSWORD")() == "v"
        assert UserInputFetchFn(key="DB_PASSWORD", label="DB pw")() == "v"
        assert prompts == [
            "Paste your DB_PASSWORD (empty to skip)",
            "Paste your DB pw (empty to skip)",
        ]

    def test_empty_input_declines(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", lambda *_a, **_k: "")
        with pytest.raises(FetchDeclinedError):
            UserInputFetchFn(key="DB_PASSWORD")()

    def test_env_value_skips_the_prompt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def no_prompt(*_a: object, **_k: object) -> str:
            raise AssertionError("must not prompt when the key is in env")

        monkeypatch.setenv("DB_PASSWORD", "from-env")
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", no_prompt)
        assert UserInputFetchFn(key="DB_PASSWORD")() == "from-env"

    @pytest.mark.parametrize("blank", ["", " \t\n"], ids=["empty", "whitespace"])
    def test_blank_env_value_falls_back_to_the_prompt(
        self, blank: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DB_PASSWORD", blank)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", lambda *_a, **_k: "v")
        assert UserInputFetchFn(key="DB_PASSWORD")() == "v"


@pytest.mark.parametrize("is_tty", [True, False])
def test_can_prompt_follows_stdin_tty(monkeypatch: pytest.MonkeyPatch, is_tty: bool) -> None:
    class _Stdin:
        def isatty(self) -> bool:
            return is_tty

    monkeypatch.setattr("sys.stdin", _Stdin())
    assert can_prompt() is is_tty


class TestFetchFailureOutput:
    def test_failure_prints_summary(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            if argv[1:] == ["config-files"]:
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="Error: no such secret")

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(SecretError):
            FnoxFetchFn(key="MY_KEY")()

    def test_auth_failure_says_which_fetches_get_a_stored_seed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            if argv[1:] == ["config-files"]:
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(
                argv, 1, stdout="", stderr="Error: fnox::provider::auth_failed (link)"
            )

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(SecretError) as caught:
            FnoxFetchFn(key="MY_KEY")()
        err = caught.value.message
        assert "fnox get MY_KEY failed" in err
        assert "only to fetch a key listed in `fnox_secrets`" in err
        assert "unset or update it" in err


BOTH = '[secrets]\nMY_KEY = { provider = "bws", value = "id", default = "fake-fallback" }\n'


def _warn(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, warning: str, config: str = BOTH
) -> list[object]:
    fnox_toml = tmp_path / "fnox.toml"
    fnox_toml.write_text(config, encoding="utf-8")
    envs: list[object] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            assert kwargs["env"] == {"NO_GRAPHICS": None}
            return subprocess.CompletedProcess(argv, 0, stdout=f"{fnox_toml}\n", stderr="")
        envs.append(kwargs["env"])
        return subprocess.CompletedProcess(argv, 0, stdout="fake-fallback\n", stderr=warning)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
    return envs


def _fall_back(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cause: str) -> list[object]:
    # how fnox 1.54.0 warns, on exit 0, that it printed the key's `default`
    warning = (
        "\x1b[2m2026-12-24T10:00:00.000000Z\x1b[0m \x1b[33m WARN\x1b[0m "
        "\x1b[2mfnox_core::secret_resolver\x1b[0m\x1b[2m:\x1b[0m Falling back to default value for "
        f"secret 'MY_KEY' after provider resolution failed: Bitwarden Secrets Manager: {cause}\n"
    )
    return _warn(monkeypatch, tmp_path, warning)


def test_a_default_that_hides_a_failed_provider_is_a_failed_fetch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    envs = _fall_back(monkeypatch, tmp_path, "command failed: fake-quoted")
    with pytest.raises(SecretError) as caught:
        fetch_from_fnox("MY_KEY", {"FNOX_A_TOKEN": "fake-seed"})
    assert "fnox get MY_KEY failed: fnox warned" in caught.value.message
    assert "cannot tell the value from a `default`" in caught.value.message
    assert "fnox --if-missing error get MY_KEY` in a terminal" in caught.value.message
    assert "fake-" not in caught.value.message
    # RUST_LOG=error in the shell, or `if_missing = "ignore"` on the key, would hide the warning
    assert envs == [
        {
            "NO_GRAPHICS": "1",
            "FNOX_A_TOKEN": "fake-seed",
            "RUST_LOG": "warn",
            "FNOX_IF_MISSING": "error",
        }
    ]


PLAIN = '[secrets]\nMY_KEY = { provider = "bws", value = "id" }\n'


@pytest.mark.parametrize(
    "config",
    [
        BOTH,
        '[secrets]\nMY_KEY = { default = "d" }\n',
        '[secrets]\nMY_KEY = { a_later_way = "id", default = "d" }\n',
        '[profiles.ci.secrets]\nMY_KEY = { provider = "bws", value = "id", default = "d" }\n',
        f'{PLAIN}[profiles.ci]\ninherits = ["base"]\n',
        "[providers.age]\n",
        "not = [toml",
        '[secrets]\nMY_KEY = "a later form"\n',
        "secrets = 1\n",
    ],
    ids=[
        "provider",
        "no-provider",
        "unknown-field",
        "profile",
        "inherits",
        "undeclared",
        "unreadable",
        "string",
        "no-table",
    ],
)
def test_any_warning_fails_the_fetch_of_a_key_that_may_have_a_default(
    config: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    envs = _warn(monkeypatch, tmp_path, "WARN words no bake has seen", config)
    with pytest.raises(SecretError, match="fnox warned") as caught:
        fetch_from_fnox("MY_KEY", {"FNOX_A_TOKEN": "fake-seed"})
    assert not isinstance(caught.value, ProviderRejectedError)
    assert "FNOX_IF_MISSING" in str(envs)


def test_a_byte_order_mark_does_not_make_a_key_look_like_it_has_a_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    envs = _warn(monkeypatch, tmp_path, "WARN any words", f"\ufeff{PLAIN}")
    assert fetch_from_fnox("MY_KEY") == "fake-fallback"
    assert "FNOX_IF_MISSING" not in str(envs)


def test_a_key_without_a_default_keeps_its_if_missing_and_its_warnings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    other = 'OTHER = { provider = "bws", value = "id", default = "d" }\n'
    envs = _warn(monkeypatch, tmp_path, "WARN any words", f"{PLAIN}{other}")
    assert fetch_from_fnox("MY_KEY") == "fake-fallback"
    assert envs == [{"NO_GRAPHICS": "1", "RUST_LOG": "warn"}]


ANSWER = 'Received error\n  │ message from server: [400 Bad Request] {"error":"invalid_client"}'


@pytest.mark.parametrize(
    ("stderr", "rejected"),
    [
        ("Error: fnox::provider::auth_failed (link)\n\n  x Access token not found", True),
        (f"Error: fnox::provider::cli_failed (link)\n\n  x command failed: {ANSWER}", True),
        ("Error: fnox::secret::not_found (link)\n\n  x 'invalid_client_secret' not found", False),
        ("Error: fnox::secret::not_found (link)\n\n  x 'auth_failed_secret' not found", False),
        ("Error: fnox::provider::cli_failed (link)\n\n  x no 'invalid_client' there", False),
        (f"Error: fnox::provider::api_error (link)\n\n  x {ANSWER}", False),
    ],
    ids=["auth", "answer", "named-client", "named-auth", "client-elsewhere", "other-code"],
)
def test_only_fnoxs_code_or_bitwardens_answer_is_a_rejection(
    stderr: str, rejected: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
    with pytest.raises(SecretError) as caught:
        fetch_from_fnox("MY_KEY", {"FNOX_A_TOKEN": "fake-seed"})
    assert isinstance(caught.value, ProviderRejectedError) == rejected


@pytest.mark.parametrize(
    ("cause", "rejected"),
    [
        ("authentication failed: Access token not found", True),
        ('command failed: [400 Bad Request] {"error":"invalid_client"}', True),
        ("command failed: no secret named invalid_client_secret", False),
        ("command failed: proxy authentication failed: 407", False),
    ],
)
def test_a_hidden_failure_is_a_rejection_by_the_same_rule(
    cause: str, rejected: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fall_back(monkeypatch, tmp_path, cause)
    with pytest.raises(SecretError) as caught:
        fetch_from_fnox("MY_KEY", {"FNOX_A_TOKEN": "fake-seed"})
    assert isinstance(caught.value, ProviderRejectedError) == rejected
    assert ("rejected its credential" in caught.value.message) == rejected
    assert caught.value.message.splitlines()[-1].startswith("To see why, run ")


class TestMissingSeedSecretOutput:
    @staticmethod
    def _fail(monkeypatch: pytest.MonkeyPatch, stderr: str) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            if argv[1:] == ["config-files"]:
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)

    def _fail_auth(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._fail(monkeypatch, "Error: fnox::provider::auth_failed (link)")

    def test_names_each_unset_seed_secret_and_setup_fnox(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fail_auth(monkeypatch)
        with pytest.raises(SecretError) as caught:
            fetch_from_fnox("MY_KEY", {"FNOX_A_TOKEN": None, "FNOX_B_TOKEN": None})
        err = caught.value.message
        assert "Seed secrets FNOX_A_TOKEN, FNOX_B_TOKEN are not set" in err
        assert "bake setup-fnox" in err
        assert "rejected its credential" not in err

    @pytest.mark.parametrize("seed", [None, "fake-seed"], ids=["unset", "set"])
    def test_other_failure_names_a_seed_secret_only_when_one_was_passed(
        self, seed: str | None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fail(monkeypatch, "Error: secret not found: MY_KEY")
        with pytest.raises(SecretError) as caught:
            fetch_from_fnox("MY_KEY", {"FNOX_A_TOKEN": seed})
        err = caught.value.message
        assert "fnox get MY_KEY failed: fnox gave no error code" in err
        told, _, see_why = err.partition("\nTo see why, ")
        assert "Seed secret" not in err
        assert ("FNOX_A_TOKEN is complete" in told) == (seed is not None)
        assert ("FNOX_A_TOKEN" in see_why) == (seed is not None)


def _explained(cause: str, code: str = "", help_text: str = "", snippet: str = "") -> str:
    # how fnox 1.54.0 prints an error with NO_GRAPHICS set: no box, no colour, no wrapped line
    lines = [f"Error: {cause}", "    Diagnostic severity: error", *([snippet] if snippet else [])]
    lines += [f"diagnostic help: {help_text}"] if help_text else []
    lines += [f"diagnostic code: {code}", "For more details, see:", "https://x"] if code else []
    return "\n".join([*lines, "", ""])


def _failed_get(
    monkeypatch: pytest.MonkeyPatch, stderr: str, seeds: dict[str, str | None] | None = None
) -> SecretError:
    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
    with pytest.raises(SecretError) as caught:
        fetch_from_fnox("MY_KEY", seeds)
    return caught.value


PROVIDER_SENTENCES = {
    "fnox::provider::cli_failed": "the provider's command failed (fnox::provider::cli_failed)",
    "fnox::provider::secret_not_found": (
        "the provider has no secret with the name the fnox config gives this key "
        "(fnox::provider::secret_not_found)"
    ),
}


class TestFailedFetchMessage:
    def test_seeing_why_takes_only_a_stored_seed_from_the_store(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FNOX_B_TOKEN", "fake-b")
        seeds = {"FNOX_A_TOKEN": "fake-a", "FNOX_B_TOKEN": "fake-b", "FNOX_C_TOKEN": None}
        message = _failed_get(monkeypatch, _explained("x"), seeds).message
        command = 'FNOX_A_TOKEN="$(bake secret get FNOX_A_TOKEN)" fnox --if-missing error get'
        assert f"To see why, run `{command} MY_KEY` in a terminal" in message
        assert "fake-" not in message

    @pytest.mark.parametrize(
        ("code", "sentence"),
        [
            ("fnox::config::invalid_toml", "a fnox config file is not valid TOML"),
            ("fnox::config::not_found", "fnox found no config file"),
            ("fnox::config::read_failed", "fnox cannot read one of its config files"),
            ("fnox::config::validation_failed", "fnox refuses its config as not valid"),
            ("fnox::encryption::age::identity_not_found", "the age key is missing"),
            ("fnox::encryption::age::identity_read_failed", "cannot be read"),
            ("fnox::not_in_build", "this build of fnox leaves out a feature"),
            ("fnox::provider::cli_not_found", "command-line tool is not installed"),
            ("fnox::secret::not_found", "the active fnox profile does not declare the key"),
        ],
    )
    @pytest.mark.parametrize("form", ["explained", "first-line"])
    def test_a_known_code_gets_bakes_own_sentence_and_none_of_fnoxs_text(
        self, code: str, sentence: str, form: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        snippet = (
            "Begin snippet for /fake-folder/fnox.toml starting at line 2, column 1\n\n"
            'snippet line 2: K = { default = "fake-default" }\n'
            "    label at line 2, column 20: fake-label"
        )
        stderr = (
            _explained("cannot use 'fake-cause'", code, "Did you mean 'fake-name'?", snippet)
            if form == "explained"
            else f"Error: {code} (link)\n\n  x cannot use 'fake-cause'\n  help: fake-help"
        )
        lines = _failed_get(monkeypatch, stderr).message.splitlines()
        assert sentence in lines[0]
        assert lines[0].endswith(f" ({code})")
        assert lines[1] == FNOX_NEXT_STEPS[code]
        assert lines[2].startswith("To see why, run `fnox --if-missing error get MY_KEY`")
        assert "fake-" not in str(lines)

    def test_no_config_file_is_told_without_the_folder_fnox_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cause = "No configuration file found in /fake-folder or any parent directory"
        message = _failed_get(monkeypatch, _explained(cause, help_text="Run fake-help")).message
        assert message.startswith("fnox get MY_KEY failed: fnox found no config file\nAdd a ")
        assert "fake-" not in message

    def test_a_failed_listing_of_the_config_files_shows_none_of_fnoxs_text(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            stderr = "Error: fnox::config::invalid_toml (link)\n\n  x fake-cause"
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(SecretError) as caught:
            fetch_from_fnox("MY_KEY")
        assert caught.value.message.startswith("fnox config-files failed: a fnox config file is")
        assert "run `fnox config-files` in a terminal" in caught.value.message
        assert "fake-" not in caught.value.message

    @pytest.mark.parametrize(
        "code",
        [
            *PROVIDER_SENTENCES,
            "fnox::provider::api_error",
            "fnox::plugin::error",
            "fnox::config::error",
            "fnox::config::default_provider_not_found",
            "fnox::profile::inheritance_cycle",
            "fnox::profile::not_found",
            "fnox::provider::config_cycle",
            "fnox::provider::not_configured",
            "fnox::provider::timed_out",
        ],
    )
    @pytest.mark.parametrize("seeds", [None, {"FNOX_A_TOKEN": "fake-seed"}], ids=["none", "seed"])
    def test_text_from_a_provider_or_the_config_is_never_shown(
        self, code: str, seeds: dict[str, str | None] | None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stderr = _explained("bws: command failed: got fake-value", code, "Check fake-hint")
        message = _failed_get(monkeypatch, stderr, seeds).message
        seed = 'FNOX_A_TOKEN="$(bake secret get FNOX_A_TOKEN)" ' if seeds else ""
        assert message.startswith(f"fnox get MY_KEY failed: {PROVIDER_SENTENCES.get(code, code)}\n")
        assert "\nCheck " in message
        assert message.endswith(
            f"\nTo see why, run `{seed}fnox --if-missing error get MY_KEY` in a terminal. "
            "bake leaves out fnox's message, since it can hold a secret."
        )
        assert "fake-" not in message

    @pytest.mark.parametrize(
        "stderr",
        [
            "Error: fnox::FAKE_VALUE (link)",
            _explained("no provider 'a\nError: fnox::FAKE_VALUE\nb'"),
            _explained("no provider 'a\ndiagnostic code: fnox::a_later::FAKE_VALUE\nb'"),
        ],
    )
    def test_text_shaped_like_a_code_reads_as_an_unknown_error(
        self, stderr: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = _failed_get(monkeypatch, stderr).message
        assert message.startswith("fnox get MY_KEY failed: an unknown fnox error\nCheck that ")
        assert "FAKE_VALUE" not in message

    def test_text_shaped_like_a_code_does_not_hide_the_real_code(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        code = "fnox::provider::not_configured"
        stderr = _explained("no provider 'a\nError: fnox::FAKE_VALUE\nb'", code)
        message = _failed_get(monkeypatch, stderr).message
        assert message.startswith(f"fnox get MY_KEY failed: {code}\nCheck that ")
        assert "FAKE_VALUE" not in message

    def test_a_key_without_a_default_needs_only_a_plain_get_to_see_why(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        fnox_toml = tmp_path / "fnox.toml"
        fnox_toml.write_text(PLAIN)

        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            listed = argv[1:] == ["config-files"]
            stdout, stderr = (f"{fnox_toml}\n", "") if listed else ("", "any words")
            return subprocess.CompletedProcess(argv, int(not listed), stdout=stdout, stderr=stderr)

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(SecretError, match=r"To see why, run `fnox get MY_KEY` in a terminal"):
            fetch_from_fnox("MY_KEY")

    @pytest.mark.parametrize(
        ("config", "code", "told"),
        [
            (BOTH, "fnox::config::error", True),
            (BOTH, "fnox::provider::api_error", False),
            (PLAIN, "fnox::config::error", False),
        ],
        ids=["may-have-a-default", "other-code", "no-default"],
    )
    def test_says_that_bake_made_an_optional_key_fail(
        self,
        config: str,
        code: str,
        told: bool,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        fnox_toml = tmp_path / "fnox.toml"
        fnox_toml.write_text(config)

        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            listed = argv[1:] == ["config-files"]
            stdout, stderr = (f"{fnox_toml}\n", "") if listed else ("", _explained("x", code))
            return subprocess.CompletedProcess(argv, int(not listed), stdout=stdout, stderr=stderr)

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(SecretError) as caught:
            fetch_from_fnox("MY_KEY")
        sentence = (
            "\nbake ran fnox with `--if-missing error`, so an optional key with no value "
            "fails here though plain `fnox get MY_KEY` works."
        )
        assert (sentence in caught.value.message) == told

    @pytest.mark.parametrize(
        "stderr",
        [_explained("fake-value"), "Error: fake-value", "fake-value"],
        ids=["explained", "plain", "no-error"],
    )
    def test_an_error_without_a_code_is_not_shown(
        self, stderr: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = _failed_get(monkeypatch, stderr).message
        assert message.startswith("fnox get MY_KEY failed: fnox gave no error code\nCheck that ")
        assert "fake-" not in message

    def test_a_failure_with_no_output_says_that_fnox_does_not_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = _failed_get(monkeypatch, "").message
        assert message.startswith(f"fnox get MY_KEY failed: {FNOX_DOES_NOT_RUN}\nTo see why, ")

    def test_a_providers_error_line_above_fnoxs_own_error_is_not_shown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        own = _explained("Secret 'MY_KEY' not found", "fnox::secret::not_found")
        stderr = f"WARN bws: command failed:\nError: bad token fake-value\n{own}"
        message = _failed_get(monkeypatch, stderr).message
        assert "(fnox::secret::not_found)\n" in message
        assert "fake-" not in message

    def test_a_rejected_seed_gets_bakes_own_advice(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stderr = _explained(
            f"command failed: {ANSWER}", "fnox::provider::cli_failed", "Check your configuration"
        )
        error = _failed_get(monkeypatch, stderr, {"FNOX_A_TOKEN": "fake-seed"})
        assert isinstance(error, ProviderRejectedError)
        assert error.message.startswith(
            "fnox get MY_KEY failed: fnox's provider rejected its credential "
            "(fnox::provider::cli_failed)\nFNOX_A_TOKEN came from the store."
        )
        assert "Check your configuration" not in error.message
        assert "is online" not in error.message


CLI_FAILED = "fnox::provider::cli_failed"
AUTH_FAILED = "fnox::provider::auth_failed"
A_TOKEN: dict[str, str | None] = {"FNOX_A_TOKEN": "fake-seed"}
SEE_WHY = "To see why, run `"


@pytest.mark.parametrize("seeds", [None, A_TOKEN], ids=["no-seed", "seed"])
@pytest.mark.parametrize("code", sorted(FNOX_ERROR_CODES))
def test_every_failed_fetch_gives_cause_then_next_step_then_debug_command(
    code: str, seeds: dict[str, str | None] | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = _failed_get(monkeypatch, _explained("fake-cause", code), seeds).message.splitlines()
    first, *steps, last = lines
    assert first.startswith("fnox get MY_KEY failed: ")
    assert first.endswith((code, f"({code})"))
    assert last.startswith(SEE_WHY)
    assert SEE_WHY not in "".join(steps)
    if code == AUTH_FAILED:
        assert "credential" in first
        assert ("bake setup-fnox" in steps[0]) == (seeds is not None)
    elif code in FNOX_NEXT_STEPS:
        assert steps == [FNOX_NEXT_STEPS[code]]
    else:
        assert "this machine is online" in "".join(steps)
        told = [step for step in steps if "FNOX_A_TOKEN is complete" in step]
        assert len(told) == (1 if seeds else 0)
        assert all("`bake setup-fnox`" in step for step in told)
    assert "fake-" not in str(lines)


def test_every_cause_bake_knows_has_a_next_step() -> None:
    assert FNOX_REASONS.keys() - FNOX_NEXT_STEPS.keys() == {CLI_FAILED}
    assert FNOX_NEXT_STEPS.keys() <= FNOX_REASONS.keys()


@pytest.mark.parametrize("stderr", ["any words", "Error: fnox::a_later::code (link)"])
def test_a_failure_without_a_known_code_also_names_the_credential(
    stderr: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, network, credential, last = _failed_get(monkeypatch, stderr, A_TOKEN).message.splitlines()
    assert "this machine is online" in network
    assert "`bake secret set FNOX_A_TOKEN` replaces the stored one" in credential
    assert last.startswith(SEE_WHY)


def test_a_rejected_exported_seed_names_the_variable_to_update(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BWS_ACCESS_TOKEN", "fake-seed")
    seeds: dict[str, str | None] = {"FNOX_BWS_ACCESS_TOKEN": "fake-seed"}
    for code, says in (
        (AUTH_FAILED, "BWS_ACCESS_TOKEN came from the environment"),
        (CLI_FAILED, "BWS_ACCESS_TOKEN is complete"),
    ):
        *told, last = _failed_get(monkeypatch, _explained("x", code), seeds).message.splitlines()
        assert says in told[-1]
        assert "FNOX_BWS_ACCESS_TOKEN" not in str(told)
        assert last.startswith(f"{SEE_WHY}fnox --if-missing error get MY_KEY`")


def test_seeing_why_uses_the_seed_that_failed_and_not_another_exported_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BWS_ACCESS_TOKEN", "fake-other")
    seeds: dict[str, str | None] = {"FNOX_BWS_ACCESS_TOKEN": "fake-stored"}
    for code in (AUTH_FAILED, CLI_FAILED):
        message = _failed_get(monkeypatch, _explained("x", code), seeds).message
        # `bake secret get` prints the exported seed when there is one
        read = "env -u BWS_ACCESS_TOKEN bake secret get FNOX_BWS_ACCESS_TOKEN"
        assert f'{SEE_WHY}FNOX_BWS_ACCESS_TOKEN="$({read})" fnox ' in message
        assert "came from the environment" not in message
        assert "fake-" not in message
