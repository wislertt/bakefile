import copy
import logging
import pickle
import signal
import subprocess
import sys
from collections.abc import Callable
from contextlib import suppress
from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from bake.ui import console
from bake.ui.run import RunError, run, run_script
from bake.ui.run.result import HIDDEN_OUTPUT, exit_code
from bake.ui.run.step import exit_code_of
from tests.utils.errors import all_an_error_holds

SECRET = "SECRETVALUE-do-not-show-123"

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="signals end no command there")


def _python(code: str, *args: str) -> list[str]:
    return [sys.executable, "-c", code, *args]


FAILS = _python("import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)")


def _in_step(*args: Any, **options: Any) -> Any:
    with console.step("Build", collapse=True):
        return run(*args, **options)


every_way = pytest.mark.parametrize(
    ("way", "options"),
    [
        pytest.param(run, {}, id="plain"),
        pytest.param(run, {"capture_output": True}, id="captured"),
        pytest.param(run, {"capture_output": True, "stream": True}, id="shown"),
        pytest.param(run, {"collapse": True}, id="collapsed"),
        pytest.param(run, {"interactive": True}, id="interactive"),
        pytest.param(_in_step, {}, id="step"),
        pytest.param(_in_step, {"capture_output": True}, id="captured-step"),
    ],
)
Way = Callable[..., Any]


@pytest.fixture
def no_typer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "typer")


@every_way
def test_a_failure_has_the_four_values(way: Way, options: dict[str, Any]) -> None:
    with pytest.raises(subprocess.CalledProcessError) as raised:
        way(FAILS, **options)

    error = raised.value
    is_capture = "capture_output" in options
    assert isinstance(error, RunError)
    assert (error.cmd, error.returncode) == (FAILS, 3)
    said = [text and text.split() for text in (error.stdout, error.stderr)]
    assert said == ([["out"], ["err"]] if is_capture else [None, None])
    assert (error.stdout_bytes is not None) is is_capture
    assert str(error) == str(subprocess.CalledProcessError(3, FAILS))
    assert error.__context__ is None


def test_it_is_an_exit_once_typer_is_loaded() -> None:
    error = RunError(3, "false")

    assert isinstance(error, typer.Exit)
    assert (type(error).__name__, error.exit_code) == ("RunError", 3)


@pytest.mark.usefixtures("no_typer")
def test_it_is_no_exit_without_typer_and_loads_none() -> None:
    with pytest.raises(RunError) as raised:
        run(FAILS)

    assert not isinstance(raised.value, typer.Exit)
    assert "typer" not in sys.modules
    assert exit_code_of(raised.value) == 3


@pytest.mark.parametrize("remake", [copy.copy, lambda error: pickle.loads(pickle.dumps(error))])
def test_it_can_be_copied_and_sent_to_another_process(remake: Callable[[RunError], Any]) -> None:
    with pytest.raises(RunError) as raised:
        run(FAILS, capture_output=True)

    again = remake(raised.value)

    assert isinstance(again, RunError) and isinstance(again, typer.Exit)
    assert (again.args, vars(again), again.exit_code) == (
        raised.value.args,
        vars(raised.value),
        3,
    )


@pytest.mark.parametrize(("returncode", "code"), [(0, 0), (3, 3), (-9, 137), (-15, 143)])
def test_an_exit_code_is_what_a_shell_reports(returncode: int, code: int) -> None:
    assert exit_code(returncode) == code
    assert exit_code_of(subprocess.CalledProcessError(returncode, "x")) == (code or 1)


@pytest.mark.parametrize(
    ("command", "code"),
    [
        (FAILS, 3),
        pytest.param(["/bin/sh", "-c", "kill -KILL $$"], 137, marks=posix_only),
        pytest.param("no-such-program-anywhere", 127, marks=posix_only),
    ],
    ids=["exit", "signal", "missing"],
)
def test_a_callers_typer_app_ends_with_the_code(command: str | list[str], code: int) -> None:
    app = typer.Typer()

    @app.command()
    def build() -> None:
        run(command)

    result = CliRunner().invoke(app, [])

    assert result.exit_code == code


@posix_only
def test_a_command_ended_by_a_signal_keeps_its_own_returncode() -> None:
    with pytest.raises(RunError) as raised:
        run(["/bin/sh", "-c", "kill -KILL $$"])

    assert (raised.value.returncode, raised.value.exit_code) == (-signal.SIGKILL, 137)


@pytest.mark.parametrize("capture", [False, True])
def test_check_returncode_raises_the_same_error(capture: bool) -> None:
    passed = run(_python(""), capture_output=capture)
    failed = run(FAILS, capture_output=capture, check=False)

    passed.check_returncode()
    with pytest.raises(RunError) as raised:
        failed.check_returncode()

    assert (raised.value.cmd, raised.value.returncode) == (FAILS, 3)
    assert raised.value.stdout == failed.stdout


NAMED = [
    pytest.param({"echo_cmd": "deploy"}, "deploy", id="echo_cmd"),
    pytest.param({"redact": True}, "<redacted>", id="redact"),
    pytest.param({"redact": True, "echo_cmd": "deploy"}, "deploy", id="both"),
]


