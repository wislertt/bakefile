import pytest
from typer.testing import Result

from bake.cli.common.context import context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import (
    CallableFetchFn,
    FetchFn,
    NullFetchFn,
    SecretError,
    UserInputFetchFn,
)
from bakelib.refreshable_cache.fnox import SeedSecretFetchFn
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import record_terminal

TYPED = "DEMO_TYPED"
FETCHED = "DEMO_FETCHED"
SEED = "DEMO_SEED"
ASKED = "DEMO_ASKED"
STORE = "the system keyring on this machine"


@pytest.fixture(autouse=True)
def not_in_github_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", False)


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
    return invoke_in_bake(bakebook, ["secret", *args], stdin="fake-new", obj=obj)


@pytest.mark.parametrize(
    ("args", "said"),
    [
        (("set", TYPED), [f"{MARKS.start} {TYPED}  would save in {STORE}"]),
        (("del", TYPED), [f"{MARKS.start} {TYPED}  would delete from {STORE}"]),
        (
            ("del", "--all"),
            [
                f"{MARKS.start} {FETCHED}  would delete from {STORE}",
                f"{MARKS.start} {TYPED}    would delete from {STORE}",
                "",
                f"{MARKS.start} del  would delete 2 (namespace: bakebook)",
            ],
        ),
        (("refresh", FETCHED), [f"{MARKS.start} {FETCHED}  would refresh in {STORE}"]),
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
    assert strip_ansi(result.stdout).splitlines() == said
    assert result.stderr == ""
    for key in (TYPED, FETCHED):
        assert bakebook.vault().get(key) == "fake-old"


def test_dry_run_del_of_a_key_that_is_not_stored_says_so() -> None:
    result = _dry_run(_Book(), "del", TYPED)

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stdout) == f"{MARKS.skip} {TYPED}  not stored in the system keyring\n"


def test_dry_run_del_all_counts_the_keys_that_are_not_stored() -> None:
    bakebook = _Book()
    bakebook.vault().set(TYPED, "fake-old")

    result = _dry_run(bakebook, "del", "--all")

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stdout).splitlines() == [
        f"{MARKS.skip} {FETCHED}  not stored in the system keyring",
        f"{MARKS.start} {TYPED}    would delete from {STORE}",
        "",
        f"{MARKS.start} del  would delete 1, 1 not stored (namespace: bakebook)",
    ]


def test_dry_run_del_all_without_tracked_keys_says_so() -> None:
    result = _dry_run(SecretUtils(), "del", "--all")

    assert (result.exit_code, result.stdout) == (0, "No tracked secrets.\n")


def test_dry_run_del_all_that_fails_for_one_key_says_so_on_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bakebook = _Book()
    for key in (TYPED, FETCHED):
        bakebook.vault().set(key, "fake-old")

    def refuse(_: str) -> None:
        raise SecretError("refused")

    monkeypatch.setattr(bakebook.vault().get_cache(FETCHED), "check_usable", refuse)

    result = _dry_run(bakebook, "del", "--all")

    assert (result.exit_code, result.stdout) == (1, "")
    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.fail} {FETCHED}  not deleted",
        f"  {MARKS.gutter} refused",
        f"{MARKS.start} {TYPED}    would delete from {STORE}",
        "",
        f"{MARKS.fail} del  1 not deleted, would delete 1 (namespace: bakebook)",
        f"  {MARKS.gutter} No remote was changed.",
    ]


@pytest.mark.parametrize("coloured", [True, False])
def test_only_the_mark_of_a_dry_run_row_has_colour(
    monkeypatch: pytest.MonkeyPatch, coloured: bool
) -> None:
    bakebook = _Book()
    bakebook.vault().set(TYPED, "fake-old")
    shown, terminal = record_terminal(coloured=coloured)
    monkeypatch.setattr(console, "out", terminal)

    _dry_run(bakebook, "set", TYPED)
    _dry_run(bakebook, "del", "--all")

    def sgr(code: int, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if coloured else text

    bold, dim, blue = 1, 2, 34
    start, typed = sgr(blue, MARKS.start), sgr(bold, TYPED)
    assert shown.getvalue().splitlines() == [
        f"{start} {typed}{sgr(dim, f'  would save in {STORE}')}",
        f"{sgr(dim, MARKS.skip)} {sgr(bold, FETCHED)}  "
        f"{sgr(dim, 'not stored in the system keyring')}",
        f"{start} {typed}  {sgr(dim, f'  would delete from {STORE}')}",
        "",
        f"{start} {sgr(bold, 'del')}  would delete 1, 1 not stored (namespace: bakebook)",
    ]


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
    assert "would" not in result.output.lower()


class _SeedAndAsked(_Book):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            *super().get_secret_fetch_fns(),
            SeedSecretFetchFn(SEED),
            UserInputFetchFn(ASKED),
        )


def _run(bakebook: SecretUtils, *args: str, dry_run: bool) -> tuple[int, str]:
    obj = context(dry_run=dry_run).obj
    result = invoke_in_bake(bakebook, ["secret", *args], obj=obj)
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
    assert strip_ansi(result.stdout) == f"{MARKS.start} {ASKED}  would refresh in {STORE}\n"
    assert bakebook.vault().get(ASKED) == "fake-old"


def test_dry_run_bare_refresh_warns_of_each_key_with_nothing_to_fetch() -> None:
    result = _dry_run(_SeedAndAsked(), "refresh")

    assert result.exit_code == 0, result.output
    assert strip_ansi(result.stdout).splitlines() == [
        f"{MARKS.start} {FETCHED}  would refresh in {STORE}",
        "",
        f"{MARKS.start} refresh  would refresh 1, 3 not refreshed",
    ]
    warnings = " ".join(strip_ansi(result.stderr).split())
    for key in (TYPED, SEED, ASKED):
        assert f"{MARKS.skip} {key} not refreshed, nothing stored" in warnings
