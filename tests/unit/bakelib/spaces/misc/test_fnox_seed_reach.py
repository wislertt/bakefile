import os
from collections.abc import Mapping
from typing import ClassVar

import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import FnoxSpace
from bakelib.refreshable_cache import MemoryCache, SecretError
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import flat
from tests.utils.fake_fnox import AUTH_FAILED, LOST_KEY, FakeFnox

runner = CliRunner()

SEED = "FNOX_BWS_ACCESS_TOKEN"
FALLBACK = "BWS_ACCESS_TOKEN"

pytestmark = pytest.mark.usefixtures("scratch_machine")


class Book(FnoxSpace):
    fnox_secrets = ("API_KEY", "DB_KEY")
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Bitwarden token"}


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch) -> FakeFnox:
    for name in (SEED, FALLBACK, "FNOX_OTHER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    fake = FakeFnox(
        remote={"API_KEY": "fake-api", "DB_KEY": "fake-db"}, credentials={SEED: "fake-seed"}
    )
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


def _store(name: str, value: str) -> None:
    Book().vault().set(name, value)
    MemoryCache._storage.clear()


def _bake(*args: str) -> Result:
    MemoryCache._storage.clear()
    return invoke_in_bake(Book(), ["secret", *args], obj=context().obj)


def _changed_names(before: dict[str, str]) -> list[str]:
    now = dict(os.environ)
    return sorted(name for name in before.keys() | now if before.get(name) != now.get(name))


def test_only_the_fetching_fnox_call_receives_a_stored_seed(fnox: FakeFnox) -> None:
    _store(SEED, "fake-seed")
    before = dict(os.environ)

    result = _bake("get", "API_KEY")

    assert (result.exit_code, result.stdout.strip()) == (0, "fake-api"), result.output
    assert _changed_names(before) == []
    received = [argv[2:4] for argv, env in zip(fnox.calls, fnox.envs, strict=True) if SEED in env]
    assert received == [["get", "API_KEY"]]


@pytest.fixture
def no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("a seed is asked for only by setup-fnox")

    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", refuse)


@pytest.mark.usefixtures("fnox", "no_prompt")
@pytest.mark.parametrize(
    ("env", "stored", "expected"),
    [
        ({SEED: "fake-own", FALLBACK: "fake-fallback"}, "fake-stored", {SEED: "fake-own"}),
        ({FALLBACK: "fake-fallback"}, "fake-stored", {SEED: "fake-fallback"}),
        ({SEED: ""}, "fake-stored", {SEED: "fake-stored"}),
        ({}, "fake-stored", {SEED: "fake-stored"}),
        ({}, None, {}),
    ],
    ids=["own-variable", "fallback-variable", "empty-variable", "store", "not-set"],
)
def test_get_seed_secrets_takes_the_environment_before_the_store(
    env: dict[str, str],
    stored: str | None,
    expected: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if stored:
        _store(SEED, stored)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    assert Book().get_seed_secrets() == expected


@pytest.mark.usefixtures("no_prompt")
def test_get_seed_secrets_does_not_call_a_seed_it_cannot_read_unset(fnox: FakeFnox) -> None:
    fnox.fails["get"] = LOST_KEY[0]
    with pytest.raises(SecretError, match=LOST_KEY[0]):
        Book().get_seed_secrets()


@pytest.mark.usefixtures("fnox")
@pytest.mark.parametrize("variable", [None, SEED, FALLBACK], ids=["store", "own", "fallback"])
def test_github_actions_masks_a_seed_and_a_resolved_value(
    variable: str | None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    if variable:
        monkeypatch.setenv(variable, "fake-seed")
    else:
        _store(SEED, "fake-seed")
    monkeypatch.setattr(bake_settings, "github_actions", True)

    assert Book().get_seed_secrets() == {SEED: "fake-seed"}
    assert "::add-mask::fake-seed\n" in capsys.readouterr().err

    MemoryCache._storage.clear()
    monkeypatch.setitem(os.environ, SEED, "fake-seed")
    assert Book().resolve_secret("API_KEY") == "fake-api"
    assert capsys.readouterr().err == "\n::add-mask::fake-seed\n\n::add-mask::fake-api\n"


@pytest.mark.usefixtures("no_prompt")
def test_resolve_secret_goes_past_the_cache(fnox: FakeFnox) -> None:
    _store(SEED, "fake-seed")
    _store("API_KEY", "fake-old")
    fnox.calls.clear()

    assert Book().resolve_secret("API_KEY") == "fake-api"

    assert not [argv for argv in fnox.calls if "bakebook__API_KEY" in argv]
    assert _bake("get", "API_KEY").stdout.strip() == "fake-old"


@pytest.mark.usefixtures("no_prompt")
@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ("", "fnox has no value for 'API_KEY'. Check its entry in fnox.toml."),
        (
            "\n",
            "Secret 'API_KEY' is empty in the remote or, with fnox, in its `default` in fnox.toml. "
            "Give it a value there, then run the same command again.",
        ),
    ],
    ids=["no-value", "empty-value"],
)
def test_get_get_secret_and_resolve_secret_refuse_an_empty_answer_alike(
    fnox: FakeFnox, answer: str, message: str
) -> None:
    _store(SEED, "fake-seed")
    fnox.remote["API_KEY"] = answer

    result = _bake("get", "API_KEY")
    assert (result.exit_code, result.stdout) == (1, "")
    assert message in flat(strip_ansi(result.stderr))
    for read in (Book().get_secret, Book().resolve_secret):
        MemoryCache._storage.clear()
        with pytest.raises(SecretError) as caught:
            read("API_KEY")
        assert caught.value.message == message


