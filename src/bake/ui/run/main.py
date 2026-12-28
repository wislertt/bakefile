import contextlib
import logging
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
from collections.abc import Callable, Collection, Generator, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Literal, NotRequired, Self, TypeVar, overload

import typer
from rich.live import Live
from typing_extensions import TypedDict, Unpack

from bake.ui import console
from bake.ui.look import MARKS, print_lines
from bake.ui.run.display import (
    MAX_LIVE_WIDTH,
    BatchDisplay,
    Entry,
    EntryEnded,
    EntryStarted,
    EntryWrote,
    LiveFrame,
)
from bake.ui.run.splitter import OutputSplitter, _process_is_exiting
from bake.ui.run.step import COLLAPSE_LINES, _make_live, current_step, fit_result
from bake.utils._sigterm import InterruptOnce, SigtermInterrupt, current_sigterm_handler
from bake.utils.settings import ENV__BAKE_NESTED, INTERNAL_ENV_PREFIX, bake_settings


class CapturedProcess(subprocess.CompletedProcess[str]):
    def __init__(
        self, args: Any, returncode: int, output: tuple[str, str], raw: tuple[bytes, bytes]
    ) -> None:
        super().__init__(args, returncode, *output)
        self.stdout_bytes, self.stderr_bytes = raw


class _FailedRun(typer.Exit):
    def __init__(self, returncode: int, captured: CapturedProcess | None = None) -> None:
        super().__init__(returncode)
        self.returncode = returncode
        self.stdout = captured.stdout if captured else None
        self.stderr = captured.stderr if captured else None
        self.stdout_bytes = captured.stdout_bytes if captured else None
        self.stderr_bytes = captured.stderr_bytes if captured else None


# CompletedProcess is invariant in T, so this is a str|None union, not [str | None].
StrOrNoneCompletedProcess = subprocess.CompletedProcess[str] | subprocess.CompletedProcess[None]

# Import pty on Unix systems for color-preserving PTY support
if sys.platform != "win32":
    import pty

logger = logging.getLogger(__name__)

# Lock for subprocess.Popen calls - subprocess is not thread-safe by design
# See: https://bugs.python.org/issue2320, https://bugs.python.org/issue12739
_subprocess_create_lock = threading.Lock()


@dataclass(frozen=True, slots=True)
class StreamSetup:
    proc: subprocess.Popen
    splitter: OutputSplitter
    threads: list
    master_fds: tuple[int, ...] = ()
    slave_fds: tuple[int, ...] = ()


def _parse_shebang(script: str) -> str | None:
    """Parse shebang line, return interpreter path or None."""
    lines = script.strip().splitlines()
    if not lines or not lines[0].startswith("#!"):
        return None

    shebang = lines[0][2:].strip()

    # Handle /usr/bin/env XXX
    if shebang.startswith("/usr/bin/env "):
        interpreter = shebang.split()[1]  # Get "python3" from "/usr/bin/env python3"
        return _resolve_interpreter(interpreter)

    # Direct path like /usr/bin/python3
    return shebang


def _resolve_interpreter(interpreter: str) -> str | None:
    """Resolve interpreter path, handling cross-platform differences."""
    # If it's an absolute path, use as-is
    if os.path.isabs(interpreter):
        return interpreter if os.path.exists(interpreter) else None

    # Search in PATH
    return shutil.which(interpreter)


CmdType = str | list[str] | tuple[str, ...]


class PopenKwargs(TypedDict):
    # subprocess.Popen params forwarded by run(); drift-guarded by
    # tests/unit/bake/ui/run/test_run.py, which owns the exclusion set.
    bufsize: NotRequired[int]
    executable: NotRequired[str | os.PathLike[str]]
    stdin: NotRequired[int | IO[Any] | None]
    preexec_fn: NotRequired[Callable[[], Any]]
    close_fds: NotRequired[bool]
    startupinfo: NotRequired[Any]
    creationflags: NotRequired[int]
    restore_signals: NotRequired[bool]
    pass_fds: NotRequired[Collection[int]]
    user: NotRequired[str | int | None]
    group: NotRequired[str | int | None]
    extra_groups: NotRequired[Iterable[str | int] | None]
    umask: NotRequired[int]
    pipesize: NotRequired[int]


# Stdlib decode error handlers only; custom codecs.register_error names are out of scope
DecodeErrors = Literal[
    "strict",
    "ignore",
    "replace",
    "backslashreplace",
    "surrogateescape",
    "surrogatepass",
]

#: Env override for ``run()``-family calls: ``None`` removes the var from the
#: merged env entirely — the only way to hide bake's defaults (e.g.
#: ``FORCE_COLOR``) from presence-based CLIs.
SubprocessEnv = Mapping[str, str | None]


class _CoreRunKwargs(TypedDict, total=False):
    # Options common to run(), run_script(), and run_uv(); defaults live on
    # each implementation, not here.
    check: bool
    cwd: Path | str | None
    stream: bool | None
    collapse: bool
    clean_capture_output: bool
    color: bool
    echo: bool
    keep_temp_file: bool
    env: SubprocessEnv | None
    timeout: float | None
    drain_timeout: float | None
    decode_errors: DecodeErrors
    redact: bool


class RunKwargs(PopenKwargs, _CoreRunKwargs, total=False):
    # Keyword surface of run() overloads in bake.ui.run.main and
    # bake.cli.common.context.Context; keeps the typed contract in one place.
    shell: bool | None
    echo_cmd: str | None
    dry_run: bool | None
    interactive: bool
    input: str | bytes | None
    _encoding: str | None


class RunScriptKwargs(PopenKwargs, _CoreRunKwargs, total=False):
    # Keyword surface of run_script(); dry_run is a plain bool here (no
    # inherit-from-context None sentinel like run()).
    dry_run: bool


class RunUvKwargs(PopenKwargs, _CoreRunKwargs, total=False):
    # Keyword surface of run_uv(); shell and echo_cmd are owned by the
    # implementation (uv is always run directly).
    dry_run: bool
    _encoding: str | None


@contextlib.contextmanager
def _temp_script(cmd: str, *, keep_temp_file: bool = False) -> Generator[list[str]]:
    """Write a multi-line or shebang script to a temp file and yield the argv that runs it.

    On Windows: Parse shebang and use interpreter explicitly, or use sh.exe.
    On Unix: Make file executable and run directly (kernel handles shebang).

    Notes
    -----
    Cross-platform UTF-8 support: On Windows, console encoding defaults to cp1252.
    For scripts that output UTF-8 characters (non-ASCII, emoji, etc.), users should
    pass appropriate environment variables:

    - Python: env={"PYTHONIOENCODING": "utf-8"}
    - Node.js: env={"NODE_OPTIONS": "--input-type=module"} or similar
    - Other interpreters: consult their documentation for UTF-8 environment variables
    """
    if sys.platform == "win32":
        sh_path = shutil.which("sh.exe")
        if not sh_path:
            raise RuntimeError(
                "sh.exe not found. Please install Git for Windows to use shell "
                "commands on Windows. See https://git-scm.com/download/win"
            )
    else:
        sh_path = None

    fd, path = tempfile.mkstemp(suffix=".sh")

    try:
        os.write(fd, cmd.encode("utf-8"))
        os.close(fd)

        interpreter = _parse_shebang(cmd)

        if sys.platform == "win32":
            # Windows: Parse shebang and use interpreter explicitly
            assert sh_path is not None
            yield [interpreter, path] if interpreter else [sh_path, path]
        else:
            # Unix: Make file executable and run directly (kernel handles shebang)
            os.chmod(path, 0o700)  # rwx------ (owner only, more secure)
            yield [path]
    finally:
        if keep_temp_file:
            logger.debug(f"Temp file kept for debugging: {path}")
        elif os.path.exists(path):
            os.unlink(path)


