import dataclasses
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from bake import PLAIN_OUTPUT_ENV
from bake.ui.logger import strip_ansi
from bakelib.refreshable_cache import FetchDeclinedError, FnoxFetchFn, SecretError
from bakelib.refreshable_cache.fnox import (
    FETCH_CHECKS,
    FNOX_DOES_NOT_RUN,
    FNOX_ERROR_CODES,
    FNOX_NEXT_STEPS,
    PROVIDER_SECRET_NOT_FOUND,
    ProviderRejectedError,
    SeedSecretFetchFn,
    SeedSource,
    fetch_from_fnox,
)
from bakelib.refreshable_cache.registry import RefreshableCacheRegistry
from bakelib.refreshable_cache.utils import UserInputFetchFn, can_prompt
from tests.utils.quick_cases import mark_slow_except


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
    assert "fnox::provider::auth_failed" not in err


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
        hint = "Run `bake setup-fnox`, which asks for a seed secret, tests it and saves it."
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
            assert "any saved copy is kept" in told
            assert "To replace it, run `bake secret set FNOX_X_TOKEN`. To test it, run" in told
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
            "Paste your DB_PASSWORD (empty to stop, nothing is saved)",
            "Paste your DB pw (empty to stop, nothing is saved)",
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


BOTH = '[secrets]\nMY_KEY = { provider = "bws", value = "id", default = "fake-fallback" }\n'


