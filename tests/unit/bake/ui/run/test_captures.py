import contextlib
import logging
import os
import re
import shlex
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import Context
from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import CapturedProcess, RunError, run, run_script, run_uv, window
from tests.utils.errors import all_an_error_holds
from tests.utils.interrupt import wait_until
from tests.utils.quick_cases import mark_slow_except

SECRET = "SECRETVALUE-do-not-show-123"

# bytes that a terminal, a cleaner or a text layer would change
RAW_OUT = b"one\r\ntwo\rthree\n\x1b[31mred\x1b[0m\ttab \xc3\xa9\xff no newline"
RAW_ERR = b"\x1b[1mwarn\x1b[0m\r\n\r50%\r100%\n\n"
EXACT_OUT = "one\r\ntwo\rthree\n\x1b[31mred\x1b[0m\ttab é� no newline"
EXACT_ERR = "\x1b[1mwarn\x1b[0m\r\n\r50%\r100%\n\n"


def _python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def _writes(out: bytes = b"", err: bytes = b"", code: int = 0) -> list[str]:
    return _python(
        f"import sys; sys.stdout.buffer.write({out!r}); sys.stderr.buffer.write({err!r}); "
        f"sys.exit({code})"
    )


def _lines(text: str) -> list[str]:
    return [line for line in strip_ansi(text).splitlines() if line]


class _NoLive:
    def __init__(self, _frame: object) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(os, "isatty", lambda _fd: True)
    monkeypatch.setattr(window, "_make_live", _NoLive)


@pytest.fixture
def no_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(console.err, "is_interactive", False)


def _in_thread(*args: Any, **options: Any) -> Any:
    results: list[Any] = []
    thread = threading.Thread(target=lambda: results.append(run(*args, **options)))
    thread.start()
    thread.join()
    return results[0]


def _in_step(*args: Any, **options: Any) -> Any:
    with console.step("Build", collapse=True):
        return run(*args, **options)


WAYS = [
    pytest.param(run, {}, id="quiet"),
    pytest.param(run, {"stream": True}, id="shown"),
    pytest.param(run, {"stream": True, "collapse": True}, id="collapsed"),
    pytest.param(run, {"redact": True}, id="redacted"),
    pytest.param(_in_thread, {}, id="quiet-thread"),
    pytest.param(_in_thread, {"stream": True}, id="shown-thread"),
    pytest.param(_in_step, {}, id="quiet-step"),
    pytest.param(_in_step, {"stream": True}, id="shown-step"),
]
every_way = pytest.mark.parametrize(("way", "options"), WAYS)
Way = Callable[..., Any]

# each way once, and most of those that draw on a terminal there
QUICK = {
    ("quiet", "terminal"),
    ("shown", "terminal"),
    ("shown", "no_terminal"),
    ("collapsed", "terminal"),
    ("redacted", "no_terminal"),
    ("quiet-thread", "no_terminal"),
    ("shown-thread", "terminal"),
    ("quiet-step", "no_terminal"),
    ("shown-step", "terminal"),
}


@pytest.mark.parametrize(
    ("way", "options", "screen"),
    mark_slow_except(
        QUICK,
        (
            ((way.id, screen), pytest.param(*way.values, screen, id=f"{screen}-{way.id}"))
            for screen in ("terminal", "no_terminal")
            for way in WAYS
        ),
    ),
)
class TestTheResultIsTheSameHoweverItLooks:
    @pytest.fixture(autouse=True)
    def on_screen(self, screen: str, request: pytest.FixtureRequest) -> None:
        request.getfixturevalue(screen)

    def test_text_and_bytes_are_exact(self, way: Way, options: dict[str, Any]) -> None:
        result = way(_writes(RAW_OUT, RAW_ERR, 3), capture_output=True, check=False, **options)

        assert (result.returncode, result.stdout, result.stderr) == (3, EXACT_OUT, EXACT_ERR)
        assert (result.stdout_bytes, result.stderr_bytes) == (RAW_OUT, RAW_ERR)

    def test_the_command_writes_to_plain_pipes(self, way: Way, options: dict[str, Any]) -> None:
        code = "import os, sys; print(os.isatty(1), os.isatty(2))"

        result = way(_python(code), capture_output=True, **options)

        assert result.stdout.split() == ["False", "False"]

    def test_no_variable_is_added_or_removed(
        self, way: Way, options: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("NO_COLOR", raising=False)
        monkeypatch.setenv("CLICOLOR", "1")
        code = "import json, os; print(json.dumps(dict(os.environ)))"

        result = way(_python(code), capture_output=True, env={"NAMED": "1"}, **options)
        expected = subprocess.run(
            _python(code),
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "NAMED": "1"},
        )

        seen = dict(re.findall(r'"(\w+)": "((?:[^"\\]|\\.)*)"', result.stdout))
        wanted = dict(re.findall(r'"(\w+)": "((?:[^"\\]|\\.)*)"', expected.stdout))
        # bake's own marker: without it a nested bake in GitHub Actions prints other text
        assert seen.pop("_BAKE_NESTED") == "1"
        assert seen == wanted

    def test_a_large_output_on_one_stream_does_not_block(
        self, way: Way, options: dict[str, Any]
    ) -> None:
        size = 1_000_000
        code = f"import sys; sys.stderr.write('e' * {size}); sys.stdout.write('end')"

        result = way(_python(code), capture_output=True, timeout=60, **options)

        assert (len(result.stderr), result.stdout) == (size, "end")

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param("x" * 1_000_000, id="str"),
            pytest.param(b"\xff\x00" * 500_000, id="bytes", marks=pytest.mark.slow),
        ],
    )
    def test_input_larger_than_a_pipe_does_not_block(
        self, way: Way, options: dict[str, Any], value: str | bytes
    ) -> None:
        # the command writes as much as it reads, before it has read it all
        echo = "import shutil, sys; shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)"

        result = way(_python(echo), input=value, capture_output=True, timeout=60, **options)

        assert result.stdout_bytes == (value.encode() if isinstance(value, str) else value)


