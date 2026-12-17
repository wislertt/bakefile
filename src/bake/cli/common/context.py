import copy
import subprocess
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Literal, overload

import typer
from typing_extensions import Unpack

from bake._typer_compat import ClickContext, TyperCommand, pop_context, push_context
from bake.ui.run import CmdType, StrOrNoneCompletedProcess, SubprocessEnv
from bake.ui.run import run as _run
from bake.ui.run.main import DecodeErrors, PopenKwargs, RunKwargs
from bake.ui.run.script import run_script as _run_script
from bake.ui.run.step import step as _step
from bake.ui.summary import RunSummary
from bake.utils.settings import PlatformType, bake_settings

from .obj import BakefileObject

if TYPE_CHECKING:
    from bake.bakebook.bakebook import Bakebook


class Context(typer.Context):
    obj: BakefileObject
    _own_summary: RunSummary | None = None

    @property
    def dry_run(self) -> bool:
        return self.obj.dry_run

    @dry_run.setter
    def dry_run(self, value: bool) -> None:
        self.obj.dry_run = value

    @contextmanager
    def override_dry_run(self, dry_run: bool) -> Generator[None, None, None]:
        original = self.obj.dry_run
        self.obj.dry_run = dry_run
        try:
            yield
        finally:
            self.obj.dry_run = original

    @property
    def show_output(self) -> bool:
        return self.obj.show_output

    @contextmanager
    def override_show_output(self, show_output: bool) -> Generator[None, None, None]:
        original = self.obj.show_output
        self.obj.show_output = show_output
        try:
            yield
        finally:
            self.obj.show_output = original

    @contextmanager
    def in_thread(self) -> Generator[None, None, None]:
        # the current context is kept per thread, so a worker thread has none until it is pushed
        push_context(self)
        try:
            yield
        finally:
            pop_context()

    @property
    def invocation_dir(self) -> Path:
        return self.obj.invocation_dir

    @property
    def verbosity(self) -> int:
        return self.obj.bake_log_verbosity

    @property
    def bakebook(self) -> "Bakebook | None":
        return self.obj.bakebook

    @property
    def platform(self) -> PlatformType:
        return bake_settings.platform

    @property
    def summary(self) -> RunSummary:
        return self.obj.summary if self._own_summary is None else self._own_summary

    @contextmanager
    def with_summary(self, summary: RunSummary) -> Generator["Context", None, None]:
        own = copy.copy(self)
        own._own_summary = summary
        with own.in_thread():
            yield own

    def step(
        self, name: str, *, collapse: bool = False, name_width: int = 0
    ) -> AbstractContextManager[None]:
        return _step(
            name,
            collapse=collapse,
            dry_run=self.obj.dry_run,
            name_width=name_width,
            quiet_commands=True,
        )

    @overload
    def run(
        self,
        cmd: CmdType,
        *,
        capture_output: Literal[True] = True,
        **kwargs: Unpack[RunKwargs],
    ) -> subprocess.CompletedProcess[str]: ...

    @overload
    def run(
        self,
        cmd: CmdType,
        *,
        capture_output: Literal[False],
        **kwargs: Unpack[RunKwargs],
    ) -> subprocess.CompletedProcess[None]: ...

    def run(
        self,
        cmd: CmdType,
        *,
        capture_output: bool = False,
        **kwargs: Unpack[RunKwargs],
    ) -> StrOrNoneCompletedProcess:
        # dry_run=None means "inherit from the bakefile context"
        if kwargs.get("dry_run") is None:
            kwargs["dry_run"] = self.obj.dry_run
        return _run(cmd, capture_output=capture_output, **kwargs)

    def run_script(
        self,
        title: str,
        script: str,
        *,
        capture_output: bool = False,
        check: bool = True,
        cwd: Path | str | None = None,
        stream: bool = True,
        collapse: bool = False,
        echo: bool = True,
        dry_run: bool | None = None,
        keep_temp_file: bool = False,
        color: bool = True,
        env: SubprocessEnv | None = None,
        timeout: float | None = None,
        drain_timeout: float | None = 10.0,
        decode_errors: DecodeErrors = "replace",
        **kwargs: Unpack[PopenKwargs],
    ) -> StrOrNoneCompletedProcess:
        return _run_script(
            title,
            script,
            capture_output=capture_output,
            check=check,
            cwd=cwd,
            stream=stream,
            collapse=collapse,
            echo=echo,
            dry_run=self.obj.dry_run if dry_run is None else dry_run,
            keep_temp_file=keep_temp_file,
            color=color,
            env=env,
            timeout=timeout,
            drain_timeout=drain_timeout,
            decode_errors=decode_errors,
            **kwargs,
        )


class BakeCommand(TyperCommand):
    context_class: type[ClickContext] = Context


def context(
    *, name: str = "mock", chdir: Path | None = None, dry_run: bool = False, verbosity: int = 0
) -> Context:
    obj = BakefileObject(
        chdir=chdir or Path.cwd(),
        file_name="bakefile.py",
        bakebook_name="bakebook",
        dry_run=dry_run,
        bake_log_verbosity=verbosity,
    )

    return Context(command=BakeCommand(name=name), obj=obj, info_name=name)
