import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui import console
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import CallableFetchFn, FetchFn, NullFetchFn, UserInputFetchFn
from tests.utils.cli import record_terminal

KEY = "DEMO_TOKEN"


class _Typed(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (NullFetchFn[str | None](KEY),)


def _set(bakebook: SecretUtils, *args: str, stdin: str | bytes = "") -> Result:
    return CliRunner().invoke(
        bakebook._app, ["secret", "set", *args], input=stdin, obj=context().obj
    )


def _text(output: str) -> str:
    return " ".join(strip_ansi(output).replace("│", " ").split())


@pytest.mark.parametrize(
    ("stdin", "stored"),
    [
        (b"fake-one", "fake-one"),
        (b"fake-one\n", "fake-one"),
        (b"fake-one\r\n", "fake-one"),
        (b"fake-one\n\n", "fake-one\n"),
        (b" fake\r\ntwo\t\n", " fake\r\ntwo\t"),
        ("fäke✓\n".encode(), "fäke✓"),
    ],
)
def test_set_stores_stdin_without_its_final_newline(stdin: bytes, stored: str) -> None:
    bakebook = _Typed()

    result = _set(bakebook, KEY, stdin=stdin)

    assert result.exit_code == 0, result.output
    assert bakebook.get_secret(KEY) == stored
    assert "fake" not in result.output


def test_set_asks_with_a_hidden_prompt_on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    bakebook = _Typed()
    asked: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        asked.append(args)
        return " fake-typed "

    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: True)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", ask)

    result = _set(bakebook, KEY)

    assert result.exit_code == 0, result.output
    assert asked == [(KEY, f"Value of {KEY}")]
    assert bakebook.get_secret(KEY) == " fake-typed "


@pytest.mark.parametrize("value", ["", "  ", " \t\r\n "], ids=["empty", "spaces", "lines"])
@pytest.mark.parametrize("terminal", [True, False], ids=["prompt", "stdin"])
def test_set_refuses_a_blank_value_and_keeps_the_old_one(
    monkeypatch: pytest.MonkeyPatch, terminal: bool, value: str
) -> None:
    bakebook = _Typed()
    bakebook.vault().set(KEY, "fake-old")
    monkeypatch.setattr("bakelib.refreshable_cache.utils.can_prompt", lambda: terminal)
    monkeypatch.setattr("bakelib.refreshable_cache.utils.ask_hidden", lambda *_: value)

    result = _set(bakebook, KEY, stdin=f"{value}\n")

    assert result.exit_code == 1
    assert "the value is empty" in _text(result.stderr)
    advice = f"Pipe the value in, as in `some-command | bake secret set {KEY}`, or run this command"
    assert (advice in _text(result.stderr)) == (not terminal)
    assert "saved" not in result.output
    assert bakebook.get_secret(KEY) == "fake-old"


def test_set_refuses_a_closed_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bakebook = _Typed()
    bakebook.vault().set(KEY, "fake-old")
    monkeypatch.setattr("sys.stdin", None)

    with pytest.raises(SystemExit) as stopped:
        bakebook._app(["secret", "set", KEY], obj=context().obj)

    assert stopped.value.code == 1
    assert "the value is empty" in _text(capsys.readouterr().err)
    assert bakebook.get_secret(KEY) == "fake-old"


@pytest.mark.parametrize("complete", ["", "fake"], ids=["nothing-typed", "a-word-typed"])
def test_completion_after_a_value_shows_no_error(complete: str) -> None:
    result = CliRunner().invoke(
        _Typed()._app,
        env={
            "_BAKE_COMPLETE": "complete_zsh",
            "_TYPER_COMPLETE_ARGS": f"bake secret set {KEY} fake-value {complete}",
        },
        prog_name="bake",
    )

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert "shell history" not in result.output


def test_set_refuses_stdin_that_is_not_text_without_showing_it() -> None:
    bakebook = _Typed()

    result = _set(bakebook, KEY, stdin=b"fake-\xff")

    assert result.exit_code == 1
    assert "stdin is not UTF-8 text" in _text(result.stderr)
    assert "fake-" not in result.output
    assert bakebook.get_secret(KEY) is None


OLD_FORMS = {
    "word": (KEY, "fake-new"),
    "dash": (KEY, "-fake-new"),
    "two-dashes": (KEY, "--fake-new"),
    "option-with-a-value": (KEY, "--fake=new"),
    "dash-before-the-key": ("-fake-new", KEY),
    "after-the-separator": (KEY, "--", "-fake-new"),
    "several-words": (KEY, "fake-new", "--fake", "new"),
    "assignment": (f"{KEY}=fake-new",),
    "only-a-dashed-value": ("-fake-new",),
}


@pytest.mark.parametrize("args", OLD_FORMS.values(), ids=OLD_FORMS)
def test_set_refuses_a_value_on_the_command_line_without_repeating_it(
    args: tuple[str, ...], caplog: pytest.LogCaptureFixture
) -> None:
    bakebook = _Typed()
    bakebook.vault().set(KEY, "kept-old")
    bakebook.bake_log = "debug"
    bakebook.bake_log_verbosity = 3
    caplog.set_level("DEBUG")

    result = _set(bakebook, *args, stdin="kept-stdin")

    assert result.exit_code == 2
    message = _text(result.stderr)
    assert "`bake secret set KEY`" in message
    assert "`some-command | bake secret set KEY`" in message
    for text in (result.stdout, result.stderr, caplog.text):
        assert "fake" not in text
        assert "kept" not in text
    assert bakebook.get_secret(KEY) == "kept-old"


def test_set_without_a_key_exits_2() -> None:
    result = _set(_Typed())

    assert result.exit_code == 2
    assert "Missing argument 'key'" in _text(result.stderr)


REMOTE_NOTE = (
    f"The remote is unchanged; `bake secret refresh {KEY}` replaces this value with the remote one."
)
ONLY_COPY_NOTE = "bake keeps no other copy."


@pytest.mark.parametrize(
    ("fetch_fn", "note"),
    [
        (CallableFetchFn[str | None](KEY, fetch=lambda: "fake-remote"), REMOTE_NOTE),
        (NullFetchFn[str | None](KEY), ONLY_COPY_NOTE),
        (UserInputFetchFn(KEY), ONLY_COPY_NOTE),
    ],
    ids=["fetched", "typed", "asked"],
)
def test_set_names_the_store_and_what_else_holds_the_value(
    fetch_fn: FetchFn[str | None], note: str
) -> None:
    class Book(SecretUtils):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (fetch_fn,)

    result = _set(Book(), KEY, stdin="fake-one")

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert strip_ansi(result.stderr).splitlines() == [
        f"{MARKS.ok} {KEY}  saved in the system keyring on this machine",
        f"  {MARKS.gutter} {note}",
    ]


@pytest.mark.parametrize("coloured", [True, False])
def test_only_the_mark_of_a_saved_key_has_colour(
    monkeypatch: pytest.MonkeyPatch, coloured: bool
) -> None:
    shown, terminal = record_terminal(coloured=coloured)
    monkeypatch.setattr(console, "err", terminal)

    _set(_Typed(), KEY, stdin="fake-one")

    def sgr(code: int, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if coloured else text

    bold, dim, green = 1, 2, 32
    assert shown.getvalue().splitlines() == [
        f"{sgr(green, MARKS.ok)} {sgr(bold, KEY)}  "
        f"{sgr(dim, 'saved in the system keyring on this machine')}",
        f"  {sgr(dim, MARKS.gutter)} {ONLY_COPY_NOTE}",
    ]