@pytest.mark.parametrize("options", [{}, {"stream": True}], ids=["quiet", "shown"])
def test_bytes_input_larger_than_a_pipe_does_not_block(options: dict[str, Any]) -> None:
    value = b"\xff\x00" * 500_000
    echo = "import shutil, sys; shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)"

    result = run(_python(echo), input=value, capture_output=True, timeout=60, **options)

    assert result.stdout_bytes == value


@every_way
@pytest.mark.slow
class TestATimeout:
    # SIGINT comes first and would print a traceback
    PRINTS_THEN_SLEEPS = (
        "import signal, time; signal.signal(signal.SIGINT, signal.SIG_DFL); "
        "print('so far', flush=True); time.sleep(60)"
    )

    @pytest.mark.usefixtures("terminal")
    def test_it_holds_the_text_so_far(self, way: Way, options: dict[str, Any]) -> None:
        if way is _in_thread:
            pytest.skip("the error stays in the thread")

        with pytest.raises(subprocess.TimeoutExpired) as raised:
            way(_python(self.PRINTS_THEN_SLEEPS), capture_output=True, timeout=3, **options)

        assert raised.value.timeout == 3
        if options.get("redact"):
            assert "so far" not in str(vars(raised.value))
            assert "sleep" not in str(raised.value) + str(vars(raised.value))
        else:
            assert raised.value.stdout is not None
            assert str(raised.value.stdout).split() == ["so", "far"]
            assert raised.value.stderr == ""


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell")
@pytest.mark.parametrize("options", [{}, {"stream": True}, {"collapse": True}], ids=str)
@pytest.mark.usefixtures("terminal", "quick_stops")
@pytest.mark.slow
def test_a_timeout_ends_the_wait_for_a_helper_that_holds_the_output(
    options: dict[str, Any], tmp_path: Path
) -> None:
    helper = tmp_path / "helper"
    try:
        with pytest.raises(subprocess.TimeoutExpired) as raised:
            run(
                f"echo left; sleep 60 & echo $! > {shlex.quote(str(helper))}",
                capture_output=True,
                timeout=1.5,
                **options,
            )
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(helper.read_text()), 9)

    assert raised.value.stdout == "left\n"


@pytest.mark.parametrize(
    "options", [{}, {"stream": True}, {"collapse": True}, {"redact": True}], ids=str
)
@pytest.mark.usefixtures("terminal")
@pytest.mark.slow
def test_a_timeout_in_the_middle_of_a_character_is_still_a_timeout(
    options: dict[str, Any],
) -> None:
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        run(
            r"printf 'ok \342\202'; sleep 60",
            capture_output=True,
            timeout=1.5,
            **options,
        )

    assert raised.value.stdout == (None if options.get("redact") else "ok \ufffd")
    assert ("sleep" in all_an_error_holds(raised.value)) is ("redact" not in options)