@overload
def run(
    cmd: CmdType,
    *,
    capture_output: Literal[True],
    **kwargs: Unpack[RunKwargs],
) -> CapturedProcess: ...


@overload
def run(
    cmd: CmdType,
    *,
    capture_output: Literal[False] = False,
    **kwargs: Unpack[RunKwargs],
) -> subprocess.CompletedProcess[None]: ...


def run(
    cmd: CmdType,
    *,
    capture_output: bool = False,
    check: bool = True,
    cwd: Path | str | None = None,
    stream: bool | None = None,
    collapse: bool = False,
    clean_capture_output: bool = True,
    color: bool = True,
    shell: bool | None = None,
    echo: bool = True,
    echo_cmd: str | None = None,
    dry_run: bool | None = False,
    keep_temp_file: bool = False,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    redact: bool = False,
    interactive: bool = False,
    input: str | bytes | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    """Run a command with optional streaming and output capture.

    Parameters
    ----------
    cmd : str | list[str] | tuple[str, ...]
        Command as string, list, or tuple of strings.
        String commands automatically use shell=True for shell features
        (pipes, wildcards, chaining). List/tuple commands use shell=False
        for safer direct execution.
    capture_output : bool
        Return the exact output, by default False: ``result.stdout`` and
        ``result.stderr`` as text, ``result.stdout_bytes`` and
        ``result.stderr_bytes`` undecoded. The command writes to plain pipes,
        so a tool may drop its colour and progress bar.
    check : bool
        Raise typer.Exit on non-zero exit code, by default True.
    cwd : Path | str | None, optional
        Working directory, by default None.
    stream : bool | None, optional
        Show the output live. Default is None: shown, unless captured. Pass
        True beside ``capture_output=True`` to see it too; the captured output
        is the same either way. ``redact=True`` keeps a capture quiet.
    collapse : bool
        Not with ``stream=False``, nor with ``capture_output=True`` unless
        ``stream=True`` is passed too. On an interactive terminal, show the last 8
        output lines (stdout and stderr in written order) under a spinner
        while the command runs. A pass leaves only the result line; a failure
        leaves the result line and the full output under a gutter, also with
        ``echo=False``, which draws no window. Elsewhere it streams as
        ``collapse=False`` does.
        Default is False.
    clean_capture_output : bool
        No effect: captured output is always exact.
    color : bool
        Best-effort color control for the child process (precedent: Zig's
        ``std.Build.Step.Run.color``). True (default) forces color on via
        ``FORCE_COLOR``/``CLICOLOR_FORCE`` so piped children stay colorful,
        unless ``NO_COLOR`` is non-empty (inherited or caller-supplied); it
        never does so for ``capture_output=True``.
        False = best-effort "no ANSI from this child": skips the injection,
        *removes* the force vars (inherited ones included — empty string
        still colors presence-based CLIs), and sets ``NO_COLOR=1``. Not a
        guarantee — CLIs disagree on color signals, and per-CLI flags
        (``--color never`` etc.) stay the caller's job. The ``env``
        override wins over this flag, so ``env={"FORCE_COLOR": "1"}`` can
        re-enable color even with ``color=False``.
    shell : bool | None, optional
        Whether to use shell for command execution, by default None.
        When None (default), auto-detected from command type:
        str → True, list/tuple → False.
        **Security Warning:** Shell=True can be vulnerable to injection
        with untrusted input. Only use with trusted commands.
    echo : bool
        Show the command as a one-entry sequential batch: the command line
        (or a spinner on an interactive terminal) and a pass/fail result line.
        Default is True. False prints nothing but a ``check=True`` failure.
    echo_cmd : str | None, optional
        Override the command string displayed in logs and console output.
        The actual command is still executed, but this string is shown instead.
        Useful for hiding complex binary paths or secrets in commands.
        With ``redact=True`` this also replaces the automatic ``<redacted>``
        in the console and DEBUG logs: the caller vouches it is secret-free.
        Default is None (show actual command).
    dry_run : bool
        Display command without executing (dry-run mode).
        Default is False. Does NOT auto-echo; combine with echo=True
        to preview commands.
    keep_temp_file : bool
        Keep temporary script files for debugging instead of deleting them.
        Only applies when temp files are created (multi-line scripts on Windows
        or scripts with shebang). Default is False. Logs temp file path when True.
    env : Mapping[str, str | None] | None, optional
        Environment variables for the subprocess. Merged with system environment
        to preserve critical variables like SYSTEMROOT on Windows. User-provided
        variables override defaults. A ``None`` value removes the variable from
        the merged env entirely (winning over bake's own ``setdefault``s), which
        is the only way to hide a variable from presence-based CLIs. Default is
        None (use system environment).
    redact : bool
        Keep secret values out of logs and console output. When True: the
        command line and DEBUG entries show ``<redacted>`` instead of the
        argv, captured output is never shown, and no error holds the
        command or its output. Output streamed without a capture is still
        shown. Default is False. Captured output goes into no log either way.
    interactive : bool
        Run the command on bake's own terminal: same session and foreground
        process group, stdin, stdout and stderr inherited, no pty and no
        pipes, so ``sudo``, ``ssh``, ``gpg`` or ``git`` can prompt through
        ``/dev/tty``. Prints the command line before and the result line after,
        with no spinner. Ctrl-C reaches the command; bake waits for it and
        raises ``KeyboardInterrupt``; a command exiting 130 raises it too.
        Inside a collapsing step the step's window pauses while it runs.
        Raises ``ValueError`` with ``capture_output=True``, ``stream=False``,
        ``collapse=True`` or ``redact=True``, since bake never sees the
        output. Default is False.
    input : str | bytes | None, optional
        Text (sent in ``_encoding``, UTF-8 by default) or bytes for the
        command's stdin. bake never prints or logs it, so a secret goes here and
        not in ``cmd``. Raises ``ValueError`` together with ``stdin`` or
        ``interactive=True``. Default is None (stdin is inherited).
    timeout : float | None, optional
        Maximum time in seconds to wait for the command to complete.
        If the command exceeds this time, it will be killed and
        subprocess.TimeoutExpired will be raised. Default is None (no timeout).
    drain_timeout : float | None, optional
        Maximum time in seconds to keep draining the PTY after the main
        process exits, waiting for grandchildren holding the terminal to
        finish writing (subprocess pipes wait for EOF unconditionally).
        Output written past the cap is dropped. None waits for EOF forever.
        Only applies to output shown through a PTY, never to a capture.
        Default is 10.0.
    decode_errors : optional
        Decode error handler for captured output, by default "replace"
        (invalid bytes become U+FFFD). Pass "surrogateescape" to preserve
        invalid bytes: ``result.stdout.encode("utf-8", "surrogateescape")``
        then round-trips the raw bytes. One of "strict", "ignore",
        "replace", "backslashreplace", "surrogateescape", "surrogatepass".
    **kwargs
        Additional arguments passed to subprocess.

    Returns
    -------
    CapturedProcess | subprocess.CompletedProcess[None]
        With ``capture_output=True`` a CompletedProcess with stdout/stderr as
        strings, and as bytes in stdout_bytes/stderr_bytes. Otherwise both are None.

    Raises
    ------
    typer.Exit
        When check=True and command returns non-zero exit code. A quiet
        capture shows its last 50 lines; the error holds all of it.
    subprocess.TimeoutExpired
        When timeout is exceeded, with the text captured so far.

    Examples
    --------
    >>> run("echo hello")                     # Shows and runs command
    >>> run("echo hello", echo=False)         # Silent execution
    >>> run("echo hello", dry_run=True)       # Silent dry-run
    >>> run("echo hello", echo=True, dry_run=True)  # Show but don't run
    >>> run("ls *.py | wc -l")                # Pipes and wildcards
    >>> run(["echo", "hello"])                # List for direct execution
    >>> run("/path/to/binary arg", echo_cmd="binary arg")  # Override display
    >>> run("slow-command", timeout=30)       # Timeout after 30 seconds
    """
    # its one job was to clean a capture, which is always exact now
    _ = clean_capture_output
    _validate_input(input, interactive=interactive, has_stdin="stdin" in kwargs)
    stream, collapse = _what_to_show(
        stream,
        capture_output=capture_output,
        collapse=collapse,
        interactive=interactive,
        redact=redact,
    )
    shell = _detect_shell(cmd=cmd, shell=shell)
    cmd_str = _format_cmd_str(cmd=cmd)
    # a caller-provided echo_cmd wins over the redact mask: the caller vouches it is secret-free
    cmd_str_for_display = echo_cmd if echo_cmd is not None else _redacted_cmd(cmd_str, redact)

    if dry_run:
        if echo:
            console.cmd(cmd_str_for_display)
        return _dry_run_result(
            cmd=cmd, capture_output=capture_output, cwd=cwd, cmd_str_for_display=cmd_str_for_display
        )

    logger.debug(f"[run] {cmd_str_for_display}", extra={"cwd": cwd})
    input_bytes = input.encode(_encoding or "utf-8") if isinstance(input, str) else input
    view = _RunView(
        cmd_str_for_display,
        echo=echo,
        stream=stream,
        capture_output=capture_output,
        collapse=collapse,
        redact=redact,
        interactive=interactive,
    )
    start = time.perf_counter()

    def _execute(argv: CmdType, use_shell: bool) -> StrOrNoneCompletedProcess:
        if interactive:
            return _run_interactive(
                cmd=argv, shell=use_shell, cwd=cwd, color=color, env=env, timeout=timeout, **kwargs
            )
        if view.on_line is not None:
            return _run_collapsed(
                cmd=argv,
                shell=use_shell,
                cwd=cwd,
                capture_output=capture_output,
                on_line=view.on_line,
                color=color,
                env=env,
                timeout=timeout,
                _encoding=_encoding,
                decode_errors=decode_errors,
                input=input_bytes,
                **kwargs,
            )
        on_first_output = view.on_first_output
        # relayed so the splitter can end a dangling line before a workflow command
        workflow_commands = bake_settings.github_actions_workflow_commands()
        if stream and (capture_output or on_first_output is not None or workflow_commands):
            return _run_with_split(
                cmd=argv,
                shell=use_shell,
                cwd=cwd,
                capture_output=capture_output,
                color=color,
                env=env,
                timeout=timeout,
                drain_timeout=drain_timeout,
                _encoding=_encoding,
                decode_errors=decode_errors,
                on_first_output=on_first_output,
                input=input_bytes,
                **kwargs,
            )
        return _run_without_split(
            cmd=argv,
            shell=use_shell,
            cwd=cwd,
            capture_output=capture_output,
            color=color,
            env=env,
            timeout=timeout,
            _encoding=_encoding,
            decode_errors=decode_errors,
            input=input_bytes,
            **kwargs,
        )

    hidden_as = cmd_str_for_display if redact else None
    with (
        _command_hidden_in_errors(hidden_as),
        view,
        _runnable(cmd, shell=shell, keep_temp_file=keep_temp_file) as (argv, use_shell),
    ):
        result = _execute(argv, use_shell)

    elapsed_seconds = time.perf_counter() - start
    view.finish(result, elapsed_seconds, check=check, redact=redact)
    _check_exit_code(
        result=result,
        check=check,
        cmd_str_for_display=cmd_str_for_display,
        redact=redact,
    )

    _log_completion(
        cmd_str_for_display=cmd_str_for_display,
        result=result,
        elapsed_seconds=elapsed_seconds,
    )
    return result


@contextlib.contextmanager
def _runnable(
    cmd: CmdType, *, shell: bool, keep_temp_file: bool
) -> Generator[tuple[CmdType, bool]]:
    if not _needs_temp_file(cmd, shell=shell):
        yield _use_sh_on_windows(cmd=cmd, shell=shell)
        return
    assert isinstance(cmd, str)
    with _temp_script(cmd, keep_temp_file=keep_temp_file) as script_argv:
        yield script_argv, False


@contextlib.contextmanager
def _command_hidden_in_errors(shown_as: str | None) -> Generator[None]:
    handled_by_caller = sys.exception()
    try:
        yield
    except BaseException as exc:
        error: BaseException | None = exc
        while shown_as is not None and error is not None and error is not handled_by_caller:
            _hide_command(error, shown_as)
            error = error.__context__
        raise


def _hide_command(exc: BaseException, shown_as: str) -> None:
    if isinstance(exc, subprocess.TimeoutExpired):
        exc.cmd, exc.output, exc.stderr = shown_as, None, None
        exc.args = (shown_as, exc.timeout)
    elif isinstance(exc, OSError) and exc.filename is not None:
        exc.filename = shown_as
    elif isinstance(exc, UnicodeDecodeError):
        exc.object = b""
        exc.args = (exc.encoding, b"", *exc.args[2:])


def run_lines(
    cmd: CmdType,
    *,
    on_line: Callable[[str], None],
    on_start: Callable[[subprocess.Popen[bytes]], None] | None = None,
    cwd: Path | str | None = None,
    env: SubprocessEnv | None = None,
) -> int:
    cmd, shell = _use_sh_on_windows(cmd=cmd, shell=_detect_shell(cmd=cmd, shell=None))
    logger.debug(f"[run_lines] {_format_cmd_str(cmd)}", extra={"cwd": cwd})
    with _subprocess_create_lock:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=shell,
            env=_prepare_subprocess_env(env, held=True),
            start_new_session=True,
        )
    assert proc.stdout is not None
    try:
        if on_start is not None:
            on_start(proc)
        for raw in proc.stdout:
            on_line(raw.decode("utf-8", errors="replace").rstrip("\n").removesuffix("\r"))
        return proc.wait()
    except BaseException:
        _kill_process_tree(proc)
        proc.wait()
        raise
    finally:
        proc.stdout.close()


