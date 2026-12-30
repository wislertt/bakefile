from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

import pytest
from typer.testing import CliRunner

from bake.cli.common.context import context
from bake.utils.settings import bake_settings
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import FetchFn, NullFetchFn, SecretError
from bakelib.spaces.misc.fnox import FnoxSpace
from tests.utils.cli import flat

KEY = "DEMO_TOKEN"

EXACT_VALUES = {
    "markup": "[red]x[/red]",
    "bracketed": "[abc]",
    "stray-closing-tag": "a[/x]b",
    "emoji-code": "a:smile:b",
    "tab": "a\tb",
    "json": '{"id": 12, "on": true}',
    "url": "https://example.com/a?b=1",
    "digits": "1234567890",
    "ansi": "\x1b[31mred\x1b[0m",
    "outer-spaces": "  a b \t",
    "lines": "one\r\n\n two\nthree\n",
    "long": "word " * 60,
    "non-ascii": "p\u00e4ss\u2713",
}


@pytest.fixture(params=[False, True], ids=["local", "github-actions"])
def github_actions(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    monkeypatch.setattr(bake_settings, "github_actions", request.param)
    return request.param


class _Typed(SecretUtils):
    def get_secret_namespace(self) -> str:
        return "test-secret-get"

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (NullFetchFn[str | None](KEY),)


@pytest.mark.usefixtures("github_actions")
@pytest.mark.parametrize("value", EXACT_VALUES.values(), ids=EXACT_VALUES)
def test_get_prints_the_exact_value_and_one_newline(value: str) -> None:
    bakebook = _Typed()
    bakebook.vault().set(KEY, value)

    result = CliRunner().invoke(bakebook._app, ["secret", "get", KEY], obj=context().obj)

    assert result.exit_code == 0
    assert result.stdout_bytes == f"{value}\n".encode()


FETCHED = "fake-one\n50%\n"
MASKS = "\n::add-mask::fake-one\n::add-mask::50%25\n"


@dataclass(frozen=True)
class _Remote(FetchFn[str | None]):
    value: str | None = FETCHED

    def __call__(self) -> str | None:
        return self.value


class _Fetched(_Typed):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (_Remote(KEY),)


def test_get_masks_a_fetched_and_a_cached_value_on_stderr(github_actions: bool) -> None:
    for _source in ("fetched", "cached"):
        result = CliRunner().invoke(_Fetched()._app, ["secret", "get", KEY], obj=context().obj)

        assert result.stdout == f"{FETCHED}\n"
        assert result.stderr == (MASKS if github_actions else "")


def test_get_secret_masks_a_fetched_and_a_cached_value_on_stderr(
    github_actions: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    for _source in ("fetched", "cached"):
        assert _Fetched().get_secret(KEY) == FETCHED

        assert capsys.readouterr() == ("", MASKS if github_actions else "")


@pytest.mark.parametrize("args", [("refresh", KEY), ("refresh",), ("list",)], ids=" ".join)
def test_other_commands_mask_what_they_read_or_fetch_on_stderr(
    args: tuple[str, ...], github_actions: bool
) -> None:
    bakebook = _Fetched()
    bakebook.vault().set(KEY, FETCHED)

    result = CliRunner().invoke(bakebook._app, ["secret", *args], obj=context().obj)

    assert result.exit_code == 0
    assert "fake-one" not in result.stdout
    assert ("::add-mask::" in result.stderr) == github_actions
    assert (MASKS in result.stderr) == github_actions


@pytest.mark.usefixtures("scratch_machine")
def test_a_stored_seed_is_masked_when_bake_reads_it(
    github_actions: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    class Seeded(FnoxSpace):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_DEMO_SEED": "demo seed"}

    Seeded()._file_cache("FNOX_DEMO_SEED").set("fake-seed")
    capsys.readouterr()

    assert Seeded().get_secret("FNOX_DEMO_SEED") == "fake-seed"

    assert ("::add-mask::fake-seed\n" in capsys.readouterr().err) == github_actions


def test_get_of_an_unset_key_with_nothing_to_fetch_names_the_command_that_sets_it() -> None:
    result = CliRunner().invoke(_Typed()._app, ["secret", "get", KEY], obj=context().obj)

    assert result.exit_code == 1
    assert result.stdout == ""
    output = flat(result.stderr)
    assert f"Secret '{KEY}' not found. Run `bake secret set {KEY}` to save a value." in output


def _fetches(value: str | None) -> SecretUtils:
    class Fetches(_Typed):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (_Remote(KEY, value=value),)

    return Fetches()


def _get(bakebook: SecretUtils) -> str:
    result = CliRunner().invoke(bakebook._app, ["secret", "get", KEY], obj=context().obj)
    assert result.exit_code == 1
    assert result.stdout == ""
    return flat(result.stderr)


EMPTY_IN_REMOTE = (
    f"Secret '{KEY}' is empty in the remote or, with fnox, in its `default` in fnox.toml. "
    "Give it a value there, then run the same command again."
)


def test_get_and_get_secret_say_an_empty_fetch_is_empty_in_the_remote() -> None:
    output = _get(_fetches(""))

    assert EMPTY_IN_REMOTE in output
    assert "bake secret set" not in output
    with pytest.raises(SecretError) as caught:
        _fetches("").get_secret(KEY)
    assert caught.value.message == EMPTY_IN_REMOTE


def test_a_fetch_of_only_spaces_is_kept() -> None:
    assert _fetches("  ").get_secret(KEY) == "  "


def test_get_of_a_fetch_that_returns_none_says_no_value() -> None:
    output = _get(_fetches(None))

    assert (
        f"Secret '{KEY}' not found: its fetch returned no value. "
        f"Give it a value in the remote, then run `bake secret get {KEY}` again."
    ) in output
    assert _fetches(None).get_secret(KEY) is None
