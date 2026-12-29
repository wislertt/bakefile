import errno
import importlib
import os
import signal
import sys
import threading
from collections.abc import Callable
from unittest.mock import patch

import pytest

from bake._typer_compat import Abort, ClickException, Exit
from bake.cli.common.exception_handler import typer_exception_handler
from bake.ui import run
from bake.utils._sigterm import SigtermInterrupt, sigterm_interrupts


def _mock_exit_with_system_exit(code: int = 0) -> None:
    raise SystemExit(code)


class TestTyperExceptionHandlerExceptions:
    @pytest.mark.parametrize(
        ("exc", "expected_code"),
        [
            (EOFError(), 1),
            (KeyboardInterrupt(), 130),
            (Abort(), 1),
            (OSError(errno.EPIPE, "EPIPE"), 1),
        ],
    )
    @patch(
        "bake.cli.common.exception_handler.sys.exit",
        side_effect=_mock_exit_with_system_exit,
    )
    def test_standalone_mode_exits(self, mock_exit, exc, expected_code):
        with (
            pytest.raises(SystemExit),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
        ):
            raise exc
        mock_exit.assert_called_with(expected_code)


class TestTyperExceptionHandlerClickException:
    def test_non_standalone_reraises(self):
        with (
            pytest.raises(ClickException, match="Test error"),
            typer_exception_handler(standalone_mode=False, rich_markup_mode=None),
        ):
            raise ClickException("Test error")

    @pytest.mark.parametrize(
        ("has_rich", "markup_mode"),
        [(False, None), (True, None), (True, "rich")],
    )
    @patch(
        "bake.cli.common.exception_handler.sys.exit",
        side_effect=_mock_exit_with_system_exit,
    )
    def test_standalone_mode_exits_with_code(self, mock_exit, has_rich, markup_mode):
        exc = ClickException("Test error")
        with (
            patch("bake.cli.common.exception_handler.HAS_RICH", has_rich),
            pytest.raises(SystemExit),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=markup_mode),
        ):
            raise exc
        mock_exit.assert_called_with(exc.exit_code)


class TestTyperExceptionHandlerExit:
    @patch(
        "bake.cli.common.exception_handler.sys.exit",
        side_effect=_mock_exit_with_system_exit,
    )
    def test_standalone_exits_with_code(self, mock_exit):
        with (
            pytest.raises(SystemExit),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
        ):
            raise Exit(42)
        mock_exit.assert_called_with(42)

    def test_non_standalone_reraises(self):
        with (
            pytest.raises(Exit) as exc_info,
            typer_exception_handler(standalone_mode=False, rich_markup_mode=None),
        ):
            raise Exit(42)
        assert exc_info.value.exit_code == 42


class TestTyperExceptionHandlerAbort:
    def test_non_standalone_reraises(self):
        with (
            pytest.raises(Abort),
            typer_exception_handler(standalone_mode=False, rich_markup_mode=None),
        ):
            raise Abort()

    @patch(
        "bake.cli.common.exception_handler.sys.exit",
        side_effect=_mock_exit_with_system_exit,
    )
    @pytest.mark.parametrize(("has_rich", "markup_mode"), [(False, None), (True, "rich")])
    def test_standalone_exits(self, _mock_exit, has_rich, markup_mode, capsys):
        with (
            patch("bake.cli.common.exception_handler.HAS_RICH", has_rich),
            pytest.raises(SystemExit),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=markup_mode),
        ):
            raise Abort()
        if not has_rich or markup_mode is None:
            assert "Aborted!" in capsys.readouterr().err


class TestTyperExceptionHandlerOSError:
    def test_non_epipe_reraises(self):
        with (
            pytest.raises(OSError, match="File not found"),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
        ):
            raise OSError(errno.ENOENT, "File not found")

    @patch(
        "bake.cli.common.exception_handler.sys.exit",
        side_effect=_mock_exit_with_system_exit,
    )
    def test_epipe_exits_with_code_1(self, mock_exit):
        with (
            pytest.raises(SystemExit),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
        ):
            raise OSError(errno.EPIPE, "Broken pipe")
        mock_exit.assert_called_with(1)


class TestTyperExceptionHandlerNormalExecution:
    @pytest.mark.parametrize("standalone", [True, False])
    def test_normal_execution(self, standalone):
        result = []
        with typer_exception_handler(standalone_mode=standalone, rich_markup_mode=None):
            result.append("success")
        assert result == ["success"]


class TestTyperExceptionHandlerMarkupModes:
    @pytest.mark.parametrize("markup_mode", ["rich", "markdown", None])
    @patch(
        "bake.cli.common.exception_handler.sys.exit",
        side_effect=_mock_exit_with_system_exit,
    )
    def test_markup_modes_with_rich(self, _mock_exit, markup_mode):
        with (
            patch("bake.cli.common.exception_handler.HAS_RICH", True),
            patch("typer.rich_utils.rich_format_error") as mock_rich,
        ):
            exc = ClickException("Test error")
            with (
                pytest.raises(SystemExit),
                typer_exception_handler(standalone_mode=True, rich_markup_mode=markup_mode),
            ):
                raise exc
            if markup_mode is not None:
                mock_rich.assert_called_once_with(exc)


def _receive_sigterm(*_args: object) -> None:
    handler = signal.getsignal(signal.SIGTERM)
    assert callable(handler)
    handler(signal.SIGTERM, None)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
