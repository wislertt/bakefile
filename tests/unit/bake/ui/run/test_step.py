import importlib
import io
import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator

import pytest
import typer
from rich.console import RenderableType
from rich.live import Live

from bake.cli.common.context import context
from bake.ui import console, run
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import RunError
from bake.ui.run.open_step import OpenStep
from bake.utils._sigterm import sigterm_interrupts
from bake.utils.settings import bake_settings

step_module = importlib.import_module("bake.ui.run.step")
TIME = r"\d+\.\ds"
BOLD, DIM = "\x1b[1m", "\x1b[2m"


class _FakeLive:
    last: "_FakeLive"

    def __init__(self, events: list[str], frame: object) -> None:
        self.events = events
        self.frame = frame
        _FakeLive.last = self

    def start(self) -> None:
        self.events.append("spin")

    def stop(self) -> None:
        self.events.append("stop")


@pytest.fixture
def err(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> io.StringIO:
    # the commands' own output goes to the real fds, which capfd swallows
    _ = capfd
    buf = io.StringIO()
    tty = console.Console(
        file=buf,
        force_terminal=True,
        force_interactive=False,
        color_system="standard",
        no_color=False,
        width=100,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "err", tty)
    monkeypatch.setattr(bake_settings, "github_actions", False)
    return buf


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch, err: io.StringIO) -> Iterator[list[str]]:
    _ = err  # the test console must be in place before it turns interactive
    events: list[str] = []
    monkeypatch.setattr(console.err, "is_interactive", True)
    monkeypatch.setattr(step_module, "_make_live", lambda frame: _FakeLive(events, frame))
    yield events


def _lines(buf: io.StringIO) -> list[str]:
    return strip_ansi(buf.getvalue()).splitlines()


def _raw_line(buf: io.StringIO, plain_start: str) -> str:
    return next(
        line for line in buf.getvalue().splitlines() if strip_ansi(line).startswith(plain_start)
    )