def test_resolve_secret_of_a_key_with_no_value_adds_the_cause_of_an_unreadable_store(
    fnox: FakeFnox,
) -> None:
    _store(SEED, "fake-seed")
    fnox.remote["API_KEY"] = ""
    fnox.credentials = {}
    fnox.fails["get"] = LOST_KEY[0]

    with pytest.raises(SecretError) as caught:
        Book().resolve_secret("API_KEY")

    assert "fnox has no value for 'API_KEY'. Check its entry in fnox.toml." in caught.value.message
    assert LOST_KEY[0] in caught.value.message


@pytest.mark.usefixtures("no_prompt")
def test_resolve_secret_names_an_unreadable_store_when_the_fetch_failed(fnox: FakeFnox) -> None:
    fnox.fails["get"] = LOST_KEY[0]
    with pytest.raises(SecretError) as caught:
        Book().resolve_secret("API_KEY")
    assert AUTH_FAILED in caught.value.message
    assert LOST_KEY[0] in caught.value.message
    assert "not set" not in caught.value.message


FROM_THE_STORE = f"{SEED} was passed from the store. To replace it, run `bake secret set {SEED}`."


def _from_the_environment(variable: str) -> str:
    return (
        f"{variable} was passed from the environment. Update or unset it there, "
        "and run the same command again."
    )


