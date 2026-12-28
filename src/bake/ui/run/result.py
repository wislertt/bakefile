import subprocess
import sys
from functools import cache
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from bake.ui.run.plain import Unsaid

HIDDEN_OUTPUT = "output hidden by redact=True; to read it, use capture_output=True and check=False"


# what a shell reports: 128 plus the number of the signal that ended the command
def exit_code(returncode: int) -> int:
    return 128 - returncode if returncode < 0 else returncode


# None: not loaded, and then nobody raises or catches it
def typer_exit() -> Any:
    exit_type = getattr(sys.modules.get("typer"), "Exit", None)
    return exit_type if isinstance(exit_type, type) else None


class RunError(subprocess.CalledProcessError):
    hides_output = False
    stdout_bytes: bytes | None = None
    stderr_bytes: bytes | None = None

    def __new__(cls, *args: Any, **kwargs: Any) -> Self:
        exit_type = typer_exit()
        made: Any = cls
        if cls is RunError and exit_type is not None:
            made = _also_an_exit(exit_type)
        error: Any = super().__new__(made, *args, **kwargs)
        return error

    def __init__(self, returncode: int, cmd: Any, output: Any = None, stderr: Any = None) -> None:
        super().__init__(returncode, cmd, output, stderr)
        # where Typer reads the code to end with
        self.exit_code = exit_code(returncode)

    def __str__(self) -> str:
        said = super().__str__()
        return f"{said} ({HIDDEN_OUTPUT})" if self.hides_output else said

    # another process may have Typer loaded or not, so it makes its own class
    def __reduce__(self) -> tuple[Any, ...]:
        return RunError, self.args, self.__dict__


@cache
def _also_an_exit(exit_type: type) -> type[RunError]:
    names = {"__module__": RunError.__module__, "__doc__": RunError.__doc__}
    return type(RunError.__name__, (RunError, exit_type), names)


class _Result(subprocess.CompletedProcess[Any]):
    _shown_as: str | None = None
    _hides_output = False
    # a failure that no line has said: said once, by the check that raises it
    unsaid: "Unsaid | None" = None

    # `echo_cmd` names the command in errors, `redact` in the result too
    def show_as(self, name: str, *, hides_output: bool) -> None:
        self._shown_as, self._hides_output = name, hides_output
        if hides_output:
            self.args = name

    def __repr__(self) -> str:
        if not self._hides_output:
            return super().__repr__()
        return f"{type(self).__name__}(args={self.args!r}, returncode={self.returncode!r})"

    def check_returncode(self) -> None:
        if self.returncode:
            unsaid, self.unsaid = self.unsaid, None
            if unsaid is not None:
                unsaid.say()
            raise self._error()

    def _error(self) -> RunError:
        cmd = self.args if self._shown_as is None else self._shown_as
        if self._hides_output:
            error = RunError(self.returncode, cmd)
            error.hides_output = True
            return error
        return RunError(self.returncode, cmd, self.stdout, self.stderr)


class LiveProcess(_Result, subprocess.CompletedProcess[None]):
    pass


class CapturedProcess(_Result, subprocess.CompletedProcess[str]):
    def __init__(
        self, args: Any, returncode: int, output: tuple[str, str], raw: tuple[bytes, bytes]
    ) -> None:
        super().__init__(args, returncode, *output)
        self.stdout_bytes, self.stderr_bytes = raw

    def _error(self) -> RunError:
        error = super()._error()
        if not self._hides_output:
            error.stdout_bytes, error.stderr_bytes = self.stdout_bytes, self.stderr_bytes
        return error


RunResult = CapturedProcess | LiveProcess