def run_relayed(
    cmd: CmdType,
    *,
    on_first_output: Callable[[], None],
    cwd: Path | str | None = None,
    env: SubprocessEnv | None = None,
) -> int:
    cmd, shell = _use_sh_on_windows(cmd=cmd, shell=_detect_shell(cmd=cmd, shell=None))
    logger.debug(f"[run_relayed] {_format_cmd_str(cmd)}", extra={"cwd": cwd})
    result = _run_with_split(
        cmd=cmd,
        shell=shell,
        cwd=cwd,
        capture_output=False,
        env=env,
        on_first_output=on_first_output,
    )
    return result.returncode


# macOS may give SIGINT to any thread, and the handler runs only when the main thread wakes
_WAIT_SLICE = 0.1
_EXIT_POLL = 0.005

_T = TypeVar("_T")


def wait_interruptibly(wait: Callable[[float], object], once: InterruptOnce) -> None:
    while True:
        once.raise_recorded()
        try:
            wait(_WAIT_SLICE)
            return
        except TimeoutError:
            continue


def _deadline(timeout: float | None) -> float:
    return math.inf if timeout is None else time.monotonic() + timeout


def _join(thread: threading.Thread, once: InterruptOnce, deadline: float = math.inf) -> None:
    while thread.is_alive() and (left := deadline - time.monotonic()) > 0:
        once.raise_recorded()
        thread.join(min(_WAIT_SLICE, left))