class TestWhatIsPrinted:
    CMD = "echo out; echo err >&2"

    @pytest.mark.parametrize("screen", ["terminal", "no_terminal"])
    def test_a_quiet_capture_prints_only_the_two_lines(
        self, screen: str, request: pytest.FixtureRequest, capfd: pytest.CaptureFixture[str]
    ) -> None:
        request.getfixturevalue(screen)
        _ = capfd.readouterr()

        run(self.CMD, capture_output=True)

        printed = capfd.readouterr()
        assert printed.out == ""
        first, last = _lines(printed.err)
        assert first == f"{MARKS.cmd} {self.CMD}"
        assert re.fullmatch(rf"{MARKS.ok} {self.CMD}  \d+\.\ds", last)

    @pytest.mark.parametrize("screen", ["terminal", "no_terminal"])
    def test_a_shown_capture_prints_the_output_between_the_same_two_lines(
        self, screen: str, request: pytest.FixtureRequest, capfd: pytest.CaptureFixture[str]
    ) -> None:
        request.getfixturevalue(screen)
        _ = capfd.readouterr()

        run(self.CMD, capture_output=True, stream=True)

        printed = capfd.readouterr()
        assert printed.out == "out\n"
        first, output, last = _lines(printed.err)
        assert (first, output) == (f"{MARKS.cmd} {self.CMD}", "err")
        assert re.fullmatch(rf"{MARKS.ok} {self.CMD}  \d+\.\ds", last)

    @pytest.mark.usefixtures("no_terminal")
    def test_a_shown_capture_reaches_a_stdout_that_is_no_terminal_untouched(
        self, capfdbinary: pytest.CaptureFixture[bytes]
    ) -> None:
        _ = capfdbinary.readouterr()

        run(_writes(RAW_OUT), capture_output=True, stream=True)

        assert capfdbinary.readouterr().out == RAW_OUT

    @pytest.mark.usefixtures("no_terminal")
    def test_a_shown_capture_shows_a_prompt_before_its_line_ends(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        read_end, write_end = os.pipe()

        def answer() -> None:
            if wait_until(lambda: "name? " in capfd.readouterr().out, timeout=10):
                os.write(write_end, b"Ada\n")
            os.close(write_end)

        person = threading.Thread(target=answer)
        person.start()
        result = run(
            _python("print('hi', input('name? '))"),
            capture_output=True,
            stream=True,
            stdin=read_end,
            check=False,
        )
        person.join()
        os.close(read_end)

        assert result.stdout.split() == ["name?", "hi", "Ada"]

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX file descriptors")
    def test_a_closed_stdout_does_not_change_the_result(self) -> None:
        script = (
            "import os, sys\n"
            "from bake.ui.run import run\n"
            "read_end, write_end = os.pipe()\n"
            "os.close(read_end)\n"
            "os.dup2(write_end, 1)\n"
            "result = run('head -c 1000000 /dev/zero', capture_output=True, stream=True)\n"
            "os._exit(0 if len(result.stdout_bytes) == 1_000_000 else 1)\n"
        )

        assert subprocess.run([sys.executable, "-c", script], timeout=60).returncode == 0

    @pytest.mark.usefixtures("no_terminal")
    def test_stream_false_beside_a_capture_changes_nothing(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run(self.CMD, capture_output=True, stream=False)

        printed = capfd.readouterr()
        assert (result.stdout, result.stderr, printed.out) == ("out\n", "err\n", "")
        assert len(_lines(printed.err)) == 2

    @pytest.mark.usefixtures("no_terminal")
    def test_run_script_and_ctx_are_quiet_too(
        self, real_ctx: Context, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        results = [
            run_script("Title", "echo out", capture_output=True),
            real_ctx.run("echo out", capture_output=True),
            real_ctx.run_script("Title", "echo out", capture_output=True),
        ]

        assert [result.stdout for result in results] == ["out\n"] * 3
        assert capfd.readouterr().out == ""


class TestAFailure:
    NUMBERED = "for i in range(1, 81): print('line', i)\nraise SystemExit(4)"
    ALL = "".join(f"line {i}\n" for i in range(1, 81))

    @staticmethod
    def _under_gutter(text: str) -> list[str]:
        gutter = f"{MARKS.gutter} "
        return [line.split(gutter, 1)[1] for line in _lines(text) if gutter in line]

    @pytest.mark.parametrize("echo", [True, False])
    @pytest.mark.usefixtures("no_terminal")
    def test_a_quiet_one_shows_the_last_50_lines_and_the_error_holds_all(
        self, echo: bool, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError) as raised:
            run(_python(self.NUMBERED), capture_output=True, echo=echo, echo_cmd="numbered")

        printed = capfd.readouterr()
        assert self._under_gutter(printed.err) == [f"line {i}" for i in range(31, 81)]
        assert f"{MARKS.fail} numbered  exit 4" in strip_ansi(printed.err)
        error = raised.value
        assert isinstance(error, RunError)
        assert (error.exit_code, error.returncode) == (4, 4)
        assert error.stdout is not None
        assert error.stdout.replace("\r\n", "\n") == self.ALL
        assert error.stdout_bytes == error.stdout.encode()
        assert (error.stderr, error.stderr_bytes) == ("", b"")

    @pytest.mark.usefixtures("terminal")
    def test_a_quiet_one_in_a_collapsing_step_shows_the_last_50_lines(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError), console.step("Build", collapse=True):
            run(_python(self.NUMBERED), capture_output=True)

        shown = [line for line in self._under_gutter(capfd.readouterr().err) if "line" in line]
        assert shown[-50:] == [f"line {i}" for i in range(31, 81)]
        assert "line 30" not in shown

    @pytest.mark.parametrize(
        ("out", "err", "shown"),
        [
            (b"real error\n", b"".join(b"\r%d%%" % i for i in range(101)), ["real error", "100%"]),
            (b"real error\n", b"50%\r100%\r", ["real error", "100%"]),
            (b"one\r\n\r\ntwo\r\n", b"", ["one", "", "two"]),
        ],
        ids=["progress-bar", "progress-bar-ending-in-cr", "crlf"],
    )
    @pytest.mark.usefixtures("no_terminal")
    def test_only_a_newline_ends_a_line_of_the_last_50(
        self, out: bytes, err: bytes, shown: list[str], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError):
            run(_writes(out, err, 1), capture_output=True, echo_cmd="demo")

        assert [line.strip() for line in self._under_gutter(capfd.readouterr().err)] == shown

    @pytest.mark.usefixtures("no_terminal")
    def test_a_quiet_one_the_caller_lets_fail_prints_only_the_two_lines(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run("echo boom; exit 3", capture_output=True, check=False)

        assert result.stdout == "boom\n"
        first, last = _lines(capfd.readouterr().err)
        assert first == f"{MARKS.cmd} echo boom; exit 3"
        assert re.fullmatch(rf"{MARKS.fail} echo boom; exit 3  exit 3  \d+\.\ds", last)

    @pytest.mark.usefixtures("no_terminal")
    def test_a_shown_one_does_not_show_its_output_twice(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        with pytest.raises(RunError) as raised:
            run("echo boom; exit 3", capture_output=True, stream=True)

        printed = capfd.readouterr()
        assert printed.out == "boom\n"
        assert "boom" not in _lines(printed.err)[-1].replace("echo boom", "")
        assert raised.value.stdout == "boom\n"

    @pytest.mark.usefixtures("terminal")
    @pytest.mark.parametrize("options", [{}, {"stream": True}], ids=["quiet", "shown"])
    @pytest.mark.slow
    def test_a_timeout_in_a_step_leaves_the_result_and_the_output(
        self, options: dict[str, Any], capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()
        command = "echo boom; exec sleep 30"

        with pytest.raises(subprocess.TimeoutExpired):
            _in_step(command, capture_output=True, timeout=1.5, **options)

        shown = _lines(capfd.readouterr().err)
        assert any("timed out" in line for line in shown)
        assert sum(line.endswith(" boom") for line in shown) == 1


@every_way
@pytest.mark.parametrize("code", [0, 3])
def test_captured_output_goes_into_no_log_record(
    way: Way,
    options: dict[str, Any],
    code: int,
    caplog: pytest.LogCaptureFixture,
    terminal: None,
) -> None:
    _ = terminal
    # made by the command, so the secret is in its output but not in its text
    prints_secret = _python(
        f"import sys; s = {SECRET[::-1]!r}[::-1]; print(s); print(s, file=sys.stderr); "
        f"sys.exit({code})"
    )
    with (
        caplog.at_level(logging.DEBUG),
        contextlib.suppress(typer.Exit),
    ):
        way(prints_secret, capture_output=True, check=way is not _in_thread, **options)

    assert caplog.records
    assert SECRET not in str([vars(record) for record in caplog.records])


every_screen = pytest.mark.parametrize("screen", ["terminal", "no_terminal"])
every_capture = pytest.mark.parametrize(
    "options", [{}, {"capture_output": True}, {"capture_output": True, "stream": False}], ids=str
)


class TestRedact:
    @every_screen
    @every_capture
    def test_nothing_shows_the_command_the_output_or_the_input(
        self,
        options: dict[str, Any],
        screen: str,
        request: pytest.FixtureRequest,
        capfd: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        request.getfixturevalue(screen)
        echo = f"import sys; print({SECRET!r}); sys.stderr.write(sys.stdin.read()); sys.exit(3)"

        with caplog.at_level(logging.DEBUG), pytest.raises(RunError) as raised:
            run(_python(echo), redact=True, input=SECRET, **options)

        printed = capfd.readouterr()
        assert SECRET not in printed.out + printed.err
        assert SECRET not in str([vars(record) for record in caplog.records])
        assert SECRET not in str(raised.value) + str(vars(raised.value))
        assert raised.value.exit_code == 3

    @every_screen
    @every_capture
    def test_a_missing_program_is_not_named(
        self, options: dict[str, Any], screen: str, request: pytest.FixtureRequest
    ) -> None:
        request.getfixturevalue(screen)

        with pytest.raises(FileNotFoundError) as raised:
            run([SECRET], redact=True, **options)

        assert SECRET not in all_an_error_holds(raised.value)

    # under coverage a new Python can miss the first signal, a Ctrl-C
    @pytest.mark.usefixtures("quick_stops")
    @pytest.mark.parametrize(
        ("options", "screen"),
        [
            ({}, "terminal"),
            pytest.param({}, "no_terminal", marks=pytest.mark.slow),
            pytest.param({"capture_output": True}, "terminal", marks=pytest.mark.slow),
            ({"capture_output": True}, "no_terminal"),
            ({"capture_output": True, "stream": False}, "terminal"),
            pytest.param(
                {"capture_output": True, "stream": False}, "no_terminal", marks=pytest.mark.slow
            ),
        ],
        ids=str,
    )
    def test_a_timeout_does_not_hold_the_command(
        self, options: dict[str, Any], screen: str, request: pytest.FixtureRequest
    ) -> None:
        request.getfixturevalue(screen)

        with pytest.raises(subprocess.TimeoutExpired) as timed_out:
            run(
                [*_python("import time; time.sleep(60)"), SECRET],
                redact=True,
                timeout=0.1,
                **options,
            )

        assert timed_out.value.args == ("<redacted>", 0.1)
        assert SECRET not in all_an_error_holds(timed_out.value)

    @every_screen
    @every_capture
    def test_an_error_the_caller_was_handling_is_left_alone(
        self, options: dict[str, Any], screen: str, request: pytest.FixtureRequest
    ) -> None:
        request.getfixturevalue(screen)
        earlier = subprocess.TimeoutExpired("earlier", 5, "its output")

        with pytest.raises(FileNotFoundError) as raised:
            try:
                raise earlier
            except subprocess.TimeoutExpired:
                run([SECRET], redact=True, **options)

        assert raised.value.__context__ is earlier
        assert (earlier.cmd, earlier.output) == ("earlier", "its output")


class TestInput:
    @pytest.mark.parametrize("screen", ["terminal", "no_terminal"])
    @pytest.mark.parametrize("options", [{}, {"collapse": True}], ids=["live", "collapsed"])
    @pytest.mark.parametrize("value", ["é\n", b"\xff\x00"], ids=["str", "bytes"])
    def test_it_works_without_a_capture_and_is_never_shown(
        self,
        value: str | bytes,
        options: dict[str, Any],
        screen: str,
        request: pytest.FixtureRequest,
        tmp_path: Path,
        capfd: pytest.CaptureFixture[str],
    ) -> None:
        request.getfixturevalue(screen)
        received = tmp_path / "received"
        _ = capfd.readouterr()
        save = (
            f"import pathlib, sys; print('saved'); "
            f"pathlib.Path({str(received)!r}).write_bytes(sys.stdin.buffer.read())"
        )

        run(_python(save), input=value, echo_cmd="save", **options)

        assert received.read_bytes() == (value.encode() if isinstance(value, str) else value)
        printed = capfd.readouterr()
        assert "é" not in printed.out + printed.err


class TestDryRun:
    @pytest.mark.parametrize("options", [{}, {"stream": True}], ids=["quiet", "shown"])
    def test_it_returns_empty_text_and_bytes(
        self, options: dict[str, Any], real_ctx: Context
    ) -> None:
        results = [
            run("exit 3", capture_output=True, dry_run=True, **options),
            run_script("Title", "exit 3", capture_output=True, dry_run=True, **options),
            run_uv(["sync"], dry_run=True, **options),
            real_ctx.run("exit 3", capture_output=True, dry_run=True, **options),
        ]

        for result in results:
            assert isinstance(result, CapturedProcess)
            assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
            assert (result.stdout_bytes, result.stderr_bytes) == (b"", b"")