class TestStep:
    def test_pass_opens_with_the_name_and_ends_with_its_result_line(self, err: io.StringIO) -> None:
        with console.step("Setting up tools"):
            run("true")

        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} Setting up tools"
        assert lines[1] == f"{MARKS.cmd} true"
        assert re.fullmatch(rf"{MARKS.ok} true  {TIME}", lines[2])
        assert re.fullmatch(rf"{MARKS.ok} Setting up tools  {TIME}", lines[3])
        # the result line ends the block, so no blank line follows it
        assert lines[4:] == []

    def test_failing_command_fails_the_step_and_re_raises(self, err: io.StringIO) -> None:
        with pytest.raises(RunError) as exc_info, console.step("Setting up tools"):
            run("exit 3")

        assert exc_info.value.exit_code == 3
        assert re.fullmatch(rf"{MARKS.fail} Setting up tools  exit 3  {TIME}", _lines(err)[-1])

    @pytest.mark.parametrize(
        ("exc", "code"),
        [
            (subprocess.CalledProcessError(4, "x"), 4),
            (ValueError("boom"), 1),
            (typer.Exit(5), 5),
            (SystemExit(6), 6),
            (KeyboardInterrupt(), 130),
        ],
    )
    def test_exception_gives_its_exit_code(
        self, err: io.StringIO, exc: BaseException, code: int
    ) -> None:
        with pytest.raises(type(exc)), console.step("Build"):
            raise exc

        assert re.fullmatch(rf"{MARKS.fail} Build  exit {code}  {TIME}", _lines(err)[-1])

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.usefixtures("default_sigint")
    @pytest.mark.parametrize(
        "signals",
        [
            pytest.param([signal.SIGTERM], id="term"),
            pytest.param([signal.SIGINT, signal.SIGTERM], id="int term"),
        ],
    )
    def test_sigterm_gives_the_code_bake_exits_with(
        self, err: io.StringIO, signals: list[signal.Signals]
    ) -> None:
        def receive(left: list[signal.Signals]) -> None:
            try:
                signal.raise_signal(left[0])
            finally:
                if left[1:]:
                    receive(left[1:])

        with (
            pytest.raises(SystemExit) as exc_info,
            sigterm_interrupts(),
            console.step("Build"),
        ):
            receive(signals)

        assert exc_info.value.code == 143
        assert re.fullmatch(rf"{MARKS.fail} Build  exit 143  {TIME}", _lines(err)[-1])

    def test_sys_exit_without_a_code_passes_the_step(self, err: io.StringIO) -> None:
        with pytest.raises(SystemExit), console.step("Build"):
            raise SystemExit

        assert re.fullmatch(rf"{MARKS.ok} Build  {TIME}", _lines(err)[-1])

    def test_command_name_is_dimmed_inside_a_step_only(self, err: io.StringIO) -> None:
        run("true", echo_cmd="outside")
        with console.step("Build"):
            run("true", echo_cmd="inside")

        assert f"{BOLD}outside" in _raw_line(err, f"{MARKS.ok} outside")
        assert f"{DIM}inside" in _raw_line(err, f"{MARKS.ok} inside")
        assert f"{BOLD}Build" in _raw_line(err, f"{MARKS.ok} Build")

    def test_a_nested_step_is_indented_under_the_step_around_it(self, err: io.StringIO) -> None:
        with console.step("outer"), console.step("inner"):
            pass

        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} outer"
        assert lines[1] == f"  {MARKS.start} inner"
        assert re.fullmatch(rf"  {MARKS.ok} inner  {TIME}", lines[2])
        assert re.fullmatch(rf"{MARKS.ok} outer  {TIME}", lines[3])

    def test_a_step_marked_warned_ends_with_a_warning_row(self, err: io.StringIO) -> None:
        with console.step("Build"):
            step_module.mark_step("warned")

        assert re.fullmatch(rf"{MARKS.warn} Build  {TIME}", _lines(err)[-1])

    def test_a_step_marked_skipped_ends_with_a_skipped_row_and_its_reason(
        self, err: io.StringIO
    ) -> None:
        with console.step("Build"):
            step_module.mark_step("skipped", "nothing to build")

        assert re.fullmatch(rf"{MARKS.skip} Build  nothing to build  {TIME}", _lines(err)[-1])

    def test_a_warning_inside_a_nested_step_warns_the_steps_around_it(
        self, err: io.StringIO
    ) -> None:
        with console.step("outer"), console.step("inner"):
            step_module.mark_step("warned")

        lines = _lines(err)
        assert re.fullmatch(rf"  {MARKS.warn} inner  {TIME}", lines[-2])
        assert re.fullmatch(rf"{MARKS.warn} outer  {TIME}", lines[-1])

    def test_a_failure_outranks_a_warning(self, err: io.StringIO) -> None:
        with pytest.raises(typer.Exit), console.step("Build"):
            step_module.mark_step("warned")
            raise typer.Exit(2)

        assert re.fullmatch(rf"{MARKS.fail} Build  exit 2  {TIME}", _lines(err)[-1])

    def test_the_step_ends_after_the_block(self, err: io.StringIO) -> None:
        with console.step("Build"):
            pass
        run("true", echo_cmd="after")

        assert f"{BOLD}after" in _raw_line(err, f"{MARKS.ok} after")