def _wait_in_slices(
    wait: Callable[[float], _T],
    timeout: float | None,
    once: InterruptOnce,
    longest: float = _WAIT_SLICE,
) -> _T:
    deadline = _deadline(timeout)
    timed_out: subprocess.TimeoutExpired | None = None
    while True:
        try:
            return wait(max(0.0, min(longest, deadline - time.monotonic())))
        except subprocess.TimeoutExpired as exc:
            if timeout is not None and time.monotonic() >= deadline:
                timed_out = subprocess.TimeoutExpired(
                    exc.cmd, timeout, output=exc.output, stderr=exc.stderr
                )
        # raised in the `except`, the interrupt would carry the command in its context
        once.raise_recorded()
        if timed_out is not None:
            raise timed_out


def _feed(pipe: IO[bytes], data: bytes) -> None:
    # a command may end without reading its input
    with contextlib.suppress(OSError), pipe:
        pipe.write(data)


def _start_feeder(proc: subprocess.Popen, data: bytes | None) -> threading.Thread | None:
    if data is None:
        return None
    assert proc.stdin is not None
    # on Python 3.12, a `communicate` called again after a timeout drops unsent input
    pipe, proc.stdin = proc.stdin, None
    feeder = threading.Thread(target=_feed, args=(pipe, data), daemon=True)
    feeder.start()
    return feeder


def _join_before(
    thread: threading.Thread | None,
    proc: subprocess.Popen,
    timeout: float | None,
    deadline: float,
    once: InterruptOnce,
) -> None:
    if thread is None:
        return
    _join(thread, once, deadline)
    if timeout is not None and thread.is_alive():
        raise subprocess.TimeoutExpired(proc.args, timeout)


def _communicate(
    proc: subprocess.Popen, data: bytes | None, timeout: float | None, once: InterruptOnce
) -> tuple[bytes | None, bytes | None]:
    deadline = _deadline(timeout)
    feeder = _start_feeder(proc, data)
    # with no pipe to read, Python 3.12 sleeps up to 50 ms between two looks at the process
    longest = _EXIT_POLL if proc.stdout is None and proc.stderr is None else _WAIT_SLICE
    output = _wait_in_slices(
        lambda seconds: proc.communicate(timeout=seconds), timeout, once, longest
    )
    try:
        # a helper may read the input after the command ends
        _join_before(feeder, proc, timeout, deadline, once)
    except subprocess.TimeoutExpired as exc:
        exc.output, exc.stderr = output
        raise
    return output


def _what_to_show(
    stream: bool | None, *, capture_output: bool, collapse: bool, interactive: bool, redact: bool
) -> tuple[bool, bool]:
    if stream is None:
        stream = not capture_output
    _validate_interactive(
        interactive=interactive,
        capture_output=capture_output,
        stream=stream,
        collapse=collapse,
        redact=redact,
    )
    _validate_params(stream=stream, capture_output=capture_output, collapse=collapse)
    if redact and capture_output:
        return False, False
    return stream, collapse


def _validate_params(stream: bool, capture_output: bool, collapse: bool = False) -> None:
    if stream is False and capture_output is False:
        raise ValueError("At least one of `stream` or `capture_output` must be True")
    if collapse and not stream:
        raise ValueError("`collapse` needs `stream=True`: it shows streamed output while it runs")


def _validate_input(input: str | bytes | None, *, interactive: bool, has_stdin: bool) -> None:
    if input is None:
        return
    if interactive:
        raise ValueError("`input` and `interactive=True` cannot be used together")
    if has_stdin:
        raise ValueError("`input` and `stdin` cannot be used together")


def _needs_temp_file(cmd: CmdType, *, shell: bool) -> bool:
    if not isinstance(cmd, str) or not shell:
        return False
    # cmd.exe cannot run a multi-line script, and a shebang needs a file on every platform
    return (sys.platform == "win32" and "\n" in cmd) or cmd.strip().startswith("#!")


def _validate_interactive(
    *, interactive: bool, capture_output: bool, stream: bool, collapse: bool, redact: bool
) -> None:
    if not interactive:
        return
    conflicts = {
        "capture_output=True": capture_output,
        "stream=False": not stream,
        "collapse=True": collapse,
        "redact=True": redact,
    }
    for option, is_set in conflicts.items():
        if is_set:
            raise ValueError(
                f"`interactive=True` cannot take `{option}`: "
                "the command writes straight to the terminal, bake never reads its output"
            )


def _detect_shell(cmd: str | list[str] | tuple[str, ...], shell: bool | None) -> bool:
    if shell is None:
        return isinstance(cmd, str)
    return shell


def _use_sh_on_windows(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
) -> tuple[str | list[str] | tuple[str, ...], bool]:
    if not (sys.platform == "win32" and shell and isinstance(cmd, str)):
        return cmd, shell

    sh_path = shutil.which("sh.exe")
    if not sh_path:
        raise RuntimeError(
            "sh.exe not found. Please install Git for Windows to use shell "
            "commands on Windows. See https://git-scm.com/download/win"
        )
    return [sh_path, "-c", cmd], False


def _format_cmd_str(cmd: str | list[str] | tuple[str, ...]) -> str:
    return cmd if isinstance(cmd, str) else " ".join(cmd)


def _dry_run_result(
    cmd: str | list[str] | tuple[str, ...],
    capture_output: bool,
    cwd: Path | str | None,
    cmd_str_for_display: str,
) -> StrOrNoneCompletedProcess:
    logger.debug(f"[dry-run] {cmd_str_for_display}", extra={"cwd": cwd})
    return empty_result(cmd, capture_output=capture_output)


def empty_result(cmd: CmdType, *, capture_output: bool) -> StrOrNoneCompletedProcess:
    if capture_output:
        return CapturedProcess(cmd, 0, ("", ""), (b"", b""))
    return subprocess.CompletedProcess(cmd, 0)


def _first_line(cmd_str: str) -> str:
    lines = cmd_str.strip().splitlines() or [""]
    return lines[0] if len(lines) == 1 else f"{lines[0]} {MARKS.ellipsis}"


def _entry_name(cmd_str: str) -> str:
    # room for the mark and `  exit N  time` after the name, so the result line fits
    name = _first_line(cmd_str)
    room = max(20, min(console.err.size.width, MAX_LIVE_WIDTH) - 20)
    if len(name) <= room:
        return name
    return name[: room - len(MARKS.ellipsis)] + MARKS.ellipsis


def _can_spin() -> bool:
    # the relay runs on a pty, which Windows lacks; a redirected stdout must stay off a terminal
    return sys.platform != "win32" and console.err.is_interactive and sys.stdout.isatty()


# a quiet capture that fails shows this many of its last lines; the error holds them all
_FAILURE_LINES = 50


def _last_output_lines(result: StrOrNoneCompletedProcess) -> list[str]:
    # a progress bar redraws with \r, so only \n ends a line
    return [
        line.rstrip("\r")
        for text in (result.stdout, result.stderr)
        if text
        for line in text.rstrip("\r\n").split("\n")
    ][-_FAILURE_LINES:]


