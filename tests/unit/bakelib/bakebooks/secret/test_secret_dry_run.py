import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import CallableFetchFn, FetchFn, NullFetchFn, UserInputFetchFn
from bakelib.refreshable_cache.fnox import SeedSecretFetchFn

TYPED = "DEMO_TYPED"
FETCHED = "DEMO_FETCHED"
SEED = "DEMO_SEED"
ASKED = "DEMO_ASKED"


def _refuse(*_: object) -> str:
    raise AssertionError("a dry run fetched or prompted")


class _Book(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            NullFetchFn[str | None](TYPED),
            CallableFetchFn[str | None](FETCHED, fetch=_refuse),
        )


def _dry_run(bakebook: SecretUtils, *args: str) -> Result:
    obj = context(dry_run=True).obj
    return CliRunner().invoke(bakebook._app, ["secret", *args], input="fake-new", obj=obj)


@pytest.mark.parametrize(
    ("args", "said"),
    [
        (("set", TYPED), [f"Would save {TYPED} in the system keyring"]),
        (("del", TYPED), [f"Would delete {TYPED} from the system keyring"]),
        (
            ("del", "--all"),
            [
                "Would delete every tracked secret (namespace: bakebook):",
                *(f"Would delete {key} from the system keyring" for key in (TYPED, FETCHED)),
            ],
        ),
        (("refresh", FETCHED), [f"Would refresh {FETCHED} in the system keyring"]),
    ],
    ids=["set", "del", "del-all", "refresh"],
)
def test_dry_run_says_what_would_happen_and_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...], said: list[str]
) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", _refuse)
    bakebook = _Book()
    for key in (TYPED, FETCHED):
        bakebook.vault().set(key, "fake-old")

    result = _dry_run(bakebook, *args)

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.output).splitlines() == said
    for key in (TYPED, FETCHED):
        assert bakebook.vault().get(key) == "fake-old"


def test_dry_run_del_of_a_key_that_is_not_stored_says_so() -> None:
    result = _dry_run(_Book(), "del", TYPED)

    assert result.exit_code == 0, result.output
    said = f"Nothing to delete: the system keyring holds no {TYPED}.\n"
    assert strip_ansi(result.stdout) == said


@pytest.mark.parametrize(
    ("key", "stored", "said"),
    [
        (TYPED, True, f"Would print {TYPED} from the system keyring"),
        (FETCHED, True, f"Would print {FETCHED} from the system keyring"),
        (FETCHED, False, f"Would fetch {FETCHED}, save it in the system keyring and print it"),
    ],
    ids=["typed", "cached", "not-cached"],
)
def test_dry_run_get_gives_a_command_substitution_nothing(
    key: str, stored: bool, said: str
) -> None:
    bakebook = _Book()
    if stored:
        bakebook.vault().set(key, "fake-old")

    result = _dry_run(bakebook, "get", key)

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert strip_ansi(result.stderr).splitlines() == [said]


@pytest.mark.parametrize("command", ["get", "set", "del", "refresh"])
def test_dry_run_still_refuses_an_untracked_key(command: str) -> None:
    result = _dry_run(_Book(), command, "UNKNOWN")

    assert result.exit_code == 1
    assert "Would" not in result.output


class _SeedAndAsked(_Book):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            *super().get_secret_fetch_fns(),
            SeedSecretFetchFn(SEED),
            UserInputFetchFn(ASKED),
        )


def _run(bakebook: SecretUtils, *args: str, dry_run: bool) -> tuple[int, str]:
    obj = context(dry_run=dry_run).obj
    result = CliRunner().invoke(bakebook._app, ["secret", *args], obj=obj)
    return result.exit_code, strip_ansi(result.stderr)


@pytest.mark.parametrize("key", [TYPED, SEED, ASKED])
def test_dry_run_refresh_fails_as_the_real_one_does_with_nothing_to_fetch(key: str) -> None:
    bakebook = _SeedAndAsked()
    real = _run(bakebook, "refresh", key, dry_run=False)

    assert _run(bakebook, "refresh", key, dry_run=True) == real
    assert real[0] == 1
    assert "nothing was fetched" in real[1]


@pytest.mark.parametrize("stored", [True, False])
def test_refresh_with_nothing_to_fetch_names_set_for_an_unset_key(stored: bool) -> None:
    bakebook = _Book()
    if stored:
        bakebook.vault().set(TYPED, "fake-old")

    code, stderr = _run(bakebook, "refresh", TYPED, dry_run=False)

    assert code == 1
    assert (f"Run `bake secret set {TYPED}` to store a value." in stderr) is not stored


@pytest.mark.parametrize("key", [TYPED, SEED, ASKED])
def test_dry_run_get_fails_as_the_real_one_does_with_nothing_stored_or_fetchable(key: str) -> None:
    bakebook = _SeedAndAsked()
    real = _run(bakebook, "get", key, dry_run=False)

    assert _run(bakebook, "get", key, dry_run=True) == real
    assert real[0] == 1
    assert key in real[1]


@pytest.mark.parametrize("source", ["environment", "terminal"])
def test_dry_run_get_of_a_key_that_would_be_asked_for_asks_nothing(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    if source == "environment":
        monkeypatch.setenv(ASKED, "fake-new")
    else:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", _refuse)

    result = _dry_run(_SeedAndAsked(), "get", ASKED)

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert "fake-new" not in result.stderr
    assert f"Would fetch {ASKED}" in strip_ansi(result.stderr)


@pytest.mark.parametrize("source", ["environment", "terminal"])
def test_dry_run_refresh_of_a_key_that_would_be_asked_for_asks_nothing(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    if source == "environment":
        monkeypatch.setenv(ASKED, "fake-new")
    else:
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", _refuse)
    bakebook = _SeedAndAsked()
    bakebook.vault().set(ASKED, "fake-old")

    result = _dry_run(bakebook, "refresh", ASKED)

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stdout) == f"Would refresh {ASKED} in the system keyring\n"
    assert bakebook.vault().get(ASKED) == "fake-old"


def test_dry_run_bare_refresh_warns_of_each_key_with_nothing_to_fetch() -> None:
    result = _dry_run(_SeedAndAsked(), "refresh")

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stdout) == f"Would refresh {FETCHED} in the system keyring\n"
    warnings = " ".join(strip_ansi(result.stderr).split())
    for key in (TYPED, SEED, ASKED):
        assert f"Secret '{key}' not refreshed: nothing was fetched" in warnings