class TestSigterm:
    @pytest.mark.parametrize("cli", ["bake", "bakefile"])
    def test_each_cli_exits_143_and_restores_the_handler(
        self, cli: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli_main = importlib.import_module(f"bake.cli.{cli}.main")
        monkeypatch.setattr(cli_main, "load_bakefile_object", _receive_sigterm)
        before = signal.getsignal(signal.SIGTERM)

        with pytest.raises(SystemExit) as exc_info:
            cli_main.main()

        assert exc_info.value.code == 143
        assert signal.getsignal(signal.SIGTERM) is before

    def test_exits_143_after_typer_turned_the_interrupt_into_130(self) -> None:
        with (
            pytest.raises(SystemExit) as exc_info,
            sigterm_interrupts(),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
        ):
            _receive_sigterm()

        assert exc_info.value.code == 143

    def test_a_second_sigterm_is_ignored(self) -> None:
        with pytest.raises(SystemExit), sigterm_interrupts():
            with pytest.raises(SigtermInterrupt):
                _receive_sigterm()
            _receive_sigterm()

    def test_ctrl_c_still_exits_130(self) -> None:
        with (
            pytest.raises(SystemExit) as exc_info,
            sigterm_interrupts(),
            typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
        ):
            raise KeyboardInterrupt

        assert exc_info.value.code == 130

    @pytest.mark.parametrize("current", [signal.SIG_IGN, None], ids=["ignored", "not python's"])
    def test_a_sigterm_bake_must_not_touch_keeps_its_handler(
        self, current: signal.Handlers | None
    ) -> None:
        with (
            patch("bake.utils._sigterm.signal.getsignal", return_value=current),
            patch("bake.utils._sigterm.signal.signal") as install,
            sigterm_interrupts(),
        ):
            pass

        install.assert_not_called()

    def test_a_forked_child_gets_the_handler_from_before_bake(self) -> None:
        received: list[int] = []
        before = signal.signal(signal.SIGTERM, lambda signum, _frame: received.append(signum))
        try:
            with sigterm_interrupts(), patch("os.getpid", return_value=os.getpid() + 1):
                signal.raise_signal(signal.SIGTERM)
                signal.raise_signal(signal.SIGTERM)
        finally:
            signal.signal(signal.SIGTERM, before)

        assert received == [signal.SIGTERM, signal.SIGTERM]

    def test_off_the_main_thread_no_handler_is_installed(self) -> None:
        before = signal.getsignal(signal.SIGTERM)
        inside: list[object] = []

        def enter() -> None:
            with sigterm_interrupts():
                inside.append(signal.getsignal(signal.SIGTERM))

        thread = threading.Thread(target=enter)
        thread.start()
        thread.join()

        assert inside == [before]


# the thread starts now, its command at the call. True: it ended by itself. False: it was stopped
def _command_of_a_thread(*, interactive: bool = False) -> Callable[[], bool]:
    ended: list[bool] = []
    go_on = threading.Event()

    def work() -> None:
        go_on.wait()
        try:
            run("exit 0", echo=False, interactive=interactive)
        except KeyboardInterrupt:
            ended.append(False)
        else:
            ended.append(True)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()

    def finish() -> bool:
        go_on.set()
        thread.join()
        return ended[0]

    return finish


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.usefixtures("default_sigint")
class TestThreadsAfterTheEnd:
    @pytest.mark.parametrize("sigterm", [signal.SIG_DFL, signal.SIG_IGN], ids=["dies", "ignored"])
    @pytest.mark.parametrize(
        ("error", "goes_on"),
        # 130 can also be the code of a command that failed
        [(KeyboardInterrupt(), False), (Exit(130), True), (ValueError(), True)],
        ids=["ctrl-c", "code 130", "another error"],
    )
    def test_only_a_ctrl_c_stops_a_command_that_a_left_thread_starts_later(
        self, sigterm: signal.Handlers, error: Exception, goes_on: bool
    ) -> None:
        before = signal.signal(signal.SIGTERM, sigterm)
        try:
            with (
                pytest.raises((SystemExit, ValueError)),
                sigterm_interrupts(),
                typer_exception_handler(standalone_mode=True, rich_markup_mode=None),
            ):
                run_left = _command_of_a_thread()
                raise error
        finally:
            signal.signal(signal.SIGTERM, before)

        assert run_left() is goes_on

    def test_the_next_bake_command_of_the_process_runs_its_threads_commands(self) -> None:
        with pytest.raises(KeyboardInterrupt), sigterm_interrupts():
            run_left = _command_of_a_thread()
            raise KeyboardInterrupt

        with sigterm_interrupts():
            assert run_left()

    def test_an_interactive_command_outlives_a_ctrl_c_and_not_a_sigterm(self) -> None:
        with pytest.raises(KeyboardInterrupt), sigterm_interrupts():
            run_left = _command_of_a_thread(interactive=True)
            raise KeyboardInterrupt
        assert run_left()

        with pytest.raises(SystemExit), sigterm_interrupts():
            run_left = _command_of_a_thread(interactive=True)
            _receive_sigterm()
        assert not run_left()

    def test_a_sigterm_stops_the_threads_there_are_and_not_a_later_one(self) -> None:
        has_ended: list[bool] = []
        run_older = _command_of_a_thread()
        with pytest.raises(SystemExit), sigterm_interrupts():
            try:
                _receive_sigterm()
            finally:
                has_ended += [run_older(), _command_of_a_thread()()]

        assert has_ended == [False, True]
