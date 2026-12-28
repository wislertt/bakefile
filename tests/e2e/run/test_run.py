import os
import shlex
import signal
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest

from bake import strip_ansi
from bake.ui.look import MARKS
from tests.utils.session import Session, kill, left_running, processes
from tests.utils.startup_e2e import StartupSandbox, build_project_level

RUN_BAKEFILE = """\
from bake import Bakebook, Step, Steps, command, stepped_command


class RunBakebook(Bakebook):
    @command()
    def every_way(self):
        self.ctx.run("echo plain-out; echo plain-err >&2; touch ran")
        kept = self.ctx.run("echo kept", capture_output=True).stdout
        print(f"captured {kept!r}", flush=True)
        self.ctx.run("echo folded", collapse=True)
        with self.ctx.step("Build", collapse=True):
            self.ctx.run("echo in-the-step")
        self.ctx.run_script("Script", "echo scripted")

    @stepped_command()
    def two_at_once(self, cmd: str = "echo beside") -> Steps[Step]:
        return Steps(
            {
                "left": Step(lambda: self.ctx.run(cmd), parallel=True),
                "right": Step(lambda: self.ctx.run(cmd), parallel=True),
            }
        )

    @command()
    def one(self, cmd: str = "true", timeout: float | None = None):
        self.ctx.run(cmd, timeout=timeout)


bakebook = RunBakebook()
"""


@pytest.fixture(scope="module")
def project(sandbox: StartupSandbox) -> Path:
    return build_project_level(sandbox, "project", bakefile=RUN_BAKEFILE)


@pytest.fixture
def bake(sandbox: StartupSandbox, project: Path) -> Callable[..., Session]:
    (project / "ran").unlink(missing_ok=True)
    ours = {"TERM": "xterm-256color", **sandbox.env}
    kept = {
        name: value
        for name, value in os.environ.items()
        if name not in ("CI", "GITHUB_ACTIONS") and not name.startswith("_BAKE_")
    }
    return lambda *args, **options: Session(
        [str(sandbox.bakefile.command("bake")), *args],
        env={**kept, **ours},
        cwd=project,
        **options,
    )


def _lines(text: bytearray) -> list[str]:
    return strip_ansi(text.decode()).replace("\r", "\n").splitlines()


def test_a_task_runs_commands_in_every_way_on_a_terminal(bake: Callable[..., Session]) -> None:
    with bake("every-way") as session:
        assert session.end() == 0, session.shown()
        lines = _lines(session.text["tty"])

    assert {"plain-out", "plain-err", r"captured 'kept\n'", "scripted"} <= set(lines)
    # a fold closes to its line when the command passes
    assert any(line.startswith("✓ Build") for line in lines), lines


def test_a_task_runs_commands_in_every_way_through_pipes(bake: Callable[..., Session]) -> None:
    with bake("every-way", pipes=("out", "err")) as session:
        assert session.end() == 0, session.shown()
        out, err = (_lines(session.text[name]) for name in ("out", "err"))

    assert out == ["plain-out", r"captured 'kept\n'", "folded", "in-the-step", "scripted"]
    assert "plain-err" in err
    assert f"{MARKS.cmd} echo folded" in err


def test_a_dry_run_shows_the_commands_and_runs_none(
    bake: Callable[..., Session], project: Path
) -> None:
    with bake("-n", "every-way", pipes=("out", "err")) as session:
        assert session.end() == 0, session.shown()
        out, err = (_lines(session.text[name]) for name in ("out", "err"))

    assert out == ["captured ''"]
    assert f"{MARKS.cmd} echo folded" in err
    assert not (project / "ran").exists()


SLEEP = "import time; time.sleep(60)"


# by the program: a framework Python on macOS runs under another path than `sys.executable`
def _sleepers(mark: str) -> int:
    return sum(f"-c {SLEEP} {mark}" in line for line in processes(mark).values())


@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    ("task", "sleepers", "stop", "code"),
    [
        pytest.param(("two-at-once",), 4, Session.press_ctrl_c, 130, id="ctrl-c"),
        pytest.param(
            ("one",), 2, partial(Session.signal, number=signal.SIGTERM), 143, id="sigterm"
        ),
        pytest.param(("one", "--timeout", "2"), 2, lambda _: None, 1, id="timeout"),
    ],
)
def test_a_stopped_bake_leaves_no_process_and_the_terminal_as_it_was(
    bake: Callable[..., Session],
    tmp_path: Path,
    task: tuple[str, ...],
    sleepers: int,
    stop: Callable[[Session], None],
    code: int,
) -> None:
    # the helper, its shell and every bake above them hold the mark in their arguments
    mark = str(tmp_path)
    sleeper = shlex.join([sys.executable, "-S", "-E", "-c", SLEEP, mark])
    command = f"stty -echo; {sleeper} & {sleeper}"
    with bake(*task, "--cmd", command) as session:
        assert session.until(lambda: _sleepers(mark) == sleepers, timeout=60), session.shown()
        stop(session)
        ended = session.end()
        left = left_running(partial(processes, mark))
        kill(left)

        assert left == {}
        assert ended == code, session.shown()
        assert session.settings() == session.settings_before