def _warn(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, warning: str, config: str = BOTH
) -> list[object]:
    fnox_toml = tmp_path / "fnox.toml"
    fnox_toml.write_text(config, encoding="utf-8")
    envs: list[object] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            assert kwargs["env"] == {**PLAIN_OUTPUT_ENV, "NO_GRAPHICS": None}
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
    assert "fnox --if-missing error get MY_KEY >/dev/null" in caught.value.message
    assert "fake-" not in caught.value.message
    # RUST_LOG=error in the shell, or `if_missing = "ignore"` on the key, would hide the warning
    assert envs == [
        {
            **PLAIN_OUTPUT_ENV,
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
    assert envs == [{**PLAIN_OUTPUT_ENV, "NO_GRAPHICS": "1", "RUST_LOG": "warn"}]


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
        ("error[fnox::provider::auth_failed]: Access token not found", True),
        (f"error[fnox::provider::cli_failed]: command failed: {ANSWER}", True),
    ],
    ids=[
        "auth",
        "answer",
        "named-client",
        "named-auth",
        "client-elsewhere",
        "other-code",
        "auth-in-brackets",
        "answer-in-brackets",
    ],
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
    assert "fnox warned" in caught.value.message
    assert caught.value.message.splitlines()[-1].endswith(" get MY_KEY >/dev/null")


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
        for name in ("FNOX_A_TOKEN", "FNOX_B_TOKEN"):
            assert f"\n{name} is not set. To save it, run `bake setup-fnox`.\n" in err


def _explained(cause: str, code: str = "", help_text: str = "", snippet: str = "") -> str:
    # how fnox 1.54.0 prints an error with NO_GRAPHICS set: no box, no colour, no wrapped line
    lines = [f"Error: {cause}", "    Diagnostic severity: error", *([snippet] if snippet else [])]
    lines += [f"diagnostic help: {help_text}"] if help_text else []
    lines += [f"diagnostic code: {code}", "For more details, see:", "https://x"] if code else []
    return "\n".join([*lines, "", ""])


def _failed_get(
    monkeypatch: pytest.MonkeyPatch,
    stderr: str,
    seeds: dict[str, str | None] | None = None,
    sources: dict[str, SeedSource] | None = None,
) -> SecretError:
    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
    with pytest.raises(SecretError) as caught:
        fetch_from_fnox("MY_KEY", seeds, sources)
    return caught.value


PROVIDER_SENTENCES = {
    "fnox::provider::auth_failed": (
        "fnox reported an authentication failure (fnox::provider::auth_failed)"
    ),
    "fnox::provider::cli_failed": (
        "fnox reported that the provider's command failed (fnox::provider::cli_failed)"
    ),
    "fnox::provider::secret_not_found": (
        "fnox reported that the provider did not find a secret (fnox::provider::secret_not_found)"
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
        assert message.splitlines()[-1] == f"{command} MY_KEY >/dev/null"
        assert "fake-" not in message

    @pytest.mark.parametrize(
        ("code", "sentence"),
        [
            ("fnox::config::invalid_toml", "fnox read TOML that is not valid, or"),
            ("fnox::config::not_found", "fnox found no config file"),
            ("fnox::config::read_failed", "fnox could not read one of the files it uses"),
            ("fnox::config::validation_failed", "fnox refuses its config as not valid"),
            ("fnox::encryption::age::identity_not_found", "no age key at its default path"),
            ("fnox::encryption::age::identity_read_failed", "could not read the age key file"),
            ("fnox::not_in_build", "this build of fnox leaves out a feature"),
            (
                "fnox::provider::cli_not_found",
                "fnox reported that the provider's command was not found",
            ),
            ("fnox::secret::not_found", "the active fnox profile does not declare the key"),
        ],
    )
    @pytest.mark.parametrize("form", ["explained", "first-line", "brackets"])
    def test_a_known_code_gets_bakes_own_sentence_and_none_of_fnoxs_text(
        self, code: str, sentence: str, form: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        snippet = (
            "Begin snippet for /fake-folder/fnox.toml starting at line 2, column 1\n\n"
            'snippet line 2: K = { default = "fake-default" }\n'
            "    label at line 2, column 20: fake-label"
        )
        stderr = {
            "explained": _explained(
                "cannot use 'fake-cause'", code, "Did you mean 'fake-name'?", snippet
            ),
            "first-line": (
                f"Error: {code} (link)\n\n  x cannot use 'fake-cause'\n  help: fake-help"
            ),
            "brackets": f"error[{code}]: cannot use 'fake-cause'\n  help: fake-help",
        }[form]
        lines = _failed_get(monkeypatch, stderr).message.splitlines()
        assert sentence in lines[0]
        assert lines[0].endswith(f" ({code})")
        extra = [FNOX_NEXT_STEPS[code]] if code in FNOX_NEXT_STEPS else []
        assert lines[1:-2] == [*extra, *FETCH_CHECKS.splitlines()]
        assert "fake-" not in str(lines)

    def test_a_missing_secret_gets_the_seed_lines_and_no_general_checks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        code = "fnox::provider::secret_not_found"
        for name in ("FNOX_A_TOKEN", "FNOX_B_TOKEN"):
            monkeypatch.delenv(name, raising=False)
        seeds = {"FNOX_A_TOKEN": "fake-a", "FNOX_B_TOKEN": None}
        error = _failed_get(monkeypatch, _explained("x", code), seeds)
        assert error.message.splitlines()[1:-2] == [
            FROM_STORE.replace(BWS_SEED, "FNOX_A_TOKEN"),
            NOT_SET.replace(BWS_SEED, "FNOX_B_TOKEN"),
            FNOX_NEXT_STEPS[code],
        ]

    @pytest.mark.parametrize("prefix", ["Error: ", "error: "], ids=["fnox-1.54", "fnox-1.58"])
    def test_no_config_file_is_told_without_the_folder_fnox_names(
        self, prefix: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cause = "No configuration file found in /fake-folder or any parent directory"
        message = _failed_get(monkeypatch, f"{prefix}{cause}\n  help: Run fake-help\n").message
        assert message.startswith("fnox get MY_KEY failed: fnox found no config file\nCheck that ")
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
        assert caught.value.message.startswith("fnox config-files failed: fnox read TOML that")
        assert "\nCheck the fnox config files of this project.\n" in caught.value.message
        assert caught.value.message.endswith("\nfnox config-files >/dev/null")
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
        assert FNOX_NEXT_STEPS.get(code, "\nCheck ") in message
        assert message.endswith(f"\n{seed}fnox --if-missing error get MY_KEY >/dev/null")
        assert "fake-" not in message

    @pytest.mark.parametrize(
        "stderr",
        [
            "Error: fnox::FAKE_VALUE (link)",
            "error[fnox::FAKE_VALUE]: no provider",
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

    @pytest.mark.parametrize("shape", ["error[{}]: {}", "Error: {} (link)\n{}"])
    def test_a_providers_text_shaped_like_not_found_does_not_hide_the_real_code(
        self, shape: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        code = "fnox::provider::cli_failed"
        imitation = shape.format("fnox::secret::not_found", "gone")
        stderr = shape.format(code, f"bws failed\n{imitation}")
        message = _failed_get(monkeypatch, stderr).message
        assert message.startswith(f"fnox get MY_KEY failed: {PROVIDER_SENTENCES.get(code, code)}\n")

    @pytest.mark.parametrize(
        "stderr",
        [
            _explained(
                f"bws failed\nerror[fnox::secret::not_found]: gone\n{ANSWER}",
                "fnox::provider::cli_failed",
            ),
            "error[fnox::provider::cli_failed]: bws failed\n"
            + _explained(f"gone\n{ANSWER}", "fnox::secret::not_found"),
            "WARN bws failed\nError: gone\n"
            f"error[fnox::provider::cli_failed]: bws failed\n{ANSWER}",
            "WARN bws failed\nError: gone\n    Diagnostic severity: error\n"
            f"error[fnox::provider::cli_failed]: bws failed\n{ANSWER}",
            "WARN bws failed\nError: gone\nerror[fnox::provider::cli_failed]: bws failed\n"
            f"diagnostic code: fnox::secret::not_found\n{ANSWER}",
        ],
        ids=[
            "before-1.58",
            "from-1.58",
            "from-1.58-after-a-warning",
            "from-1.58-after-a-warning-with-a-severity",
            "from-1.58-after-a-warning-and-before-a-code",
        ],
    )
    def test_a_providers_text_in_the_error_format_of_another_fnox_does_not_hide_a_rejection(
        self, stderr: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        error = _failed_get(monkeypatch, stderr, {"FNOX_A_TOKEN": "fake-seed"})
        assert isinstance(error, ProviderRejectedError)
        assert "(fnox::provider::cli_failed)\n" in error.message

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
        with pytest.raises(SecretError, match=r"\nfnox get MY_KEY >/dev/null$"):
            fetch_from_fnox("MY_KEY")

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

    def test_a_fnox_that_does_not_run_gets_only_its_own_advice(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lines = _failed_get(monkeypatch, "").message.splitlines()
        assert lines[0] == f"fnox get MY_KEY failed: {FNOX_DOES_NOT_RUN}"
        assert lines[1].startswith("To see why, ")

    def test_a_failed_listing_by_a_fnox_that_does_not_run_gets_only_its_own_advice(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")

        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake_run)
        with pytest.raises(SecretError) as caught:
            fetch_from_fnox("MY_KEY")
        lines = caught.value.message.splitlines()
        assert lines[0] == f"fnox config-files failed: {FNOX_DOES_NOT_RUN}"
        assert lines[1].startswith("To see why, ")

    @pytest.mark.parametrize("code", ["fnox::config::invalid_toml", "fnox::config::error"])
    def test_the_checks_name_the_config_file_and_an_optional_key_with_no_value(
        self, code: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = _failed_get(monkeypatch, _explained("fake-cause", code)).message
        assert "the fnox config is correct" in message
        assert "an optional key may have no value" in message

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
            "fnox get MY_KEY failed: fnox reported that the provider's command failed "
            "(fnox::provider::cli_failed)\n"
            "FNOX_A_TOKEN was passed from the store."
        )
        assert "Check your configuration" not in error.message


BWS_SEED = "FNOX_BWS_ACCESS_TOKEN"
FROM_STORE = (
    f"{BWS_SEED} was passed from the store. To replace it, run `bake secret set {BWS_SEED}`."
)
FROM_ENV = (
    "{} was passed from the environment. Update or unset it there, and run the same command again."
)
NOT_SET = f"{BWS_SEED} is not set. To save it, run `bake setup-fnox`."


@dataclasses.dataclass(frozen=True)
class _Passed:
    line: str | None
    seeds: dict[str, str | None]
    exported: str | None = None
    sources: dict[str, SeedSource] | None = None
    read: str = ""


# one of each kind: no provider, one that refuses, one out of reach, a missing key or profile
QUICK_CODES = {
    "fnox::command::execution_failed",
    "fnox::config::invalid_toml",
    "fnox::encryption::age::decrypt_failed",
    "fnox::io::error",
    "fnox::not_in_build",
    "fnox::profile::not_found",
    "fnox::provider::api_error",
    "fnox::provider::auth_failed",
    "fnox::provider::cli_failed",
    "fnox::provider::timed_out",
    "fnox::secret::not_found",
}


@pytest.mark.parametrize(
    "case",
    [
        _Passed(FROM_STORE, {BWS_SEED: "fake-seed"}, read=f"bake secret get {BWS_SEED}"),
        _Passed(
            FROM_STORE,
            {BWS_SEED: "fake-seed"},
            "BWS_ACCESS_TOKEN",
            {BWS_SEED: "stored"},
            f"env -u BWS_ACCESS_TOKEN bake secret get {BWS_SEED}",
        ),
        _Passed(FROM_ENV.format(BWS_SEED), {BWS_SEED: "fake-seed"}, BWS_SEED),
        _Passed(FROM_ENV.format("BWS_ACCESS_TOKEN"), {BWS_SEED: "fake-seed"}, "BWS_ACCESS_TOKEN"),
        _Passed(NOT_SET, {BWS_SEED: None}),
        _Passed(None, {}),
    ],
    ids=["stored", "stored-equals-exported", "exported", "fallback", "unset", "no-seed"],
)
@pytest.mark.parametrize(
    "code",
    mark_slow_except(
        QUICK_CODES,
        (
            (code, pytest.param(code))
            for code in sorted(FNOX_ERROR_CODES - {PROVIDER_SECRET_NOT_FOUND})
        ),
    ),
)
def test_every_unclear_failed_fetch_tells_where_the_seed_came_from_and_ends_with_the_command(
    code: str, case: _Passed, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (BWS_SEED, "BWS_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    if case.exported:
        monkeypatch.setenv(case.exported, "fake-seed")
    error = _failed_get(monkeypatch, _explained("fake-cause", code), case.seeds, case.sources)
    first, *told, last = error.message.splitlines()
    assert first.startswith("fnox get MY_KEY failed: ")
    assert first.endswith((f": {code}", f" ({code})"))
    assert [line for line in told if "ACCESS_TOKEN" in line] == ([case.line] if case.line else [])
    assert (error.hint == NOT_SET) == (case.line == NOT_SET)
    assert sum("this machine is online" in line for line in told) == 1
    assert told[-1].startswith("To see why, ")
    assignment = f'{BWS_SEED}="$({case.read})" ' if case.read else ""
    assert last == f"{assignment}fnox --if-missing error get MY_KEY >/dev/null"
    assert "reject" not in error.message.replace(code, "")
    assert "fake-" not in error.message