class TestStepCollapse:
    def test_pass_leaves_only_the_step_result_line_with_no_blank_line(
        self, live: list[str], err: io.StringIO
    ) -> None:
        with console.step("Build", collapse=True):
            run("echo one")
            run("echo two")

        assert live == ["spin", "stop"]
        lines = _lines(err)
        assert re.fullmatch(rf"{MARKS.ok} Build  {TIME}", lines[0])
        assert lines[1:] == []

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    @pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
    @pytest.mark.parametrize("moment", ["start", "stop"])
    def test_a_stop_as_the_window_starts_or_ends_leaves_the_cursor_shown(
        self,
        moment: str,
        number: signal.Signals,
        err: io.StringIO,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(console.err, "is_interactive", True)
        windows: list[Live] = []
        start, stop = Live.start, Live.stop

        def started(window: Live, refresh: bool = False) -> None:
            windows.append(window)
            start(window, refresh)
            if moment == "start":
                os.kill(os.getpid(), number)

        def stopped(_window: Live) -> None:
            # and the thread that ends the window is left before it writes
            os.kill(os.getpid(), number)

        monkeypatch.setattr(Live, "start", started)
        monkeypatch.setattr(Live, "stop", stopped)
        try:
            with (
                pytest.raises((KeyboardInterrupt, SystemExit)),
                sigterm_interrupts(),
                step_module.step("build", collapse=True),
            ):
                pass
            assert err.getvalue().rfind("\x1b[?25h") > err.getvalue().rfind("\x1b[?25l") >= 0
        finally:
            for window in windows:
                stop(window)

    def test_a_stop_caught_around_an_inner_step_keeps_the_cursor_hidden_until_the_outer_ends(
        self, err: io.StringIO, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(console.err, "is_interactive", True)

        with console.step("outer", collapse=True):
            with pytest.raises(KeyboardInterrupt), console.step("inner", collapse=True):
                raise KeyboardInterrupt
            assert "\x1b[?25l" in err.getvalue()
            assert "\x1b[?25h" not in err.getvalue()

        assert err.getvalue().count("\x1b[?25h") == 1

    def test_a_stream_swapped_in_while_the_window_is_open_gets_no_frames(
        self, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd
        monkeypatch.delenv("TTY_INTERACTIVE", raising=False)
        monkeypatch.delenv("TTY_COMPATIBLE", raising=False)
        monkeypatch.delenv("NO_COLOR", raising=False)
        monkeypatch.setenv("FORCE_COLOR", "1")
        monkeypatch.setenv("TERM", "xterm-256color")
        windows: list[Live] = []
        make_live = step_module._make_live

        def drawn_by_hand(frame: RenderableType) -> Live:
            window = make_live(frame)
            window.auto_refresh = False
            windows.append(window)
            return window

        monkeypatch.setattr(step_module, "_make_live", drawn_by_hand)
        terminal, captured = io.StringIO(), io.StringIO()
        monkeypatch.setattr(terminal, "isatty", lambda: True, raising=False)
        monkeypatch.setattr(sys, "stderr", terminal)
        monkeypatch.setattr(console, "err", console.Console(stderr=True, width=100))

        with console.step("build", collapse=True):
            windows[0].refresh()
            with monkeypatch.context() as patch:
                patch.setattr(sys, "stderr", captured)
                windows[0].refresh()
                console.err.print("said meanwhile")
            windows[0].refresh()

        assert captured.getvalue() == "said meanwhile\n"
        shown = terminal.getvalue()
        assert shown.count("\x1b[?25l") == shown.count("\x1b[?25h") == 1
        # the last frame is erased, then the result line stands in its place
        assert re.fullmatch(rf"{MARKS.ok} build  {TIME}\n", strip_ansi(shown.split("\x1b[2K")[-1]))

    def test_dry_run_prints_a_plain_step(self, live: list[str], err: io.StringIO) -> None:
        with console.step("Build", collapse=True, dry_run=True):
            run("exit 2", dry_run=True)

        assert live == []
        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} Build"
        assert lines[1] == f"{MARKS.cmd} exit 2"
        assert lines[2:] == []

    @pytest.mark.usefixtures("live")
    def test_dry_run_failure_still_prints_the_result_line(self, err: io.StringIO) -> None:
        with pytest.raises(typer.Exit), console.step("Build", dry_run=True):
            raise typer.Exit(3)

        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} Build"
        assert re.fullmatch(rf"{MARKS.fail} Build  exit 3  {TIME}", lines[1])

    @pytest.mark.usefixtures("live")
    def test_dry_run_keeps_a_skipped_result_line(self, err: io.StringIO) -> None:
        with console.step("Build", dry_run=True):
            step_module.mark_step("skipped", "up to date")

        assert _lines(err)[1].startswith(f"{MARKS.skip} Build  up to date")

    @pytest.mark.usefixtures("live")
    def test_failure_shows_passed_results_and_the_failing_output_under_the_gutter(
        self, err: io.StringIO
    ) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            run("echo one")
            run("echo boom; exit 2")

        gutter = f"  {MARKS.gutter} "
        lines = [line for line in _lines(err) if line]
        assert re.fullmatch(rf"{MARKS.fail} Build  exit 2  {TIME}", lines[0])
        assert re.fullmatch(rf"{gutter}{MARKS.ok} echo one  {TIME}", lines[1])
        assert lines[2:4] == [f"{gutter}{MARKS.cmd} echo boom; exit 2", f"{gutter}boom"]
        assert re.fullmatch(rf"{gutter}{MARKS.fail} echo boom; exit 2  exit 2  {TIME}", lines[4])
        assert len(lines) == 5

    @pytest.mark.usefixtures("live")
    def test_a_quiet_failure_that_is_checked_later_shows_as_one_that_raised(
        self, err: io.StringIO
    ) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            result = run("echo boom; exit 2", check=False, echo=False, capture_output=True)
            result.check_returncode()

        gutter = f"  {MARKS.gutter} "
        lines = [line for line in _lines(err) if line]
        assert lines[1:3] == [f"{gutter}{MARKS.cmd} echo boom; exit 2", f"{gutter}boom"]
        assert re.fullmatch(rf"{gutter}{MARKS.fail} echo boom; exit 2  exit 2  {TIME}", lines[3])
        assert len(lines) == 4

    @pytest.mark.usefixtures("live")
    @pytest.mark.parametrize(
        ("say", "mark"),
        [
            (console.echo, ""),
            (lambda message: console.info(message, stderr=False), f"{MARKS.start} "),
        ],
        ids=["echo", "info"],
    )
    def test_a_terminal_stdout_message_joins_the_step_output(
        self,
        say: Callable[[str], None],
        mark: str,
        monkeypatch: pytest.MonkeyPatch,
        err: io.StringIO,
        capfd: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(console.out, "_force_terminal", True)
        with pytest.raises(typer.Exit), console.step("Build", collapse=True):
            say("gate: fresh")
            raise typer.Exit(2)

        assert f"  {MARKS.gutter} {mark}gate: fresh" in _lines(err)
        assert capfd.readouterr().out == ""

    @pytest.mark.usefixtures("live")
    def test_echo_while_the_window_is_paused_prints_at_once(
        self, monkeypatch: pytest.MonkeyPatch, err: io.StringIO, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(console.out, "_force_terminal", True)
        with console.step("Build", collapse=True):
            step = step_module.current_step()
            assert step is not None
            window = step.window
            assert window is not None
            window.pause()
            console.echo("enter passphrase")
            window.resume()

        assert "enter passphrase" not in err.getvalue()
        assert capfd.readouterr().out == "enter passphrase\n"

    @pytest.mark.usefixtures("live")
    def test_echo_to_a_piped_stdout_stays_on_stdout(
        self, monkeypatch: pytest.MonkeyPatch, err: io.StringIO, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(console.out, "_force_terminal", False)
        with console.step("Build", collapse=True):
            console.echo("42")

        assert "42" not in err.getvalue()
        assert capfd.readouterr().out == "42\n"

    @pytest.mark.usefixtures("live")
    def test_warning_to_a_terminal_stdout_prints_above_the_live_area(
        self, monkeypatch: pytest.MonkeyPatch, err: io.StringIO, capfd: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(console.out, "_force_terminal", True)
        with console.step("Build", collapse=True):
            console.warning("disk almost full", stderr=False)

        assert f"{MARKS.warn} disk almost full" in _lines(err)
        assert capfd.readouterr().out == ""

    @pytest.mark.usefixtures("live")
    def test_window_shows_the_step_and_its_latest_output(self) -> None:
        with console.step("Build", collapse=True):
            run("echo hello")
            frame = _FakeLive.last.frame
            buf = io.StringIO()
            console.Console(file=buf, width=80, color_system=None).print(frame)

        assert "Build" in buf.getvalue()
        assert "echo hello" in buf.getvalue()

    @pytest.mark.usefixtures("live")
    def test_captured_output_of_a_failing_command_shows_under_the_gutter(
        self, err: io.StringIO
    ) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            run("echo boom; exit 2", stream=False, capture_output=True)

        assert f"  {MARKS.gutter} boom" in _lines(err)

    @pytest.mark.usefixtures("live")
    def test_long_folded_step_name_is_cut_to_keep_the_exit_code_and_time(
        self, err: io.StringIO
    ) -> None:
        name = "x" * 200
        with (
            pytest.raises(RunError),
            console.step("outer", collapse=True),
            console.step(name, collapse=True),
        ):
            run("exit 2")

        result = next(line for line in _lines(err) if MARKS.ellipsis in line)
        assert re.search(rf"  exit 2  {TIME}$", result)
        assert name not in result

    @pytest.mark.usefixtures("live")
    def test_quiet_commands_leave_no_trace(self, err: io.StringIO) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            run("echo probe", echo=False)
            run("exit 2")

        assert "probe" not in strip_ansi(err.getvalue())

    @pytest.mark.usefixtures("live")
    def test_redacted_output_stays_out_of_the_window(self, err: io.StringIO) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            run("echo SECRET-123; exit 2", redact=True)

        assert "SECRET-123" not in err.getvalue()

    @pytest.mark.usefixtures("live")
    def test_quiet_failing_command_is_still_named(self, err: io.StringIO) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            run("echo boom; exit 2", echo=False)

        lines = [line for line in _lines(err) if line]
        assert lines[1:3] == [
            f"  {MARKS.gutter} {MARKS.cmd} echo boom; exit 2",
            f"  {MARKS.gutter} boom",
        ]

    def test_interactive_command_pauses_the_window_and_prints_above_it(
        self, live: list[str], err: io.StringIO
    ) -> None:
        with console.step("Build", collapse=True):
            run("echo one")
            run("true", interactive=True)

        assert live == ["spin", "stop", "spin", "stop"]
        lines = [line for line in _lines(err) if line]
        assert lines[0] == f"{MARKS.cmd} true"
        assert re.fullmatch(rf"{MARKS.ok} true  {TIME}", lines[1])
        assert re.fullmatch(rf"{MARKS.ok} Build  {TIME}", lines[2])
        assert f"{DIM}true" in _raw_line(err, f"{MARKS.ok} true")

    @pytest.mark.usefixtures("live")
    def test_failing_interactive_command_is_kept_in_the_failure_record(
        self, err: io.StringIO
    ) -> None:
        with pytest.raises(RunError), console.step("Build", collapse=True):
            run("exit 2", interactive=True)

        gutter = f"  {MARKS.gutter} "
        lines = [line for line in _lines(err) if line]
        assert re.fullmatch(rf"{MARKS.fail} Build  exit 2  {TIME}", lines[2])
        assert lines[3] == f"{gutter}{MARKS.cmd} exit 2"
        assert re.fullmatch(rf"{gutter}{MARKS.fail} exit 2  exit 2  {TIME}", lines[4])

    def test_inner_step_folds_into_the_outer_window(
        self, live: list[str], err: io.StringIO
    ) -> None:
        with pytest.raises(RunError), console.step("outer", collapse=True):
            with console.step("inner", collapse=True):
                run("true")
            run("exit 2")

        assert live == ["spin", "stop"]
        lines = [line for line in _lines(err) if line]
        assert lines[1] == f"  {MARKS.gutter} {MARKS.start} inner"
        assert re.fullmatch(rf"  {MARKS.gutter} {MARKS.ok} true  {TIME}", lines[2])
        assert re.fullmatch(rf"  {MARKS.gutter} {MARKS.ok} inner  {TIME}", lines[3])

    def test_without_an_interactive_terminal_prints_as_without_collapse(
        self, err: io.StringIO
    ) -> None:
        with console.step("Build", collapse=True):
            run("true")

        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} Build"
        assert lines[1] == f"{MARKS.cmd} true"


class TestStepGitHubActions:
    @pytest.fixture
    def gha(self, monkeypatch: pytest.MonkeyPatch, err: io.StringIO) -> io.StringIO:
        monkeypatch.setattr(bake_settings, "github_actions", True)
        return err

    def test_nested_bake_opens_no_group_inside_the_outer_bake_group(
        self, monkeypatch: pytest.MonkeyPatch, gha: io.StringIO
    ) -> None:
        monkeypatch.setattr(bake_settings, "bake_nested", True)
        with console.step("outer"):
            pass

        lines = [line for line in _lines(gha) if line]
        assert lines[0] == f"{MARKS.start} outer"
        assert not any(line.startswith("::") for line in lines)

    def test_outermost_step_is_a_group_with_its_result_after_it(self, gha: io.StringIO) -> None:
        with console.step("outer"), console.step("inner"):
            pass

        lines = [line for line in _lines(gha) if line]
        assert lines[0] == "::group::outer"
        assert lines[1] == f"  {MARKS.start} inner"
        assert re.fullmatch(rf"  {MARKS.ok} inner  {TIME}", lines[2])
        assert lines[3] == "::endgroup::"
        assert re.fullmatch(rf"{MARKS.ok} outer  {TIME}", lines[4])

    def test_dry_run_step_that_passes_closes_its_group_without_a_result_line(
        self, gha: io.StringIO
    ) -> None:
        with console.step("Build", dry_run=True):
            run("true", dry_run=True)

        assert [line for line in _lines(gha) if line] == [
            "::group::Build",
            f"{MARKS.cmd} true",
            "::endgroup::",
        ]

    def test_script_inside_a_step_does_not_open_a_nested_group(self, gha: io.StringIO) -> None:
        with console.step("outer"):
            console.script_block("deploy", "echo hi")

        assert [line for line in _lines(gha) if line.startswith("::")] == [
            "::group::outer",
            "::endgroup::",
        ]

    @pytest.mark.parametrize("nested", [True, False])
    def test_a_name_from_outside_starts_no_command(
        self, monkeypatch: pytest.MonkeyPatch, gha: io.StringIO, nested: bool
    ) -> None:
        monkeypatch.setattr(bake_settings, "bake_nested", nested)
        with console.step("a\n::error::x"):
            pass

        live = [line for line in _lines(gha) if line.lstrip().startswith("::")]
        assert live == ([] if nested else ["::group::a%0A::error::x", "::endgroup::"])

    @pytest.mark.usefixtures("gha")
    def test_a_message_folded_into_a_step_is_defused_and_echo_is_not(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(console.err, "stderr", True)
        window = step_module.Window(None, 0, threading.Lock())
        with step_module._entered(OpenStep(window), lambda _code, _row: None):
            console.success("a\n::error::x")
            console.echo("::notice::y", stderr=True)

        record = [strip_ansi(line) for line in window.record]
        assert record == [f"{MARKS.ok} a", f"{MARKS.gutter} ::error::x", "::notice::y"]


class TestCtxStep:
    def test_an_open_step_shows_no_result_line_for_a_command_that_passed(
        self, err: io.StringIO
    ) -> None:
        with context().step("Build"):
            run("true")

        lines = _lines(err)
        assert lines[:2] == [f"{MARKS.start} Build", f"{MARKS.cmd} true"]
        # the step's row says it passed
        assert re.fullmatch(rf"{MARKS.ok} Build  {TIME}", lines[2])
        assert lines[3:] == []

    def test_an_open_step_keeps_the_result_line_of_a_command_that_failed(
        self, err: io.StringIO
    ) -> None:
        with pytest.raises(RunError), context().step("Build"):
            run("exit 3")

        assert any(
            re.fullmatch(rf"{MARKS.fail} exit 3  exit 3  {TIME}", line) for line in _lines(err)
        )

    @pytest.mark.parametrize("verbosity", [1, 3])
    def test_log_verbosity_leaves_the_result_line_of_a_passing_command_quiet(
        self, verbosity: int, err: io.StringIO
    ) -> None:
        with context(verbosity=verbosity).step("Build"):
            run("true")

        lines = _lines(err)
        assert lines[1] == f"{MARKS.cmd} true"
        assert re.fullmatch(rf"{MARKS.ok} Build  {TIME}", lines[2])

    def test_dry_run_prints_the_step_and_the_command_lines(
        self, live: list[str], err: io.StringIO
    ) -> None:
        ctx = context(dry_run=True)

        with ctx.step("Build", collapse=True):
            ctx.run("exit 2")

        assert live == []
        lines = _lines(err)
        assert lines[0] == f"{MARKS.start} Build"
        assert lines[1] == f"{MARKS.cmd} exit 2"
        assert lines[2:] == []


class TestWindow:
    def test_a_window_without_a_live_area_ignores_pause_resume_and_widen(
        self, err: io.StringIO
    ) -> None:
        window = step_module.Window(None, 0, threading.Lock())

        window.pause()
        window.wrote("kept")
        window.widen(40)
        window.resume()

        assert window.record == ["kept"]
        assert err.getvalue() == ""

    def test_a_plain_window_is_never_interrupted(self) -> None:
        window = step_module.Window(None, 0, threading.Lock())

        assert window.interrupted is False