class _RunView:
    # one shell command shown as a one-entry sequential batch without a summary
    def __init__(
        self,
        cmd_str: str,
        *,
        echo: bool,
        stream: bool,
        capture_output: bool = False,
        collapse: bool = False,
        redact: bool = False,
        interactive: bool = False,
    ) -> None:
        self._cmd_str = cmd_str
        self._name = _entry_name(cmd_str)
        self._echo = echo
        self._stream = stream
        self._redact = redact
        self._interactive = interactive
        step = current_step()
        # a collapsing step owns the live area: its commands write into the step's window
        self._window = step.window if step is not None else None
        self._quiet_pass = step is not None and step.quiet_commands
        # the window replaces the stream, so it needs a live area but no pty
        self._collapse = self._window is None and collapse and console.err.is_interactive
        self._display = BatchDisplay(
            [Entry(self._name, None)],
            window=COLLAPSE_LINES if self._collapse else 0,
            show_fail_output=not redact,
            name_style="bold" if step is None else "dim",
        )
        self._display.apply(EntryStarted(0, 0.0))
        # nothing may draw while an interactive command owns the terminal
        self._spin = (
            self._window is None
            and not interactive
            and echo
            and (self._collapse or (_can_spin() if stream else console.err.is_interactive))
        )
        self._prints_command_first = capture_output and not self._collapse
        self._lock = threading.Lock()
        self._live: Live | None = None
        self._t0 = 0.0

    @property
    def on_first_output(self) -> Callable[[], None] | None:
        return self._output_began if self._spin and self._stream else None

    @property
    def on_line(self) -> Callable[[str], None] | None:
        if self._window is not None and self._stream:
            return _ignore_line if self._redact else self._window.wrote
        return self._wrote if self._collapse else None

    def __enter__(self) -> Self:
        self._t0 = time.monotonic()
        if self._window is not None:
            if self._interactive:
                self._window.pause()
                if self._echo:
                    console.cmd(self._cmd_str)
            self._window.command_started(self._name, echo=self._echo)
        elif self._spin:
            if self._prints_command_first:
                console.cmd(self._cmd_str)
            self._live = _make_live(LiveFrame(self._display, self._lock, self._now))
            self._live.start()
        elif self._echo:
            console.cmd(self._cmd_str)
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop()
        if self._window is not None and self._interactive:
            self._window.resume()

    def finish(
        self, result: StrOrNoneCompletedProcess, seconds: float, *, check: bool, redact: bool
    ) -> None:
        failed = result.returncode != 0
        if self._window is not None:
            self._finish_in_window(result, seconds, check=check)
            # the window was paused, so the command's lines also print above it
            if not self._interactive:
                return
        if self._quiet_pass and not failed:
            # the step's own row says it passed
            return
        # a collapsed failure is never silent: its output was only ever in the window
        if not (self._echo or (failed and (check or self._collapse))):
            return
        # streamed output is already on screen
        if failed and check and not self._stream and not redact:
            for line in _last_output_lines(result):
                self._display.apply(EntryWrote(0, line))
        print_lines(console.err, self._display.apply(EntryEnded(0, result.returncode, seconds)))

    def _finish_in_window(
        self, result: StrOrNoneCompletedProcess, seconds: float, *, check: bool
    ) -> None:
        assert self._window is not None
        failed = result.returncode != 0
        if failed and check and not self._stream and not self._redact:
            for line in _last_output_lines(result):
                self._window.wrote(line)
        self._window.command_ended(
            fit_result(self._name, result.returncode, seconds),
            keep_output=failed and check,
            # a quiet command the caller lets fail (check=False) is a probe, not a failure
            show=self._echo and (failed or not self._quiet_pass),
        )

    def _wrote(self, line: str) -> None:
        with self._lock:
            self._display.apply(EntryWrote(0, line))

    def _output_began(self) -> None:
        # the spinner goes before the first raw byte is written
        self._stop()
        if not self._prints_command_first:
            console.cmd(self._cmd_str)

    def _stop(self) -> None:
        if self._live is not None:
            self._live.stop()

    def _now(self) -> float:
        return time.monotonic() - self._t0


def _register_with_step(proc: subprocess.Popen) -> None:
    # off the main thread no SIGINT guard runs, so the step's display ends the command on Ctrl-C
    step = current_step()
    if step is not None and step.window is not None:
        step.window.process_started(proc)


@contextlib.contextmanager
def _killed_on_interrupt(proc: subprocess.Popen, once: InterruptOnce) -> Generator[None]:
    try:
        yield
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc, once)
        _wait_in_slices(proc.wait, None, once)
        raise
    except KeyboardInterrupt:
        _kill_process_tree(proc)
        proc.wait()
        raise


def _ignore_line(_line: str) -> None:
    pass  # redacted output must not reach the step's window or its failure record


def _read_lines(
    pipe: IO[bytes], chunk: bytearray, show: Callable[[bytes], None], is_over: threading.Event
) -> None:
    # a pipe closed under the reader after a kill ends the loop
    with contextlib.suppress(OSError, ValueError):
        for raw in pipe:
            if is_over.is_set():
                return
            chunk.extend(raw)
            show(raw)


def _close_read_pipes(pipes: Iterable[IO[bytes]], readers: Iterable[threading.Thread]) -> None:
    for pipe, reader in zip(pipes, readers, strict=False):
        reader.join(timeout=1)
        # closing a pipe that a thread still reads waits for that read
        if not reader.is_alive():
            pipe.close()


def _run_collapsed(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    on_line: Callable[[str], None],
    color: bool = True,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    input: bytes | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    encoding = _encoding or "utf-8"
    env = _prepare_subprocess_env(env, color=color, held=True, plain=capture_output)
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    deadline = _deadline(timeout)
    chunks: tuple[bytearray, bytearray] = (bytearray(), bytearray())
    readers: list[threading.Thread] = []
    is_over = threading.Event()

    def _show(raw: bytes) -> None:
        on_line(raw.decode(encoding, errors="replace").rstrip("\n").removesuffix("\r"))

    # a helper can hold the output open after the command ends
    reader_deadline = deadline if capture_output else math.inf

    def _result(returncode: int, errors: DecodeErrors) -> StrOrNoneCompletedProcess:
        if not capture_output:
            return subprocess.CompletedProcess(cmd, returncode)
        out, err = (bytes(chunk) for chunk in chunks)
        return _captured(cmd, returncode, out, err, encoding, errors)

    try:
        with _sigint_guard() as once:
            with _subprocess_create_lock:
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=shell,
                    env=env,
                    start_new_session=True,
                    **kwargs,
                )
            assert proc.stdout is not None and proc.stderr is not None
            pipes = (proc.stdout, proc.stderr)
            try:
                with _killed_on_interrupt(proc, once):
                    _register_with_step(proc)
                    for pipe, chunk in zip(pipes, chunks, strict=True):
                        reader = threading.Thread(
                            target=_read_lines, args=(pipe, chunk, _show, is_over), daemon=True
                        )
                        reader.start()
                        readers.append(reader)
                    feeder = _start_feeder(proc, input)
                    _wait_in_slices(proc.wait, timeout, once)
                    for reader in readers:
                        _join_before(reader, proc, timeout, reader_deadline, once)
                    _join_before(feeder, proc, timeout, deadline, once)
            finally:
                _close_read_pipes(pipes, readers)
                is_over.set()
    except subprocess.TimeoutExpired as exc:
        _attach_text_so_far(exc, _result(0, _CUT_SHORT))
        raise

    return _result(proc.returncode, decode_errors)


