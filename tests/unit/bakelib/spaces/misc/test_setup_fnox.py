import io
import json
import re
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import ClassVar

import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.steps.machine_lock import machine_locks_dir
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.utils.settings import bake_settings
from bakelib import FnoxSpace
from bakelib.refreshable_cache import MemoryCache, SecretError
from bakelib.refreshable_cache.fnox import FnoxCache, _age_pubkey, check_fnox_runs
from bakelib.spaces.misc.fnox import SEED_SECRETS_STEP
from tests.utils.bake_group import invoke_in_bake
from tests.utils.cli import flat
from tests.utils.fake_fnox import INVALID_CLIENT, LOST_KEY, UNREACHABLE, FakeFnox
from tests.utils.setup_fnox import run_setup_fnox

SEED = "FNOX_BWS_ACCESS_TOKEN"
FALLBACK = "BWS_ACCESS_TOKEN"
OTHER = "FNOX_OTHER_TOKEN"
GOOD = "fake-good"
OLD = "fake-old"


class Book(FnoxSpace):
    fnox_secrets = ("API_KEY", "DB_KEY")
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Bitwarden token"}


class TwoSeeds(Book):
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {SEED: "Bitwarden token", OTHER: "Other token"}


class NothingToFetch(Book):
    fnox_secrets = ()


@pytest.fixture(autouse=True)
def fnox(monkeypatch: pytest.MonkeyPatch, scratch_machine: None, tmp_path: Path) -> FakeFnox:
    _ = scratch_machine
    for name in (SEED, FALLBACK, OTHER, "FNOX_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "age.txt").touch()
    fake = FakeFnox(remote={"API_KEY": "fake-api"}, credentials={SEED: GOOD})
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: False)
    return fake


class Terminal:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[str] = []
        self.answers: Iterator[str] = iter(())
        monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
        monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", self._prompt)

    def types(self, *answers: str) -> None:
        self.answers = iter(answers)

    def _prompt(self, _key: str, text: str) -> str:
        self.asked.append(text)
        return next(self.answers)


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> Terminal:
    return Terminal(monkeypatch)


def _store(tmp_path: Path, **values: str) -> None:
    vault = TwoSeeds(fnox_age_key_file=tmp_path / "age.txt").vault()
    for name, value in values.items():
        vault.set(name, value)


def _setup_fnox(tmp_path: Path, book: type[FnoxSpace] = Book, *, dry_run: bool = False) -> Result:
    MemoryCache._storage.clear()
    space = book(fnox_age_key_file=tmp_path / "age.txt")
    with context(chdir=tmp_path, dry_run=dry_run) as ctx:
        result = run_setup_fnox(space, ctx)
    assert "fake-" not in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit), result.exception
    return result


def _text(result: Result) -> str:
    shown = re.sub(r"  \d+\.\ds$", "", strip_ansi(result.output), flags=re.MULTILINE)
    return flat(shown)


def _in_file(fnox: FakeFnox, tmp_path: Path, name: str = SEED) -> str | None:
    entry = fnox.saved(tmp_path / "fnox.local.toml").get(f"bakebook__{name}")
    return None if entry is None else json.loads(entry)["value"]


def _tested(fnox: FakeFnox) -> list[dict[str, str]]:
    calls = zip(fnox.calls, fnox.envs, strict=True)
    return [env for argv, env in calls if argv[2:4] == ["get", "API_KEY"]]