@pytest.mark.usefixtures("fnox", "no_prompt")
@pytest.mark.parametrize(
    ("variable", "expected", "unexpected"),
    [
        (None, FROM_THE_STORE, "from the environment"),
        (SEED, _from_the_environment(SEED), "from the store"),
        (FALLBACK, _from_the_environment(FALLBACK), "from the store"),
    ],
    ids=["store", "own-variable", "fallback-variable"],
)
def test_the_error_for_a_rejected_seed_says_where_it_came_from(
    variable: str | None, expected: str, unexpected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(SEED, "fake-expired")
    if variable:
        monkeypatch.setenv(variable, "fake-expired")

    result = _bake("get", "API_KEY")
    with pytest.raises(SecretError) as caught:
        Book().resolve_secret("API_KEY")

    assert result.exit_code == 1
    printed = " ".join(result.stderr.replace("│", " ").split())
    for error in (printed, caught.value.message):
        assert AUTH_FAILED in error
        assert expected in error
        assert unexpected not in error
        assert "fake-expired" not in error


@pytest.mark.usefixtures("fnox")
def test_a_rejection_names_the_source_of_each_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    class Two(Book):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Bitwarden", "FNOX_OTHER_TOKEN": ""}

    _store(SEED, "fake-expired")
    monkeypatch.setenv("FNOX_OTHER_TOKEN", "fake-other")

    with pytest.raises(SecretError) as caught:
        Two().resolve_secret("API_KEY")

    assert FROM_THE_STORE in caught.value.message
    assert _from_the_environment("FNOX_OTHER_TOKEN") in caught.value.message


@pytest.mark.usefixtures("fnox", "no_prompt")
def test_a_rejection_with_a_missing_seed_also_names_the_exported_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Two(Book):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_OTHER_TOKEN": "Other", SEED: ""}

    monkeypatch.setenv("FNOX_OTHER_TOKEN", "fake-expired")

    result = runner.invoke(Two()._app, ["secret", "get", "API_KEY"], obj=context().obj)

    printed = " ".join(result.stderr.replace("│", " ").split())
    assert result.exit_code == 1
    assert _from_the_environment("FNOX_OTHER_TOKEN") in printed
    assert f"{SEED} is not set. To save it, run `bake setup-fnox`." in printed
    assert "fake-expired" not in printed


@pytest.mark.usefixtures("fnox", "no_prompt")
@pytest.mark.parametrize("command", ["get", "refresh"])
def test_a_missing_seed_is_not_asked_for_and_names_setup_fnox(command: str) -> None:
    result = _bake(command, SEED)
    assert result.exit_code == 1
    assert SEED in result.stderr
    assert "bake setup-fnox" in result.stderr


@pytest.mark.usefixtures("fnox", "no_prompt")
@pytest.mark.parametrize("variable", [SEED, FALLBACK])
def test_get_of_an_exported_seed_stores_nothing(
    variable: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(variable, "fake-exported")
    assert _bake("get", SEED).stdout.strip() == "fake-exported"
    monkeypatch.delenv(variable)
    assert Book().get_seed_secrets() == {}


@pytest.mark.usefixtures("no_prompt")
@pytest.mark.parametrize("variable", [SEED, FALLBACK])
def test_a_blank_exported_seed_leaves_the_stored_one_in_use(
    variable: str, fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(SEED, "fake-seed")
    monkeypatch.setenv(variable, " \t\n")

    assert f"{MARKS.ok} {SEED}  saved on this machine" in _bake("list").stdout
    assert _bake("get", SEED).stdout.strip() == "fake-seed"
    assert _bake("get", "API_KEY").stdout.strip() == "fake-api"
    fetches = [
        env[SEED]
        for argv, env in zip(fnox.calls, fnox.envs, strict=True)
        if argv[2:4] == ["get", "API_KEY"]
    ]
    assert fetches == ["fake-seed"]


@pytest.mark.usefixtures("fnox", "no_prompt")
@pytest.mark.parametrize("exported", [False, True])
def test_refresh_of_a_stored_seed_keeps_it_and_exits_1(
    exported: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(SEED, "fake-stored")
    if exported:
        monkeypatch.setenv(SEED, "fake-exported")

    result = _bake("refresh", SEED)

    monkeypatch.delenv(SEED, raising=False)
    assert result.exit_code == 1
    assert f"{MARKS.fail} {SEED}  not refreshed" in result.stderr
    assert "bake setup-fnox" in result.stderr
    assert Book().get_seed_secrets() == {SEED: "fake-stored"}


@pytest.mark.usefixtures("fnox", "no_prompt")
def test_a_bare_refresh_goes_on_past_a_seed() -> None:
    _store(SEED, "fake-seed")
    _store("API_KEY", "fake-old")

    result = _bake("refresh")

    assert result.exit_code == 0, result.output
    assert f"{MARKS.warn} {SEED}  kept, nothing fetched" in result.stderr
    assert f"{MARKS.ok} refresh  2 refreshed, 1 kept" in result.stderr
    assert "bake setup-fnox" in result.stderr
    assert _bake("get", "API_KEY").stdout.strip() == "fake-api"
    assert Book().get_seed_secrets() == {SEED: "fake-seed"}


@pytest.mark.usefixtures("fnox")
def test_a_second_bakebook_still_lists_a_stored_seed_as_stored() -> None:
    _store(SEED, "fake-seed")
    Book().vault()
    assert f"{MARKS.ok} {SEED}  saved on this machine" in _bake("list").stdout


@pytest.mark.parametrize("variable", [SEED, FALLBACK])
def test_a_dry_run_get_names_the_variable_an_exported_seed_comes_from(
    fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    _ = fnox
    monkeypatch.setenv(variable, "fake-exported")

    result = runner.invoke(Book()._app, ["secret", "get", SEED], obj=context(dry_run=True).obj)

    assert (result.exit_code, result.stdout) == (0, ""), result.output
    said = f"● Would print {SEED} from the environment variable {variable}\n"
    assert strip_ansi(result.stderr) == said