def _captured(
    cmd: CmdType, returncode: int, out: bytes, err: bytes, encoding: str, errors: DecodeErrors
) -> CapturedProcess:
    text = out.decode(encoding, errors), err.decode(encoding, errors)
    return CapturedProcess(cmd, returncode, text, (out, err))


# a timeout can cut a character in half, and a decode error would hide the timeout
_CUT_SHORT: DecodeErrors = "replace"


def _attach_text_so_far(exc: subprocess.TimeoutExpired, result: StrOrNoneCompletedProcess) -> None:
    exc.output = result.stdout
    exc.stderr = result.stderr  # ty: ignore[invalid-assignment] typeshed says bytes


# Ctrl-C ends a POSIX child by SIGINT or a shell with 130; Windows gives STATUS_CONTROL_C_EXIT
_INTERRUPTED_CODES = frozenset({-signal.SIGINT, 128 + signal.SIGINT, 0xC000013A})


@dataclass(slots=True)
class _Interrupt:
    # no `threading.Event`: a second Ctrl-C inside `Event.set` waits for the lock its thread holds
    seen: bool = False

    def is_set(self) -> bool:
        return self.seen


@contextlib.contextmanager
def _sigint_handled_by(
    handler: Callable[[int, types.FrameType | None], None],
) -> Generator[None]:
    # an ignored signal (`nohup`, a script's background job) stays ignored, for the command too
    if signal.getsignal(signal.SIGINT) in (signal.SIG_IGN, None):
        yield
        return
    old_handler = signal.signal(signal.SIGINT, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, old_handler)


