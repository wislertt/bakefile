import dataclasses
import json
import os
import re
import shutil
import signal
import time
from functools import partial
from pathlib import Path
from typing import Any

from tests.utils.run_stress.judge import Outcome, faults
from tests.utils.run_stress.plan import Plan, make
from tests.utils.session import Session, kill, left_running, processes
from tests.utils.startup_e2e import StartupSandbox

PROGRAM = Path(__file__).with_name("program.py")
NESTED = Path(__file__).with_name("nested")
# every stop ends within the 5 seconds of run()'s own ladder; the rest is for a busy machine
LIMIT = 16


def _payload(size: int) -> bytes:
    # lines of every length, with characters of two to four bytes, and no last line break
    lines = [f"o{at:07d} é€😀 " + "x" * (at % 60) for at in range(size // 50 + 1)]
    return "\n".join(lines).encode()


def _environment(sandbox: StartupSandbox) -> dict[str, str]:
    dropped = ("CI", "GITHUB_ACTIONS", "FORCE_COLOR", "VIRTUAL_ENV", "COLUMNS", "LINES")
    kept = {
        name: value
        for name, value in os.environ.items()
        if name not in dropped and not name.startswith("_BAKE_")
    }
    ours = {**sandbox.env, "TERM": "xterm-256color", "PYTHONUTF8": "1"}
    return {**kept, **ours}


class Round:
    # one planned call of run() in a program of its own, and what stops it
    def __init__(self, plan: Plan, folder: Path, sandbox: StartupSandbox) -> None:
        self.plan, self.folder = plan, folder
        # outside the checkout, whose own environment bake would run in
        shutil.copytree(NESTED, folder / "nested", ignore=shutil.ignore_patterns("__pycache__"))
        bake = str(sandbox.bakefile.command("bake"))
        told = {**dataclasses.asdict(plan), "bake": bake}
        (folder / "plan.json").write_text(json.dumps(told), encoding="utf-8")
        self.payload = _payload(plan.size)
        (folder / "payload").write_bytes(self.payload)
        self.session = Session(
            [str(sandbox.bakefile.python), str(PROGRAM), str(folder)],
            env=_environment(sandbox),
            cwd=folder,
            pipes=plan.pipes,
        )

    def play(self) -> list[str]:
        with self.session:
            is_ready = partial(self._has, "ready")
            if not self.session.until(lambda: is_ready() or self.session.ended(), timeout=60):
                return ["the program did not start"]
            stopped_at = self._stop()
            hangs = self._wait()
            left = [] if hangs else self._left()
            self.session.read_the_rest()
            found = faults(self.plan, self._outcome(stopped_at, left, hangs=hangs))
            kill(self._of_this_round())
            return found

    def _has(self, name: str) -> bool:
        return (self.folder / name).exists()

    def _all_have(self, sign: str) -> bool:
        return all(self._has(f"{name}.{sign}") for name in self.plan.names)

    def _is_back(self) -> bool:
        return self._has("report.json") or self.session.ended()

    def _stop(self) -> float:
        plan, session = self.plan, self.session
        if plan.unread:
            # the line with the command can fill a terminal by itself: the command would never start
            session.until(lambda: self._all_have("started") or self._is_back(), timeout=30)
            session.reads = False
        if plan.timeout is not None:
            session.until(self._is_back, timeout=plan.timeout)
            return 0
        if plan.moment != "start":
            sign = "wrote" if plan.moment == "mid" and not plan.only_floods else "started"
            session.until(lambda: self._all_have(sign) or self._is_back(), timeout=30)
        session.until(self._is_back, timeout=plan.delay)
        stopped_at = time.monotonic()
        if plan.cause.endswith("ctrl-c"):
            self._ctrl_c()
        else:
            number = signal.SIGTERM if plan.cause == "sigterm" else signal.SIGALRM
            session.signal(number)
        if plan.cause == "two-ctrl-c":
            session.until(session.ended, timeout=plan.second_delay)
            self._ctrl_c()
        return stopped_at

    def _wait(self) -> str:
        # what hangs, or nothing
        if self.session.until(self._is_back, timeout=LIMIT):
            self.session.reads = True
            if self.session.until(self.session.ended, timeout=LIMIT):
                return ""
            hangs = "the program, after the call was back"
        else:
            hangs = "the call"
        # its threads write where they are
        self.session.signal(signal.SIGUSR1)
        time.sleep(0.5)
        return hangs

    def _ctrl_c(self) -> None:
        # a full terminal takes no key either
        if self.plan.unread:
            self.session.signal_group(signal.SIGINT)
        else:
            self.session.press_ctrl_c()

    def _of_this_round(self) -> dict[int, str]:
        return processes(str(self.folder))

    def _left(self) -> list[str]:
        left = left_running(self._of_this_round, within=1)
        started = self.folder / "a.started"
        if self.plan.stops_alone and self.plan.nest:
            left = {pid: line for pid, line in left.items() if " job " in line}
        elif self.plan.stops_alone and started.exists():
            left = {pid: line for pid, line in left.items() if pid == int(started.read_text())}
        return list(left.values())

    def _outcome(self, stopped_at: float, left: list[str], *, hangs: str) -> Outcome:
        report: dict[str, Any] | None = None
        if self._has("report.json"):
            report = json.loads((self.folder / "report.json").read_bytes())
        wrote = self.folder / "a.wrote"
        if self.plan.timeout is not None and report is not None:
            stopped_at = report["began"] + self.plan.timeout
        return Outcome(
            code=self.session.code,
            report=report,
            hangs=hangs,
            left=left,
            stopped_at=stopped_at,
            wrote_at=float(wrote.read_text()) if wrote.exists() else None,
            ended_itself=any(self._has(f"{name}.over") for name in self.plan.names),
            is_terminal_changed=self.session.settings() != self.session.settings_before,
            payload=self.payload,
            out=bytes(self.session.text["out"]),
            terminal=bytes(self.session.text["tty"]),
        )

    def told(self) -> str:
        parts = [f"plan {self.plan}", f"exit code {self.session.code}"]
        for name in ("report.json", "stacks"):
            if self._has(name):
                parts.append(f"{name} {(self.folder / name).read_text(encoding='utf-8')}")
        return "\n".join([*parts, self.session.shown()])


def play(seed: str, folder: Path, sandbox: StartupSandbox) -> str:
    # what went wrong, or nothing
    played = Round(make(seed), folder / re.sub(r"\W", "_", seed), sandbox)
    found = played.play()
    told = "\n".join([f"{seed}: {'; '.join(found)}", played.told()]) if found else ""
    shutil.rmtree(played.folder)
    return told