def test_a_stored_seed_that_works_is_kept_with_one_fetch_and_no_question(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(tmp_path, **{SEED: GOOD})
    monkeypatch.setenv(FALLBACK, "fake-other-account")

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert f"{MARKS.ok} {SEED} tested, kept" in _text(result)
    assert [env[SEED] for env in _tested(fnox)] == [GOOD]
    assert terminal.asked == []
    assert _in_file(fnox, tmp_path) == GOOD


@pytest.mark.parametrize("stored", [None, OLD])
def test_an_exported_seed_is_tested_then_stored_without_a_question(
    stored: str | None, fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if stored:
        _store(tmp_path, **{SEED: stored})
    monkeypatch.setenv(SEED, GOOD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert f"{MARKS.ok} {SEED} tested, saved" in _text(result)
    assert len(_tested(fnox)) == 1
    assert _in_file(fnox, tmp_path) == GOOD


BLANK = " \t\n"


@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
@pytest.mark.parametrize("book", [Book, NothingToFetch], ids=["tested", "untested"])
@pytest.mark.parametrize("stored", [None, GOOD], ids=["missing", "stored"])
def test_a_blank_exported_seed_counts_as_not_set(
    stored: str | None,
    book: type[FnoxSpace],
    dry_run: bool,
    fnox: FakeFnox,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if stored:
        _store(tmp_path, **{SEED: stored})
    monkeypatch.setenv(SEED, BLANK)

    result = _setup_fnox(tmp_path, book, dry_run=dry_run)

    if dry_run:
        action = "test it from the store" if stored else "ask for it"
        assert f"{MARKS.start} {SEED} would {action} (dry run)" in _text(result)
    else:
        assert result.exit_code == (0 if stored else 1), result.output
        assert (f"{MARKS.fail} {SEED} not set" in _text(result)) == (stored is None)
    assert _in_file(fnox, tmp_path) == stored


@pytest.mark.parametrize("stored", [None, OLD])
def test_a_rejected_exported_seed_is_not_stored(
    stored: str | None,
    fnox: FakeFnox,
    terminal: Terminal,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if stored:
        _store(tmp_path, **{SEED: stored})
    monkeypatch.setenv(SEED, "fake-expired")

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 1
    assert f"{SEED} was passed from the environment" in _text(result)
    assert terminal.asked == []
    assert _in_file(fnox, tmp_path) == stored


@pytest.mark.parametrize("rejection", [None, INVALID_CLIENT], ids=["auth_failed", "invalid_client"])
def test_a_rejected_stored_seed_is_replaced_and_the_failed_read_works_again(
    rejection: str | None, fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    fnox.rejection = rejection
    _store(tmp_path, **{SEED: OLD})
    runner, book = CliRunner(), Book(fnox_age_key_file=tmp_path / "age.txt")
    before = runner.invoke(book._app, ["secret", "get", "API_KEY"], obj=context().obj)
    assert before.exit_code == 1
    assert f"run `bake secret set {SEED}`" in _text(before)
    assert "Bad Request" not in _text(before)
    fnox.envs.clear()
    fnox.calls.clear()
    terminal.types(GOOD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert f"{MARKS.ok} {SEED} tested, saved" in _text(result)
    assert len(terminal.asked) == 1
    assert [env[SEED] for env in _tested(fnox)] == [OLD, GOOD]
    assert _in_file(fnox, tmp_path) == GOOD
    MemoryCache._storage.clear()
    assert (
        runner.invoke(book._app, ["secret", "get", "API_KEY"], obj=context().obj).stdout.strip()
        == "fake-api"
    )


@pytest.mark.parametrize(
    ("answer", "fetches"),
    [("", 1), (" \t ", 1), ("fake-mistyped", 2)],
    ids=["empty", "blank", "rejected"],
)
def test_a_rejected_stored_seed_stays_without_a_working_new_one(
    answer: str, fetches: int, fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    _store(tmp_path, **{SEED: OLD})
    terminal.types(answer)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 1
    assert SEED in _text(result)
    assert "tested, saved" not in _text(result)
    assert len(_tested(fnox)) == fetches
    assert _in_file(fnox, tmp_path) == OLD


def test_a_refused_stored_seed_equal_to_an_exported_one_is_told_as_stored(
    fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(tmp_path, **{SEED: OLD})
    monkeypatch.setenv(FALLBACK, OLD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 1
    assert f"{SEED} was passed from the store" in _text(result)
    assert "from the environment" not in _text(result)
    assert "No new seed secret was saved." in _text(result)
    assert _in_file(fnox, tmp_path) == OLD


def test_a_refused_pasted_seed_gets_no_debug_command_that_reads_the_store(
    terminal: Terminal, tmp_path: Path
) -> None:
    terminal.types("fake-mistyped")

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 1
    assert f"{SEED} is the value you pasted." in _text(result)
    assert "this machine is online" in _text(result)
    assert "bake secret get" not in _text(result)


def test_a_missing_seed_is_asked_for_tested_and_stored(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(FALLBACK, "fake-other-account")
    terminal.types(GOOD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert terminal.asked == ["Paste your Bitwarden token (empty to stop, nothing is saved)"]
    assert f"{MARKS.ok} {SEED} tested, saved" in _text(result)
    assert [env[SEED] for env in _tested(fnox)] == [GOOD]
    assert _in_file(fnox, tmp_path) == GOOD


@pytest.mark.parametrize(
    "answer", ["", " \t ", "fake-mistyped"], ids=["empty", "blank", "rejected"]
)
def test_a_missing_seed_stays_missing_without_a_working_new_one(
    answer: str, fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    terminal.types(answer)
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert SEED in _text(result)
    assert len(terminal.asked) == 1
    assert _in_file(fnox, tmp_path) is None
    again = "Run `bake setup-fnox` again to paste another one."
    assert (again in _text(result)) == bool(answer.strip())


@pytest.mark.parametrize("stored", [None, OLD], ids=["missing", "rejected"])
def test_a_seed_that_must_be_asked_for_with_no_terminal_exits_1(
    stored: str | None, fnox: FakeFnox, tmp_path: Path
) -> None:
    if stored:
        _store(tmp_path, **{SEED: stored})
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert SEED in _text(result)
    assert "terminal" in _text(result)
    assert _in_file(fnox, tmp_path) == stored


@pytest.mark.parametrize("code", [UNREACHABLE, "fnox::secret::not_found"])
@pytest.mark.parametrize("source", ["stored", "exported", "pasted"])
def test_a_test_that_could_not_be_made_is_not_a_rejection(
    source: str,
    code: str,
    fnox: FakeFnox,
    terminal: Terminal,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fnox.fails["fetch"] = code
    if source == "stored":
        _store(tmp_path, **{SEED: OLD})
    elif source == "exported":
        monkeypatch.setenv(SEED, OLD)
    else:
        terminal.types(OLD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    verb = "kept" if source == "stored" else "saved"
    assert f"{MARKS.warn} {SEED} {verb}, not tested fnox get API_KEY failed: " in _text(result)
    assert code in _text(result)
    assert len(terminal.asked) == (source == "pasted")
    assert len(_tested(fnox)) == 1
    assert _in_file(fnox, tmp_path) == OLD


@pytest.mark.parametrize("book", [Book, NothingToFetch], ids=["tested", "not-tested"])
@pytest.mark.parametrize("source", ["stored", "exported", "pasted"])
def test_github_actions_masks_a_seed_before_any_line_about_it(
    source: str,
    book: type[FnoxSpace],
    terminal: Terminal,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if source == "stored":
        _store(tmp_path, **{SEED: GOOD})
    elif source == "exported":
        monkeypatch.setenv(SEED, GOOD)
    else:
        terminal.types(GOOD)
    MemoryCache._storage.clear()
    monkeypatch.setattr(bake_settings, "github_actions", True)
    space = book(fnox_age_key_file=tmp_path / "age.txt")

    with context(chdir=tmp_path) as ctx:
        result = run_setup_fnox(space, ctx)

    assert result.exit_code == 0, result.output
    before, mask, after = strip_ansi(result.output).partition(f"::add-mask::{GOOD}\n")
    assert mask
    assert "tested" not in before
    assert SEED in after
    assert "tested" in after
    assert ("::add-mask::fake-api\n" in after) == (book is Book)


@pytest.mark.parametrize("source", ["stored", "exported", "missing"])
def test_setup_dev_never_tests_a_seed(
    source: str,
    fnox: FakeFnox,
    terminal: Terminal,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if source == "stored":
        _store(tmp_path, **{SEED: OLD})
    elif source == "exported":
        monkeypatch.setenv(SEED, OLD)
    MemoryCache._storage.clear()

    with context(chdir=tmp_path):
        Book(fnox_age_key_file=tmp_path / "age.txt").setup_dev(
            no_tiers=True, include=["fnox-seed-secrets"]
        )

    expected = "not set up, run `bake setup-fnox`" if source == "missing" else "ready"
    assert expected in strip_ansi(capsys.readouterr().err)
    assert _tested(fnox) == []
    assert terminal.asked == []


def test_with_no_fnox_secrets_a_seed_is_not_tested(fnox: FakeFnox, tmp_path: Path) -> None:
    _store(tmp_path, **{SEED: OLD})
    result = _setup_fnox(tmp_path, NothingToFetch)
    assert result.exit_code == 0, result.output
    assert f"{MARKS.warn} {SEED} kept, not tested `fnox_secrets` is empty" in _text(result)
    assert _tested(fnox) == []


def test_a_rejection_names_and_asks_for_each_stored_seed(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    _store(tmp_path, **{SEED: OLD, OTHER: "fake-other"})
    terminal.types(GOOD, "")

    result = _setup_fnox(tmp_path, TwoSeeds)

    assert result.exit_code == 0, result.output
    told = "fnox get API_KEY failed: fnox reported an authentication failure"
    assert f"{MARKS.fail} {SEED} or {OTHER} rejected {told}" in _text(result)
    assert len(terminal.asked) == 2
    assert f"{MARKS.ok} {SEED} tested, saved" in _text(result)
    assert f"{MARKS.ok} {OTHER} tested, kept" in _text(result)
    assert _in_file(fnox, tmp_path) == GOOD
    assert _in_file(fnox, tmp_path, OTHER) == "fake-other"


def test_a_rejection_does_not_ask_for_an_exported_seed(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(tmp_path, **{OTHER: "fake-other"})
    monkeypatch.setenv(SEED, "fake-expired")
    terminal.types("fake-new-other")

    result = _setup_fnox(tmp_path, TwoSeeds)

    assert result.exit_code == 1
    assert [text for text in terminal.asked if "Bitwarden" in text] == []
    assert len(terminal.asked) == 1
    assert f"{SEED} was passed from the environment" in _text(result)
    assert OTHER in _text(result)
    assert _in_file(fnox, tmp_path) is None
    assert _in_file(fnox, tmp_path, OTHER) == "fake-other"


def _kept(reason: str) -> str:
    return (
        f"{MARKS.warn} {SEED} kept the saved one The exported one differs, and was not tested and "
        f"not saved. To replace the saved one, run `bake secret set {SEED}`. {reason}"
    )


@pytest.mark.parametrize("stored", [None, OLD])
def test_with_one_seed_missing_an_exported_one_never_replaces_a_stored_one(
    stored: str | None, fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if stored:
        _store(tmp_path, **{SEED: stored})
    monkeypatch.setenv(SEED, GOOD)

    result = _setup_fnox(tmp_path, TwoSeeds)

    assert result.exit_code == 1
    reason = f"{OTHER} is not set"
    assert (
        _kept(reason) if stored else f"{MARKS.warn} {SEED} saved, not tested {reason}"
    ) in _text(result)
    assert _tested(fnox) == []
    assert _in_file(fnox, tmp_path) == (stored or GOOD)


@pytest.mark.parametrize(
    ("book", "reason"),
    [
        (
            Book,
            f"fnox get API_KEY failed: fnox reported that the provider's command failed "
            f"({UNREACHABLE})",
        ),
        (NothingToFetch, "`fnox_secrets` is empty"),
    ],
    ids=["provider-down", "nothing-to-fetch"],
)
def test_an_exported_seed_that_cannot_be_tested_never_replaces_a_stored_one(
    book: type[FnoxSpace],
    reason: str,
    fnox: FakeFnox,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _store(tmp_path, **{SEED: GOOD})
    fnox.fails["fetch"] = UNREACHABLE
    monkeypatch.setenv(SEED, OLD)

    result = _setup_fnox(tmp_path, book)

    assert result.exit_code == 0, result.output
    assert _kept(reason) in _text(result)
    assert _in_file(fnox, tmp_path) == GOOD


@pytest.mark.parametrize("exported", [None, OLD], ids=["kept", "exported-differs"])
def test_a_not_tested_warning_keeps_its_debug_command_on_one_line(
    exported: str | None, fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("bake.ui.console.err._width", 80)
    _store(tmp_path, **{SEED: GOOD, OTHER: "fake-other"})
    fnox.fails["fetch"] = UNREACHABLE
    if exported:
        monkeypatch.setenv(SEED, exported)

    result = _setup_fnox(tmp_path, TwoSeeds)

    stored = [OTHER] if exported else [SEED, OTHER]
    seeds = "".join(f'{name}="$(bake secret get {name})" ' for name in stored)
    command = f"{seeds}fnox --if-missing error get API_KEY >/dev/null"
    assert len(command) > 80
    assert command in strip_ansi(result.stderr).splitlines()


def test_a_pasted_seed_replaces_a_rejected_one_when_it_cannot_be_tested(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(tmp_path, **{SEED: OLD, OTHER: "fake-other"})
    monkeypatch.setenv(OTHER, "fake-new-other")

    def paste_as_the_provider_goes_down() -> Iterator[str]:
        fnox.fails["fetch"] = UNREACHABLE
        yield GOOD

    terminal.answers = paste_as_the_provider_goes_down()

    result = _setup_fnox(tmp_path, TwoSeeds)

    assert result.exit_code == 0, result.output
    assert f"{MARKS.warn} {SEED} saved, not tested" in _text(result)
    assert _in_file(fnox, tmp_path) == GOOD
    assert _in_file(fnox, tmp_path, OTHER) == "fake-other"


def test_a_dry_run_tests_and_stores_nothing(fnox: FakeFnox, tmp_path: Path) -> None:
    _store(tmp_path, **{SEED: OLD})
    fnox.calls.clear()
    fnox.envs.clear()
    result = _setup_fnox(tmp_path, dry_run=True)
    assert result.exit_code == 0, result.output
    assert f"{MARKS.start} {SEED} would test it from the store (dry run)" in _text(result)
    assert _tested(fnox) == []
    assert not [argv for argv in fnox.calls if "set" in argv]


@pytest.mark.parametrize("dry_run", [True, False], ids=["dry", "real"])
def test_a_fnox_that_does_not_run_exits_1_before_a_question(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path, dry_run: bool
) -> None:
    fnox.fails["--version"] = "fake-code"
    result = _setup_fnox(tmp_path, dry_run=dry_run)
    assert result.exit_code == 1
    assert "bake cannot use fnox here" in _text(result)
    assert terminal.asked == []


@pytest.mark.parametrize("dry_run", [True, False], ids=["dry", "real"])
def test_setup_fnox_without_seeds_still_exits_1_when_fnox_does_not_run(
    fnox: FakeFnox, tmp_path: Path, dry_run: bool
) -> None:
    class NoSeeds(Book):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {}

    assert _setup_fnox(tmp_path, NoSeeds, dry_run=dry_run).exit_code == 0
    check_fnox_runs.cache_clear()
    fnox.fails["--version"] = "fake-code"
    result = _setup_fnox(tmp_path, NoSeeds, dry_run=dry_run)
    assert result.exit_code == 1
    assert "bake cannot use fnox here" in _text(result)


def test_the_setup_dev_step_passes_before_fnox_is_installed(
    fnox: FakeFnox, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fnox.fails["--version"] = "fake-code"
    space = Book(fnox_age_key_file=tmp_path / "age.txt")
    with context(chdir=tmp_path, dry_run=True):
        space._get_setup_dev_steps()[SEED_SECRETS_STEP].run()
    assert "not set up, run `bake setup-fnox`" in capsys.readouterr().err


@pytest.mark.parametrize("stored", [None, OLD], ids=["missing", "rejected"])
def test_a_new_seed_whose_write_was_dropped_exits_1(
    stored: str | None, fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    if stored:
        _store(tmp_path, **{SEED: stored})
    fnox.drops_writes = True
    terminal.types(GOOD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 1
    assert len(terminal.asked) == 1
    assert "tested, saved" not in _text(result)
    assert _in_file(fnox, tmp_path) == stored


def test_an_unreadable_stored_seed_is_not_called_missing(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    fnox.fails["get"] = LOST_KEY[0]
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert LOST_KEY[0] in _text(result)
    assert terminal.asked == []


def _written(fnox: FakeFnox) -> list[str]:
    return [argv[5].removeprefix("bakebook__") for argv in fnox.calls if argv[4:5] == ["set"]]


def _entry(value: str) -> str:
    return json.dumps({"value": value, "timestamp": 1.0})


def test_each_readable_entry_is_stored_again_unchanged(fnox: FakeFnox, tmp_path: Path) -> None:
    older = {
        f"bakebook__{SEED}": _entry(GOOD),
        "bakebook__API_KEY": _entry("fake-kept \n"),
        "bakebook__DB_KEY": "fake-not-in-bakes-format",
    }
    fnox.entries.update(older)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert sorted(_written(fnox)) == ["API_KEY", SEED]
    assert all(argv[-2:] == ["--env", "false"] for argv in fnox.calls if "set" in argv)
    assert fnox.saved(tmp_path / "fnox.local.toml") == older
    assert f"{MARKS.warn} DB_KEY not saved again" in _text(result)


def test_every_stored_key_is_read_before_the_first_write(fnox: FakeFnox, tmp_path: Path) -> None:
    keys = (SEED, "API_KEY", "DB_KEY")
    fnox.entries.update({f"bakebook__{key}": _entry(GOOD) for key in keys})

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    first_write = next(at for at, argv in enumerate(fnox.calls) if "set" in argv)
    read = {word for argv in fnox.calls[:first_write] if "get" in argv for word in argv}
    assert {f"bakebook__{key}" for key in keys} <= read


def test_a_cause_that_several_entries_share_is_told_once(fnox: FakeFnox, tmp_path: Path) -> None:
    class NoSeeds(Book):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {}

    fnox.entries |= {f"bakebook__{key}": _entry("fake-kept") for key in ("API_KEY", "DB_KEY")}
    fnox.fails["get"] = LOST_KEY[0]
    result = _setup_fnox(tmp_path, NoSeeds)
    assert result.exit_code == 0, result.output
    assert f"{MARKS.warn} API_KEY, DB_KEY not saved again " in _text(result)
    assert _text(result).count(LOST_KEY[0]) == 1
    assert _written(fnox) == []


def test_entries_are_stored_again_in_a_space_with_no_seeds(fnox: FakeFnox, tmp_path: Path) -> None:
    class NoSeeds(Book):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {}

    fnox.entries["bakebook__API_KEY"] = _entry("fake-kept")
    assert _setup_fnox(tmp_path, NoSeeds).exit_code == 0
    assert _written(fnox) == ["API_KEY"]
    assert _tested(fnox) == []


def test_a_failed_save_of_an_older_entry_exits_1(fnox: FakeFnox, tmp_path: Path) -> None:
    fnox.entries[f"bakebook__{SEED}"] = _entry(GOOD)
    fnox.fails["set"] = "fnox::config::write_failed"
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert f"{MARKS.fail} {SEED} not saved again" in _text(result)
    assert _text(result).count("fnox::config::write_failed") == 1
    assert "Error" not in _text(result)
    assert _in_file(fnox, tmp_path) == GOOD


@pytest.mark.skipif(sys.platform == "win32", reason="chmod does not lock a folder there")
def test_a_folder_that_cannot_be_entered_is_not_a_missing_age_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("bakelib.spaces.base.BaseSpace.check_setup_dev", lambda *_a: None)
    folder = tmp_path / "locked"
    folder.mkdir()
    (folder / "age.txt").touch()
    book = Book(fnox_age_key_file=folder / "age.txt")
    folder.chmod(0o000)
    try:
        with context(chdir=tmp_path, dry_run=False) as ctx:
            results = [
                CliRunner().invoke(book._app, [command], obj=ctx.obj)
                for command in ("setup-fnox", "check-setup-dev")
            ]
    finally:
        folder.chmod(0o700)
    for result in results:
        assert result.exit_code == 1
        assert "cannot read the age key" in _text(result)
        assert "Permission denied" in _text(result)
        assert "not found" not in _text(result)
        assert "Generating" not in _text(result)


def test_an_age_key_in_a_folder_that_cannot_be_made_is_a_plain_error(tmp_path: Path) -> None:
    (tmp_path / "a-file").touch()
    space = Book(fnox_age_key_file=tmp_path / "a-file" / "sub" / "age.txt")
    with context(chdir=tmp_path) as ctx:
        result = run_setup_fnox(space, ctx)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "cannot create the folder of the age key" in _text(result)


def _seed_row(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    MemoryCache._storage.clear()
    with context(chdir=tmp_path):
        Book(fnox_age_key_file=tmp_path / "age.txt").setup_dev(
            no_tiers=True, include=[SEED_SECRETS_STEP]
        )
    return " ".join(strip_ansi(capsys.readouterr().err).split())


@pytest.mark.parametrize("missing", ["fnox", "fnox-behind-a-shim", "age"])
def test_the_setup_dev_row_of_a_stored_seed_names_the_missing_tool(
    missing: str,
    fnox: FakeFnox,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def not_installed(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError

    _store(tmp_path, **{SEED: OLD})
    check_fnox_runs.cache_clear()
    monkeypatch.setattr("shutil.which", lambda _: None)
    if missing == "fnox":
        monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", not_installed)
        reason = "fnox not found. Install it (`mise install fnox`) or run `bake setup-dev`"
    elif missing == "fnox-behind-a-shim":
        fnox.fails.update({"--version": "fake-code", "get": "fake-code"})
        reason = "`fnox --version` failed, so bake cannot use fnox here. Run `fnox --version`"
    else:
        monkeypatch.setattr("bakelib.refreshable_cache.fnox._age_pubkey", _age_pubkey)
        reason = (
            f"FnoxCache: cannot read {tmp_path / 'fnox.local.toml'}: age-keygen not found. "
            "Install it (`mise install age`) or run `bake setup-dev`."
        )

    row = _seed_row(tmp_path, capsys)

    assert f"✓ {SEED_SECRETS_STEP} not ready: {reason}" in row
    assert "not set up" not in row


def test_the_setup_dev_row_without_a_store_or_fnox_names_setup_fnox(
    fnox: FakeFnox, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "fnox.local.toml").unlink()
    fnox.fails["--version"] = "fake-code"
    check_fnox_runs.cache_clear()
    row = _seed_row(tmp_path, capsys)
    assert f"✓ {SEED_SECRETS_STEP} not set up, run `bake setup-fnox`" in row


def _rows(result: Result) -> list[str]:
    return re.sub(r"\d+\.\ds", "TIME", strip_ansi(result.output)).splitlines()


def _box_free(result: Result) -> bool:
    return not {"╭", "┌", "Error"} & set(re.findall(r"[╭┌]|Error", result.output))


START = f"{MARKS.start} {SEED}  $ fnox get API_KEY"
CAUSE = "fnox get API_KEY failed: fnox reported an authentication failure"


def test_a_log_shows_the_start_of_the_test_then_one_row(tmp_path: Path) -> None:
    _store(tmp_path, **{SEED: GOOD})
    assert _rows(_setup_fnox(tmp_path)) == [
        f"{MARKS.ok} age key  {tmp_path / 'age.txt'}",
        START,
        f"{MARKS.ok} {SEED}  tested, kept  TIME",
    ]


def test_a_rejected_exported_seed_is_one_red_row_with_its_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SEED, "fake-expired")
    result = _setup_fnox(tmp_path)
    _age_key, start, row, *details, blank, intro, command = _rows(result)
    assert (start, row) == (START, f"{MARKS.fail} {SEED}  rejected  TIME")
    assert all(line.startswith(f"  {MARKS.gutter} ") for line in details)
    assert details[0].startswith(f"  {MARKS.gutter} {CAUSE}")
    assert (blank, intro) == ("", "To see why, run:")
    assert "bake leaves out" not in _text(result)
    assert command == "fnox --if-missing error get API_KEY >/dev/null"
    assert _text(result).count(CAUSE) == 1
    assert _box_free(result)


@pytest.mark.parametrize("answer", ["", "fake-mistyped"], ids=["empty", "rejected-again"])
def test_the_cause_of_a_rejection_is_told_once_across_the_prompt(
    answer: str, terminal: Terminal, tmp_path: Path
) -> None:
    _store(tmp_path, **{SEED: OLD})
    terminal.types(answer)
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert _text(result).count(CAUSE) == 1
    assert _text(result).count("No new seed secret was saved.") == 1
    still_stored = f"{MARKS.fail} {SEED}  not replaced, rejected value still saved"
    assert (still_stored in _rows(result)) == (not answer)
    assert _text(result).count(f"{MARKS.fail} {SEED} rejected") == (2 if answer else 1)
    assert _box_free(result)


def test_a_rejected_stored_seed_with_no_terminal_says_where_to_paste(tmp_path: Path) -> None:
    _store(tmp_path, **{SEED: OLD})
    result = _setup_fnox(tmp_path)
    assert "Run `bake setup-fnox` in a terminal to paste a new one." in _text(result)
    assert _text(result).count(CAUSE) == 1


@pytest.mark.parametrize("github_actions", [False, True], ids=["terminal", "github-actions"])
def test_a_missing_seed_with_no_terminal_is_a_failed_row(
    github_actions: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bake_settings, "github_actions", github_actions)
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert _rows(result)[1:] == [
        f"{MARKS.fail} {SEED}  not set",
        f"  {MARKS.gutter} Run `bake setup-fnox` in a terminal to paste it.",
    ]
    assert result.stdout == ""


def test_a_missing_seed_with_an_empty_answer_is_a_failed_row(
    terminal: Terminal, tmp_path: Path
) -> None:
    terminal.types("")
    result = _setup_fnox(tmp_path)
    assert result.exit_code == 1
    assert _rows(result)[-2:] == [
        f"{MARKS.fail} {SEED}  not set",
        f"  {MARKS.gutter} Run `bake setup-fnox` again to paste it.",
    ]


def test_two_refused_seeds_left_as_they_are_are_not_each_called_rejected(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    _store(tmp_path, **{SEED: OLD, OTHER: "fake-other"})
    terminal.types("", "")
    result = _setup_fnox(tmp_path, TwoSeeds)
    assert result.exit_code == 1
    for name in (SEED, OTHER):
        assert f"{MARKS.fail} {name} not replaced, old value still saved" in _text(result)
    assert _in_file(fnox, tmp_path) == OLD
    assert _in_file(fnox, tmp_path, OTHER) == "fake-other"


@pytest.mark.parametrize("github_actions", [False, True], ids=["terminal", "github-actions"])
@pytest.mark.parametrize("tested", [True, False], ids=["tested", "not-tested"])
def test_a_saved_seed_has_its_row_when_the_next_save_is_interrupted(
    tested: bool,
    github_actions: bool,
    fnox: FakeFnox,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(SEED, GOOD)
    monkeypatch.setenv(OTHER, "fake-new-other")
    monkeypatch.setattr(bake_settings, "github_actions", github_actions)
    if not tested:
        fnox.fails["fetch"] = UNREACHABLE
    save = FnoxCache._save_entry

    def interrupted(cache: FnoxCache[str], data: str) -> None:
        if "fake-new-other" in data:
            raise KeyboardInterrupt
        save(cache, data)

    monkeypatch.setattr(FnoxCache, "_save_entry", interrupted)
    space = TwoSeeds(fnox_age_key_file=tmp_path / "age.txt")
    with context(chdir=tmp_path), pytest.raises(KeyboardInterrupt):
        space.setup_fnox()

    shown = " ".join(strip_ansi(capsys.readouterr().err).split())
    if tested:
        assert f"{MARKS.ok} {SEED} tested, saved" in shown
    elif github_actions:
        assert f"::warning::{SEED}: saved, not tested: fnox get API_KEY failed: " in shown
    else:
        assert f"{MARKS.warn} {SEED} saved, not tested" in shown
    assert _in_file(fnox, tmp_path) == GOOD
    assert _in_file(fnox, tmp_path, OTHER) is None


def test_an_untested_seed_tells_why_before_the_row_of_a_failed_save(
    fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(tmp_path, **{SEED: GOOD})
    monkeypatch.setenv(OTHER, "fake-new-other")
    fnox.fails["fetch"] = UNREACHABLE
    fnox.drops_writes = True
    result = _setup_fnox(tmp_path, TwoSeeds)
    assert result.exit_code == 1
    kept, why, failed = (
        _text(result).index(told)
        for told in (f"{SEED} kept, not tested", UNREACHABLE, f"{OTHER} not saved")
    )
    assert kept < why < failed


def test_a_python_caller_gets_the_cause_of_an_entry_not_stored_again(
    fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def read_only(*_args: object) -> None:
        raise PermissionError(13, "Permission denied")

    fnox.entries[f"bakebook__{SEED}"] = _entry(GOOD)
    monkeypatch.setattr(FnoxCache, "_save_entry", read_only)
    space = Book(fnox_age_key_file=tmp_path / "age.txt")
    with context(chdir=tmp_path), pytest.raises(SecretError) as raised:
        space.setup_fnox()
    assert isinstance(raised.value.__cause__, PermissionError)


def test_a_python_caller_gets_the_cause_of_a_saved_seed_that_does_not_read_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def leaves_a_folder(cache: FnoxCache[str], _data: str) -> None:
        cache._cache_file().unlink()
        cache._cache_file().mkdir()

    monkeypatch.setenv(SEED, GOOD)
    monkeypatch.setattr(FnoxCache, "_save_entry", leaves_a_folder)
    space = Book(fnox_age_key_file=tmp_path / "age.txt")
    with context(chdir=tmp_path), pytest.raises(SecretError) as raised:
        space.setup_fnox()
    assert isinstance(raised.value.__cause__, OSError)


def test_the_text_under_a_seed_is_short(fnox: FakeFnox, tmp_path: Path) -> None:
    checks = [
        "Check that the credential is complete, this machine is online and the fnox config is "
        "correct.",
        "A login may be missing from `fnox_seed_secrets`, or an optional key may have no value.",
    ]
    _store(tmp_path, **{SEED: OLD})
    source = f"{SEED} was passed from the store. To replace it, run `bake secret set {SEED}`."

    def details() -> list[str]:
        gutter = f"  {MARKS.gutter} "
        rows = _rows(_setup_fnox(tmp_path))
        return [row.removeprefix(gutter) for row in rows if row.startswith(gutter)][1:]

    again = "No new seed secret was saved. Run `bake setup-fnox` in a terminal to paste a new one."
    assert details() == [source, again, *checks]
    fnox.fails["fetch"] = UNREACHABLE
    assert details() == [source, *checks]


def test_seeds_saved_before_a_failed_save_keep_their_rows(
    fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _store(tmp_path, **{SEED: GOOD})
    monkeypatch.setenv(OTHER, "fake-new-other")
    fnox.drops_writes = True
    result = _setup_fnox(tmp_path, TwoSeeds)
    assert result.exit_code == 1
    kept, failed, detail = _rows(result)[-3:]
    assert kept == f"{MARKS.ok} {SEED}  tested, kept  TIME"
    assert failed == f"{MARKS.fail} {OTHER}  not saved"
    assert detail.startswith(f"  {MARKS.gutter} ")
    assert _box_free(result)


def test_two_untested_seeds_tell_the_reason_once(fnox: FakeFnox, tmp_path: Path) -> None:
    _store(tmp_path, **{SEED: GOOD, OTHER: "fake-other"})
    fnox.fails["fetch"] = UNREACHABLE
    result = _setup_fnox(tmp_path, TwoSeeds)
    rows = _rows(result)
    width = max(len(SEED), len(OTHER))
    at = rows.index(f"{MARKS.warn} {SEED.ljust(width)}  kept, not tested  TIME")
    assert rows[at + 1] == f"{MARKS.warn} {OTHER.ljust(width)}  kept, not tested  TIME"
    assert _text(result).count(UNREACHABLE) == 1


@pytest.mark.parametrize("case", ["untested", "exported-differs", "unreadable"])
def test_in_github_actions_a_warning_is_one_annotation(
    case: str, fnox: FakeFnox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = {
        "untested": f"{SEED}: kept, not tested: fnox get API_KEY failed: ",
        "exported-differs": f"{SEED}: kept the saved one. The exported one differs, ",
        "unreadable": "DB_KEY: not saved again: ",
    }[case]
    _store(tmp_path, **{SEED: GOOD})
    if case == "unreadable":
        fnox.entries["bakebook__DB_KEY"] = "fake-not-in-bakes-format"
    else:
        fnox.fails["fetch"] = UNREACHABLE
    if case == "exported-differs":
        monkeypatch.setenv(SEED, OLD)
    monkeypatch.setattr(bake_settings, "github_actions", True)
    MemoryCache._storage.clear()

    with context(chdir=tmp_path) as ctx:
        result = run_setup_fnox(Book(fnox_age_key_file=tmp_path / "age.txt"), ctx)

    lines = strip_ansi(result.stderr).splitlines()
    (annotation,) = [line for line in lines if line.startswith("::warning::")]
    assert annotation.startswith(f"::warning::{expected}")
    assert result.exit_code == 0
    assert not [line for line in lines if line.startswith((f"{MARKS.warn} ", f"{MARKS.skip} "))]
    told = annotation.rpartition(": ")[2]
    assert sum(told in line for line in lines) == 1
    assert not [line for line in lines if "fake-" in line and "::add-mask::" not in line]


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    shown = io.StringIO()
    err = console.Console(
        file=shown,
        force_terminal=True,
        force_interactive=True,
        color_system="standard",
        no_color=False,
        width=100,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "err", err)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return shown


SHOW_CURSOR, HIDE_CURSOR = "\x1b[?25h", "\x1b[?25l"


def test_the_spinner_stops_before_a_prompt(
    screen: io.StringIO, terminal: Terminal, tmp_path: Path
) -> None:
    _store(tmp_path, **{SEED: OLD})
    at_prompt: list[str] = []

    def paste() -> Iterator[str]:
        at_prompt.append(screen.getvalue())
        yield GOOD

    terminal.answers = paste()

    assert _setup_fnox(tmp_path).exit_code == 0

    (before,) = at_prompt
    after = screen.getvalue().removeprefix(before)
    assert before.count(HIDE_CURSOR) == before.count(SHOW_CURSOR) == 1
    assert after.count(HIDE_CURSOR) == after.count(SHOW_CURSOR) == 1
    assert f"\x1b[31m{MARKS.fail}\x1b[0m \x1b[1m{SEED}\x1b[0m  \x1b[31mrejected\x1b[0m" in before
    assert f"\x1b[34m{MARKS.start}\x1b[0m \x1b[1m{SEED}\x1b[0m" in before
    assert f"\x1b[32m{MARKS.ok}\x1b[0m \x1b[1m{SEED}\x1b[0m  \x1b[2mtested, saved" in after
    assert "fake-" not in screen.getvalue()


def test_a_terminal_colours_only_the_mark_and_the_word_that_needs_you(
    screen: io.StringIO, fnox: FakeFnox, tmp_path: Path
) -> None:
    _store(tmp_path, **{SEED: OLD})
    fnox.fails["fetch"] = UNREACHABLE
    _setup_fnox(tmp_path)
    shown = screen.getvalue()
    warned = "\x1b[33mkept, not tested\x1b[0m"
    assert f"\x1b[33m{MARKS.warn}\x1b[0m \x1b[1m{SEED}\x1b[0m  {warned}" in shown
    assert f"{MARKS.gutter}\x1b[0m fnox get API_KEY failed: " in shown
    assert "fake-" not in shown


def test_a_python_caller_still_gets_the_whole_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SEED, "fake-expired")
    space = Book(fnox_age_key_file=tmp_path / "age.txt")
    with context(chdir=tmp_path), pytest.raises(SecretError, match=CAUSE) as raised:
        space.setup_fnox()
    assert "No new seed secret was saved." in raised.value.message


def test_a_seed_test_whose_error_has_no_text_shows_the_errors_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> str:
        raise SecretError("")

    _store(tmp_path, **{SEED: GOOD})
    monkeypatch.setattr("bakelib.spaces.misc.fnox.fetch_from_fnox", fail)

    assert _rows(_setup_fnox(tmp_path))[-2:] == [
        f"{MARKS.warn} {SEED}  kept, not tested  TIME",
        f"  {MARKS.gutter} SecretError",
    ]


@pytest.fixture
def memory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _store(tmp_path, **{SEED: OLD, "API_KEY": "fake-saved"})
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    monkeypatch.setattr("bake.steps.machine_lock.machine_locks_dir", machine_locks_dir)
    monkeypatch.setenv("BAKE_SECRET_CACHE_MODE", "memory")


def _files(folder: Path) -> dict[str, tuple[int, bytes] | None]:
    return {
        str(path.relative_to(folder)): (path.stat().st_mtime_ns, path.read_bytes())
        if path.is_file()
        else None
        for path in folder.rglob("*")
    }


@pytest.mark.usefixtures("memory")
@pytest.mark.parametrize(
    ("args", "variable", "dry_run"),
    [
        pytest.param(
            args,
            variable,
            dry_run,
            id=f"{' '.join(args)}-{variable}-{'dry-run' if dry_run else 'real'}",
            # the variable makes no difference after the first read of it
            marks=pytest.mark.slow if variable == FALLBACK and args[1:2] != ["get"] else (),
        )
        for dry_run in (False, True)
        for variable in (SEED, FALLBACK)
        for args in (["secret", "get", "API_KEY"], ["secret", "refresh", "API_KEY"], ["setup-fnox"])
    ],
)
def test_memory_mode_works_from_an_exported_seed_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    terminal: Terminal,
    tmp_path: Path,
    args: list[str],
    variable: str,
    dry_run: bool,
) -> None:
    monkeypatch.setenv(variable, GOOD)
    MemoryCache._storage.clear()
    fnox.calls.clear()
    fnox.envs.clear()
    before = _files(tmp_path)

    with context(chdir=tmp_path, dry_run=dry_run) as ctx:
        book = Book(fnox_age_key_file=tmp_path / "home" / "keys" / "age.txt")
        result = invoke_in_bake(book, args, obj=ctx.obj)

    assert result.exit_code == 0, _text(result)
    assert _files(tmp_path) == before
    assert terminal.asked == []
    assert all(argv[2:] == ["get", "API_KEY"] for argv in fnox.calls)
    assert [env[SEED] for env in _tested(fnox)] == ([] if dry_run else [GOOD])
    assert GOOD not in result.output
    assert OLD not in result.output
    if args == ["secret", "get", "API_KEY"] and not dry_run:
        assert result.stdout == "fake-api\n"


@pytest.mark.usefixtures("memory")
@pytest.mark.parametrize("seed", [GOOD, None], ids=["exported", "missing"])
def test_setup_dev_in_memory_mode_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    terminal: Terminal,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    seed: str | None,
) -> None:
    if seed:
        monkeypatch.setenv(FALLBACK, seed)
    MemoryCache._storage.clear()
    fnox.calls.clear()
    before = _files(tmp_path)

    with context(chdir=tmp_path):
        Book(fnox_age_key_file=tmp_path / "home" / "keys" / "age.txt").setup_dev(
            no_tiers=True, include=["fnox-age-key", SEED_SECRETS_STEP]
        )

    assert _files(tmp_path) == before
    assert fnox.calls == []
    assert terminal.asked == []
    expected = "ready" if seed else f"not ready: export {SEED}"
    assert expected in strip_ansi(capsys.readouterr().err)


@pytest.mark.usefixtures("memory")
@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
def test_setup_fnox_in_memory_mode_names_each_seed_to_export(
    monkeypatch: pytest.MonkeyPatch,
    fnox: FakeFnox,
    terminal: Terminal,
    tmp_path: Path,
    dry_run: bool,
) -> None:
    monkeypatch.setenv(SEED, GOOD)
    fnox.calls.clear()
    before = _files(tmp_path)

    result = _setup_fnox(tmp_path, TwoSeeds, dry_run=dry_run)

    assert result.exit_code == 1
    assert f"{MARKS.fail} {OTHER} not set" in _text(result)
    assert f"Export {OTHER}" in _text(result)
    assert f"{SEED} not set" not in _text(result)
    assert terminal.asked == []
    assert fnox.calls == []
    assert _files(tmp_path) == before


@pytest.mark.usefixtures("memory")
def test_a_python_caller_gets_the_seeds_to_export_in_memory_mode(tmp_path: Path) -> None:
    with context(chdir=tmp_path), pytest.raises(SecretError, match=f"Export {SEED}"):
        Book().setup_fnox()


@pytest.mark.usefixtures("memory")
def test_a_rejected_seed_in_memory_mode_exits_1_without_a_question(
    monkeypatch: pytest.MonkeyPatch, terminal: Terminal, tmp_path: Path
) -> None:
    monkeypatch.setenv(SEED, "fake-bad")
    before = _files(tmp_path)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 1
    assert f"{SEED} rejected" in _text(result)
    assert f"{SEED} was passed from the environment" in _text(result)
    assert "saved" not in _text(result)
    assert terminal.asked == []
    assert _files(tmp_path) == before


@pytest.mark.usefixtures("memory")
@pytest.mark.parametrize("args", [["get", "API_KEY"], ["refresh", "API_KEY"], ["get", SEED]])
def test_a_missing_seed_in_memory_mode_says_to_export_it(tmp_path: Path, args: list[str]) -> None:
    MemoryCache._storage.clear()

    with context(chdir=tmp_path) as ctx:
        result = invoke_in_bake(Book(), ["secret", *args], obj=ctx.obj)

    assert result.exit_code == 1
    assert f"Export {SEED}" in _text(result)
    assert "setup-fnox" not in _text(result)
    assert "To save it" not in _text(result)


@pytest.mark.usefixtures("memory")
def test_resolve_secret_in_memory_mode_says_to_export_a_missing_seed(tmp_path: Path) -> None:
    MemoryCache._storage.clear()

    with context(chdir=tmp_path), pytest.raises(SecretError) as raised:
        Book().resolve_secret("API_KEY")

    assert f"{SEED} is not set. Export {SEED}, and run the same command again." in (
        raised.value.message
    )
    assert "setup-fnox" not in raised.value.message


def test_the_help_of_setup_fnox_names_what_memory_mode_does() -> None:
    result = CliRunner().invoke(Book()._app, ["setup-fnox", "--help"])

    assert "BAKE_SECRET_CACHE_MODE=memory" in _text(result)
    assert "only tests the exported seed secrets" in _text(result)


@pytest.mark.usefixtures("memory")
def test_a_seed_that_cannot_be_tested_in_memory_mode_is_a_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(SEED, GOOD)
    before = _files(tmp_path)

    result = _setup_fnox(tmp_path, NothingToFetch)

    assert result.exit_code == 0
    assert f"{SEED} not tested" in _text(result)
    assert "`fnox_secrets` is empty" in _text(result)
    assert "saved" not in _text(result)
    assert _files(tmp_path) == before


@pytest.mark.usefixtures("memory")
@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
def test_setup_fnox_in_memory_mode_passes_without_seeds(tmp_path: Path, dry_run: bool) -> None:
    class NoSeeds(Book):
        fnox_seed_secrets: ClassVar[Mapping[str, str]] = {}

    before = _files(tmp_path)

    assert _setup_fnox(tmp_path, NoSeeds, dry_run=dry_run).exit_code == 0
    assert _files(tmp_path) == before


@pytest.mark.parametrize("mode", ["persistent", "memory"])
def test_check_setup_dev_needs_the_age_key_only_to_save(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str
) -> None:
    monkeypatch.setenv("BAKE_SECRET_CACHE_MODE", mode)
    monkeypatch.setattr("bakelib.spaces.base.BaseSpace.check_setup_dev", lambda *_a: None)
    book = Book(fnox_age_key_file=tmp_path / "missing.txt")

    result = CliRunner().invoke(book._app, ["check-setup-dev"])

    assert result.exit_code == (0 if mode == "memory" else 1)
    assert ("age key not found" in _text(result)) == (mode == "persistent")


@pytest.mark.parametrize("mode", ["persistent", "memory"])
def test_a_readable_saved_value_is_taken_only_in_persistent_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str
) -> None:
    _store(tmp_path, **{SEED: OLD, "API_KEY": "fake-saved"})
    MemoryCache._storage.clear()
    monkeypatch.setenv("BAKE_SECRET_CACHE_MODE", mode)
    monkeypatch.setenv(SEED, GOOD)

    with context(chdir=tmp_path):
        book = Book(fnox_age_key_file=tmp_path / "age.txt")
        value = book.get_secret("API_KEY")
        monkeypatch.delenv(SEED)
        seeds = book.get_seed_secrets()

    assert value == ("fake-saved" if mode == "persistent" else "fake-api")
    assert seeds == ({SEED: OLD} if mode == "persistent" else {})


EMPTY_TEST_SECRET = (
    "The test secret 'API_KEY' is empty in the remote or in its `default` in fnox.toml. "
    "Give it a value there."
)


@pytest.mark.parametrize(("source", "state"), [("stored", "kept"), ("pasted", "saved")])
def test_an_empty_test_secret_still_proves_the_seed_and_warns(
    source: str, state: str, fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    fnox.remote["API_KEY"] = "\n"
    if source == "stored":
        _store(tmp_path, **{SEED: GOOD})
    else:
        terminal.types(GOOD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert f"{MARKS.ok} {SEED} tested, {state}" in _text(result)
    assert EMPTY_TEST_SECRET in _text(result)
    assert _in_file(fnox, tmp_path) == GOOD


def test_a_test_secret_with_no_value_proves_nothing(
    fnox: FakeFnox, terminal: Terminal, tmp_path: Path
) -> None:
    fnox.remote["API_KEY"] = ""
    terminal.types(GOOD)

    result = _setup_fnox(tmp_path)

    assert result.exit_code == 0, result.output
    assert "saved, not tested" in _text(result)
    assert "fnox has no value for 'API_KEY'. Check its entry in fnox.toml." in _text(result)
    assert "empty in the remote" not in _text(result)


def test_the_prompt_for_one_of_several_seeds_says_empty_skips(
    terminal: Terminal, tmp_path: Path
) -> None:
    terminal.types("", "")

    result = _setup_fnox(tmp_path, TwoSeeds)

    assert result.exit_code == 1
    assert terminal.asked == [
        "Paste your Bitwarden token (empty to skip)",
        "Paste your Other token (empty to skip)",
    ]