@pytest.mark.parametrize(("naming", "shown"), NAMED)
class TestAHiddenCommand:
    @pytest.mark.parametrize("capture", [False, True])
    @pytest.mark.parametrize("way", [run, _in_step])
    def test_a_failure_names_only_what_is_shown(
        self, way: Way, naming: dict[str, Any], shown: str, capture: bool
    ) -> None:
        with pytest.raises(RunError) as raised:
            way(_python("raise SystemExit(3)", SECRET), capture_output=capture, **naming)

        assert raised.value.cmd == shown
        assert SECRET not in all_an_error_holds(raised.value)
        assert SECRET.encode() not in pickle.dumps(raised.value)

    # under coverage a new Python can miss the first signal, a Ctrl-C
    @pytest.mark.usefixtures("quick_stops")
    @pytest.mark.parametrize(
        ("command", "options"),
        [
            ([SECRET], {}),
            ([f"\0{SECRET}"], {}),
            (_python("import time; time.sleep(60)", SECRET), {"timeout": 0.1}),
        ],
        ids=["missing", "null-byte", "timeout"],
    )
    @pytest.mark.parametrize("capture", [False, pytest.param(True, marks=pytest.mark.slow)])
    def test_the_other_errors_name_only_what_is_shown(
        self,
        command: list[str],
        options: dict[str, Any],
        capture: bool,
        naming: dict[str, Any],
        shown: str,
    ) -> None:
        with pytest.raises((OSError, ValueError, subprocess.TimeoutExpired)) as raised:
            run(command, capture_output=capture, **options, **naming)

        assert shown in str(raised.value)
        assert SECRET not in all_an_error_holds(raised.value)

    @pytest.mark.parametrize("capture", [False, True])
    def test_check_returncode_names_only_what_is_shown(
        self, naming: dict[str, Any], shown: str, capture: bool
    ) -> None:
        result = run(
            _python("raise SystemExit(3)", SECRET), capture_output=capture, check=False, **naming
        )

        with pytest.raises(RunError) as raised:
            result.check_returncode()

        assert raised.value.cmd == shown
        assert SECRET not in all_an_error_holds(raised.value)


class TestARedactedResult:
    PRINTS = _python(f"print({SECRET!r}); raise SystemExit(3)")

    def test_it_holds_the_text_but_never_prints_it(self) -> None:
        result = run(self.PRINTS, capture_output=True, check=False, redact=True)

        assert result.stdout.strip() == SECRET
        assert result.args == "<redacted>"
        assert repr(result) == str(result) == "CapturedProcess(args='<redacted>', returncode=3)"

    def test_its_error_never_holds_the_output(self) -> None:
        result = run(self.PRINTS, capture_output=True, check=False, redact=True)

        with pytest.raises(RunError) as raised:
            result.check_returncode()

        assert SECRET not in all_an_error_holds(raised.value)
        assert (raised.value.stdout, raised.value.stdout_bytes) == (None, None)

    @pytest.mark.parametrize("start", [run, lambda *a, **k: run_script("Title", *a, **k)])
    @pytest.mark.parametrize("capture", [False, True])
    def test_a_dry_run_does_not_print_the_command(self, start: Way, capture: bool) -> None:
        result = start(
            f"echo {SECRET}", capture_output=capture, redact=True, dry_run=True, echo=False
        )

        assert SECRET not in repr(result)

    @pytest.mark.parametrize("way", [run, _in_step])
    @pytest.mark.parametrize("capture", [False, True])
    def test_a_failure_says_the_output_was_hidden_and_how_to_read_it(
        self,
        way: Way,
        capture: bool,
        capfd: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.DEBUG), pytest.raises(RunError) as raised:
            way(self.PRINTS, capture_output=capture, redact=True)

        printed = capfd.readouterr()
        assert HIDDEN_OUTPUT in str(raised.value)
        assert HIDDEN_OUTPUT in " ".join(printed.err.split())
        assert SECRET not in printed.out + printed.err + str([vars(r) for r in caplog.records])

    @pytest.mark.parametrize(
        ("command", "options"),
        [(PRINTS, {"check": False}), ([SECRET], {})],
        ids=["asked", "missing"],
    )
    def test_nothing_is_said_when_no_failed_output_was_hidden(
        self, command: list[str], options: dict[str, Any], capfd: pytest.CaptureFixture[str]
    ) -> None:
        with suppress(FileNotFoundError):
            run(command, redact=True, **options)

        assert "redact=True" not in capfd.readouterr().err


@pytest.mark.parametrize(
    "way",
    [
        pytest.param(
            lambda text: run(_python("input()"), input=text, redact=True, capture_output=True),
            id="input",
        ),
        pytest.param(lambda text: run_script("Build", text, redact=True), id="script"),
    ],
)
def test_a_secret_that_cannot_be_encoded_is_in_no_error(way: Callable[[str], Any]) -> None:
    with pytest.raises(ValueError, match="UTF-8") as raised:
        way(f"echo {SECRET}\udc80")

    assert SECRET not in all_an_error_holds(raised.value)


def test_an_input_that_cannot_be_encoded_raises_the_codecs_own_error() -> None:
    with pytest.raises(UnicodeEncodeError, match="surrogates"):
        run(_python("input()"), input="a\udc80")