@contextlib.contextmanager
def _sigint_deferred() -> Generator[_Interrupt]:
    # the command gets the same Ctrl-C and ends first; bake stops after it, whatever its exit code
    interrupted = _Interrupt()

    def _on_sigint(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        interrupted.seen = True

    if threading.current_thread() is not threading.main_thread():
        yield interrupted
        return
    # a handler, not SIG_IGN: exec resets a handler, but the child would inherit SIG_IGN
    with _sigint_handled_by(_on_sigint):
        yield interrupted


def _run_interactive(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    color: bool = True,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> subprocess.CompletedProcess[None]:
    env = _prepare_subprocess_env(env, color=color)
    # no new session: the command keeps bake's controlling terminal, so /dev/tty prompts work
    with _sigint_guard() as once, _sigint_deferred() as interrupted:
        with _subprocess_create_lock:
            proc = subprocess.Popen(cmd, cwd=cwd, shell=shell, env=env, **kwargs)
        try:
            _wait_in_slices(proc.wait, timeout, once)
        except subprocess.TimeoutExpired:
            # killpg would hit bake's own process group
            proc.kill()
            _wait_in_slices(proc.wait, None, once)
            raise
        except KeyboardInterrupt:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            raise
    if interrupted.is_set() or proc.returncode in _INTERRUPTED_CODES:
        raise KeyboardInterrupt
    return subprocess.CompletedProcess(args=cmd, returncode=proc.returncode)


def _check_exit_code(
    result: StrOrNoneCompletedProcess,
    check: bool,
    cmd_str_for_display: str,
    redact: bool = False,
) -> None:
    if check and result.returncode != 0:
        logger.debug(f"[error] {cmd_str_for_display}", extra={"returncode": result.returncode})
        captured = result if isinstance(result, CapturedProcess) and not redact else None
        raise _FailedRun(result.returncode, captured)


def _apply_color_env(merged_env: dict[str, str], env: SubprocessEnv | None, color: bool) -> None:
    """Best-effort color control for the child (precedent: Zig's
    ``std.Build.Step.Run.color`` knob). CLIs disagree on color signals
    (``NO_COLOR`` vs ``FORCE_COLOR`` vs ``CLICOLOR_FORCE`` vs per-CLI flags),
    so this handles only the common env conventions.

    ``color=True`` (bake's default): force color on via ``FORCE_COLOR`` /
    ``CLICOLOR_FORCE`` so piped children stay colorful — unless ``NO_COLOR``
    is non-empty, inherited or caller-supplied (no-color.org opt-out).

    ``color=False``: best-effort "no ANSI from this child" — no injection,
    force vars *removed* (inherited ones included; an empty string still
    colors presence-based CLIs), and ``NO_COLOR=1`` as the standard opt-out
    signal.

    Runs before the caller ``env`` merge in ``_prepare_subprocess_env``:
    explicit caller values override any of these defaults.
    """
    if not color:
        merged_env.pop("FORCE_COLOR", None)
        merged_env.pop("CLICOLOR_FORCE", None)
        merged_env.setdefault("NO_COLOR", "1")
        return
    caller_no_color = env.get("NO_COLOR") if env else None
    # no-color.org: any non-empty NO_COLOR means skip color forcing entirely
    if bake_settings.colors_enabled() and not caller_no_color:
        merged_env.setdefault("FORCE_COLOR", "1")
        merged_env.setdefault("CLICOLOR_FORCE", "1")


def _set_display_defaults(
    merged_env: dict[str, str], env: SubprocessEnv | None, color: bool
) -> None:
    # setdefault throughout: the caller env is merged later and overrides these
    _apply_color_env(merged_env, env=env, color=color)

    # Disable progress indicators for tools that support it
    merged_env.setdefault("UV_NO_PROGRESS", "1")  # uv
    merged_env.setdefault("NPM_CONFIG_PROGRESS", "false")  # npm
    merged_env.setdefault("PIP_PROGRESS_BAR", "off")  # pip
    merged_env.setdefault("CARGO_TERM_PROGRESS_WHEN", "never")  # cargo

    # COLUMNS/LINES would shadow tty children's live ioctl size; pipe children have no tty to ask
    if not sys.stdout.isatty():
        size = _get_parent_terminal_size() if sys.platform != "win32" else None
        if size is None:
            fallback = shutil.get_terminal_size()
            size = (fallback.columns, fallback.lines)
        merged_env.setdefault("COLUMNS", str(size[0]))
        merged_env.setdefault("LINES", str(size[1]))


def _prepare_subprocess_env(
    env: SubprocessEnv | None = None,
    color: bool = True,
    held: bool = False,
    plain: bool = False,
) -> dict[str, str]:
    # inherited internal variables are dropped; only _BAKE_NESTED below and the caller env set one
    merged_env = {k: v for k, v in os.environ.items() if not k.startswith(INTERNAL_ENV_PREFIX)}
    # set for every child, since bake cannot tell which one is bake; other tools ignore it
    if held or bake_settings.bake_nested or current_step() is not None:
        merged_env[ENV__BAKE_NESTED] = "1"

    # a capture gets nothing of bake's own, so its text is the same on a terminal and in CI
    if not plain:
        _set_display_defaults(merged_env, env=env, color=color)
    elif not color:
        _apply_color_env(merged_env, env=env, color=False)

    if env:
        merged_env.update({k: v for k, v in env.items() if v is not None})
    remove_keys = {k for k, v in env.items() if v is None} if env else set()

    # Caller removals win over everything above — setdefaults included:
    # presence-based CLIs need vars *absent*, not empty. Applied last so no
    # setdefault can resurrect a removed key.
    for key in remove_keys:
        merged_env.pop(key, None)
    return merged_env


def _get_parent_terminal_size() -> tuple[int, int] | None:
    # ioctl, not os.get_terminal_size(): never consults COLUMNS/LINES env
    import fcntl
    import struct
    import termios

    for stream in (sys.stdout, sys.stderr, sys.stdin):
        try:
            fd = stream.fileno()
            ws = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\x00" * 8)
        except (OSError, ValueError, AttributeError):
            continue
        # struct winsize is (ws_row, ws_col, ws_xpixel, ws_ypixel)
        rows, cols = struct.unpack("HHHH", ws)[:2]
        if cols and rows:
            return cols, rows
    return None


def _set_pty_winsize(fd: int, size: tuple[int, int]) -> None:
    import fcntl
    import struct
    import termios

    # struct winsize is (ws_row, ws_col, ws_xpixel, ws_ypixel)
    cols, rows = size
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    with contextlib.suppress(OSError):
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


def _setup_pty_stream(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    color: bool = True,
    env: SubprocessEnv | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    on_first_output: Callable[[], None] | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StreamSetup:
    # subprocess.Popen is not thread-safe, protect with lock
    # See: https://bugs.python.org/issue2320
    with _subprocess_create_lock:
        stdout_fd, slave_stdout = pty.openpty()

        # Always create stderr PTY when streaming to ensure output goes through
        # our thread which writes to sys.stderr (allows pytest to capture it)
        stderr_fd, slave_stderr = pty.openpty()

        # Fresh PTYs report 0x0 winsize; children then fall back to 80x24
        winsize = _get_parent_terminal_size()
        if winsize is None:
            fallback = shutil.get_terminal_size()
            winsize = (fallback.columns, fallback.lines)
        _set_pty_winsize(stdout_fd, winsize)
        _set_pty_winsize(stderr_fd, winsize)

        env = _prepare_subprocess_env(env, color=color, held=capture_output, plain=capture_output)
        user_preexec: Callable[[], Any] | None = kwargs.get("preexec_fn")

        def _preexec() -> None:
            # runs in the forked child, invisible to coverage
            if user_preexec is not None:  # pragma: no cover
                user_preexec()  # pragma: no cover

        if user_preexec is not None:
            kwargs["preexec_fn"] = _preexec
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                stdout=slave_stdout,
                stderr=slave_stderr,
                shell=shell,
                env=env,
                start_new_session=True,
                **kwargs,
            )
        except BaseException:
            # Popen failed before owning the PTY fds; close all four or they leak
            for fd in (stdout_fd, stderr_fd, slave_stdout, slave_stderr):
                with contextlib.suppress(OSError):
                    os.close(fd)
            raise
        # macOS starts discarding unread PTY master data ~0.65s after the
        # LAST slave fd closes, even with no wait syscall involved. Holding
        # one slave copy here keeps the data alive until the readers have
        # drained it; _run_with_split closes these after rescue_pending
        # (PTYCaptureHold). On Linux closing early vs late makes no
        # difference, so no platform split is needed.

    # Attach threads BEFORE releasing lock to ensure reader is ready
    # when fast-exiting processes complete
    splitter = OutputSplitter(
        stream=True,
        capture=capture_output,
        pty_fd=stdout_fd,
        stderr_pty_fd=stderr_fd,
        encoding=_encoding,
        drain_timeout=drain_timeout,
        on_first_output=on_first_output,
    )
    threads = splitter.attach(proc)

    return StreamSetup(
        proc=proc,
        splitter=splitter,
        threads=threads,
        master_fds=(stdout_fd, stderr_fd),
        slave_fds=(slave_stdout, slave_stderr),
    )


def _setup_pipe_stream(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    color: bool = True,
    env: SubprocessEnv | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    on_first_output: Callable[[], None] | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StreamSetup:
    # Pipe reads already run to EOF (subprocess parity); drain_timeout is PTY-only
    _ = drain_timeout
    # subprocess.Popen is not thread-safe, protect with lock
    # See: https://bugs.python.org/issue2320
    with _subprocess_create_lock:
        env = _prepare_subprocess_env(env, color=color, held=capture_output, plain=capture_output)
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=shell,
            env=env,
            start_new_session=True,
            **kwargs,
        )
        # Attach threads BEFORE releasing lock to ensure reader is ready
        # when fast-exiting processes complete
        splitter = OutputSplitter(
            stream=True,
            capture=capture_output,
            encoding=_encoding,
            on_first_output=on_first_output,
        )
        threads = splitter.attach(proc)

    return StreamSetup(proc=proc, splitter=splitter, threads=threads)


def _wait_no_reap(proc: subprocess.Popen, timeout: float | None, once: InterruptOnce) -> None:
    """Wait for child exit without reaping it.

    Reaping the PTY session leader makes macOS discard any master-side data
    the reader threads have not consumed yet, so hold off on waitpid until
    capture is drained. Non-darwin reaps (reaping never discards pipe/PTY data
    there).
    """

    def has_ended() -> bool:
        if sys.platform == "darwin":
            return _process_is_exiting(proc.pid)
        return proc.poll() is not None

    deadline = _deadline(timeout)
    while not has_ended():
        once.raise_recorded()
        if timeout is not None and time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(cmd=proc.args, timeout=timeout)
        time.sleep(_EXIT_POLL)


def _run_with_split(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    color: bool = True,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    drain_timeout: float | None = 10.0,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    on_first_output: Callable[[], None] | None = None,
    input: bytes | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    # the first-output hook needs bake to relay the output; a pty keeps the child on a terminal
    use_pty = sys.platform != "win32" and on_first_output is not None and not capture_output
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    deadline = _deadline(timeout)

    _setup = _setup_pty_stream if use_pty else _setup_pipe_stream

    setup: StreamSetup | None = None
    slave_fds: list[int] = []

    def _release_slave_fds() -> None:
        while slave_fds:
            with contextlib.suppress(OSError):
                os.close(slave_fds.pop())

    try:
        with _sigint_guard() as once:
            setup = _setup(
                cmd=cmd,
                shell=shell,
                cwd=cwd,
                capture_output=capture_output,
                color=color,
                env=env,
                drain_timeout=drain_timeout,
                _encoding=_encoding,
                on_first_output=on_first_output,
                **kwargs,
            )
            # Slaves stay open until the capture is drained (PTYCaptureHold); closing
            # them lets macOS start the ~0.65s unread-data decay. The list makes the
            # release idempotent: try-path, except-path, and finally each call it.
            slave_fds.extend(setup.slave_fds)
            with (
                _killed_on_interrupt(setup.proc, once),
                _sigwinch_forwarder(setup.master_fds, setup.proc),
            ):
                _register_with_step(setup.proc)
                feeder = _start_feeder(setup.proc, input)
                _wait_no_reap(setup.proc, timeout, once)

                # macOS discards unread PTY master data once the child is reaped,
                # and the reader threads may not have consumed it yet (CPU
                # starvation). Recover it from this thread, join the readers, and
                # only then reap (see OutputSplitter.rescue_pending and
                # _wait_no_reap)
                if use_pty:
                    setup.splitter.rescue_pending(setup.master_fds, setup.threads, once)

                _release_slave_fds()

                # a helper can hold the output open after the command ends
                reader_deadline = deadline if capture_output else math.inf
                for reader, _, _ in setup.threads:
                    _join_before(reader, setup.proc, timeout, reader_deadline, once)

                _wait_in_slices(setup.proc.wait, None, once)
                _join_before(feeder, setup.proc, timeout, deadline, once)
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        if setup is None:
            raise
        _release_slave_fds()
        # outside the guard: a helper that outlives the kill can hold the output open
        setup.splitter.finalize(setup.threads, 1 if capture_output else None)
        if isinstance(exc, subprocess.TimeoutExpired):
            _attach_text_so_far(exc, _split_result(setup, cmd, capture_output, _CUT_SHORT))
        raise
    finally:
        _release_slave_fds()

    # outside the guard: a terminal that takes no output can block the last newline
    setup.splitter.finalize(setup.threads)
    return _split_result(setup, cmd, capture_output, decode_errors)


def _split_result(
    setup: StreamSetup, cmd: CmdType, capture_output: bool, decode_errors: DecodeErrors
) -> StrOrNoneCompletedProcess:
    if not capture_output:
        return subprocess.CompletedProcess(cmd, setup.proc.returncode)
    splitter = setup.splitter
    encoding = splitter._encoding or "utf-8"
    return _captured(
        cmd, setup.proc.returncode, splitter.stdout, splitter.stderr, encoding, decode_errors
    )


def _wait_for_kill(proc: subprocess.Popen, once: InterruptOnce | None) -> None:
    if once is None:
        proc.wait(timeout=5)
    else:
        _wait_in_slices(proc.wait, 5, once)


def _kill_process_tree(proc: subprocess.Popen, once: InterruptOnce | None = None) -> None:
    """Kill a process and all its children.

    On Unix, sends SIGTERM to the process group (because ``sh -c`` does not
    forward signals to children), then escalates to SIGKILL after 5s.
    On Windows, uses ``taskkill /F /T`` to kill the process tree.
    Idempotent — safe to call on already-dead processes.
    """
    if proc.poll() is not None:
        return

    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):  # pragma: no cover
            proc.kill()  # pragma: no cover
    else:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            proc.kill()
            return

        cut_short: BaseException
        try:
            _wait_for_kill(proc, once)
            return
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            cut_short = exc

        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()
        if isinstance(cut_short, SigtermInterrupt):
            raise cut_short


def _kill_all(procs: list[subprocess.Popen[bytes]]) -> None:
    killers = [threading.Thread(target=_kill_process_tree, args=(proc,)) for proc in procs]
    for killer in killers:
        killer.start()
    for killer in killers:
        killer.join()


@contextlib.contextmanager
def _sigwinch_forwarder(master_fds: tuple[int, ...], proc: subprocess.Popen):
    # No ctty: the kernel never delivers SIGWINCH, so refresh master winsize and killpg manually
    def _on_sigwinch(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        size = _get_parent_terminal_size()
        if size is not None:
            for fd in master_fds:
                _set_pty_winsize(fd, size)
        # pgid == proc.pid: the child leads its own group (start_new_session);
        # killpg rejects non-positive pgids on Linux with EINVAL; reaped pgrp
        # can yield EPERM on macOS instead of ESRCH
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGWINCH)

    if (
        not master_fds
        or not hasattr(signal, "SIGWINCH")
        or threading.current_thread() is not threading.main_thread()
    ):
        yield
        return

    old_handler = signal.signal(signal.SIGWINCH, _on_sigwinch)
    try:
        yield
    finally:
        signal.signal(signal.SIGWINCH, old_handler)


@contextlib.contextmanager
def _pipe_sigwinch_forwarder(proc: subprocess.Popen):
    # start_new_session detaches child from the foreground pgrp: forward SIGWINCH manually
    def _on_sigwinch(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        # pgid == proc.pid: the child leads its own group (start_new_session);
        # killpg rejects non-positive pgids on Linux with EINVAL; reaped pgrp
        # can yield EPERM on macOS instead of ESRCH
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGWINCH)

    if not hasattr(signal, "SIGWINCH") or threading.current_thread() is not threading.main_thread():
        yield
        return

    old_handler = signal.signal(signal.SIGWINCH, _on_sigwinch)
    try:
        yield
    finally:
        signal.signal(signal.SIGWINCH, old_handler)


@contextlib.contextmanager
def _sigint_guard() -> Generator[InterruptOnce]:
    """Record the first Ctrl+C or SIGTERM, for a wait to raise; an ignored SIGINT stays ignored."""
    once = InterruptOnce()
    if threading.current_thread() is not threading.main_thread():
        yield once
        return

    def _on_sigint(signum: int, frame: types.FrameType | None) -> None:
        _ = signum, frame
        once.interrupt(KeyboardInterrupt)

    sigterm = current_sigterm_handler()
    outer = None if sigterm is None else sigterm.once
    try:
        if sigterm is not None:
            sigterm.once = once
        try:
            with _sigint_handled_by(_on_sigint):
                yield once  # NOSONAR an error or Ctrl-C in the body is handled below
        finally:
            if sigterm is not None:
                sigterm.once = outer
    except KeyboardInterrupt:
        # the first signal is already on its way out
        raise
    except BaseException:
        once.raise_recorded()
        raise
    once.raise_recorded()


def _run_without_split(
    cmd: str | list[str] | tuple[str, ...],
    shell: bool,
    cwd: Path | str | None,
    capture_output: bool,
    color: bool = True,
    env: SubprocessEnv | None = None,
    timeout: float | None = None,
    _encoding: str | None = None,
    decode_errors: DecodeErrors = "replace",
    input: bytes | None = None,
    **kwargs: Unpack[PopenKwargs],
) -> StrOrNoneCompletedProcess:
    env = _prepare_subprocess_env(env, color=color, held=capture_output, plain=capture_output)
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE

    def _result(
        out: bytes | None, err: bytes | None, errors: DecodeErrors
    ) -> StrOrNoneCompletedProcess:
        if not capture_output:
            return subprocess.CompletedProcess(cmd, proc.returncode)
        encoding = _encoding or "utf-8"
        return _captured(cmd, proc.returncode, out or b"", err or b"", encoding, errors)

    try:
        # Use Popen instead of run() for better cleanup control on KeyboardInterrupt
        with _sigint_guard() as once:
            with _subprocess_create_lock:
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    stdout=subprocess.PIPE if capture_output else None,
                    stderr=subprocess.PIPE if capture_output else None,
                    shell=shell,
                    env=env,
                    start_new_session=True,
                    **kwargs,
                )
            with (
                _killed_on_interrupt(proc, once),
                contextlib.nullcontext() if capture_output else _pipe_sigwinch_forwarder(proc),
            ):
                _register_with_step(proc)
                output = _communicate(proc, input, timeout, once)
    except subprocess.TimeoutExpired as exc:
        _attach_text_so_far(exc, _result(*_bytes_so_far(proc, exc), _CUT_SHORT))
        raise
    return _result(*output, decode_errors)


def _bytes_so_far(
    proc: subprocess.Popen, exc: subprocess.TimeoutExpired
) -> tuple[bytes | None, bytes | None]:
    if proc.stdout is not None and exc.output is None and exc.stderr is None:
        # on Windows the error of `communicate` never holds the output
        try:
            return proc.communicate(timeout=1)
        except subprocess.TimeoutExpired as late:
            return late.output, late.stderr
    return exc.output, exc.stderr


def _log_completion(
    cmd_str_for_display: str, result: subprocess.CompletedProcess, elapsed_seconds: float
) -> None:
    logger.debug(
        f"[done] {cmd_str_for_display}",
        extra={"returncode": result.returncode, "elapsed_seconds": elapsed_seconds},
    )


def _redacted_cmd(cmd_str: str, redact: bool) -> str:
    """Display fallback under redact: never show any of the command. The
    caller's claim "this is secret" covers every token (env-prefixed shell
    form ``VAR=val cmd``, shebang scripts, wrapped chains) — no parsing, no
    heuristics (same censor-all stance as Ansible's ``no_log``). Which parts
    are safe is the caller's knowledge: pass ``echo_cmd`` to vouch a
    secret-free display instead."""
    if not redact:
        return cmd_str
    return "<redacted>"
