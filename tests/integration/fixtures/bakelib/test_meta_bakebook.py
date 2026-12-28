import json
import re
import textwrap
from pathlib import Path

import pytest

from bake.ui import run
from bake.ui.look import ASCII_MARKS, UNICODE_MARKS
from bake.utils.settings import ENV__BAKE_CONCURRENCY_BUDGET

ROOT_BAKEFILE = """
from bakelib import ForeachCommand, MetaBakebook, SubBakebook

bakebook = MetaBakebook(
    sub_bakebooks=[SubBakebook("a", env_vars={"GREETING": "from-root"}), "b"],
    foreach_commands={
        name: ForeachCommand() for name in ["stamp", "remark", "boom", "only-a", "check"]
    },
)
"""

SUB_BAKEFILE = """
import json
import os
import sys
import time
from pathlib import Path

from bake import Bakebook, Step, Steps, Warn, command
from bake.steps.runner import run_stepped


def fail_if_marked() -> None:
    if Path("check-fails").exists():
        raise SystemExit(2)


class LeafBakebook(Bakebook):
    @command()
    def check(self) -> None:
        steps = {
            "ruff": Step(lambda: None),
            "ty": Step(lambda: Warn("2 issues")),
            "mypy": Step(fail_if_marked),
        }
        run_stepped(self.ctx, "check", lambda: Steps(steps), fail_fast=False)

    @command()
    def stamp(self, note: str = "") -> None:
        start = time.time()
        time.sleep(1)
        record = {"start": start, "end": time.time(), "greeting": os.environ.get("GREETING")}
        record["budget"] = os.environ.get("{budget_variable}")
        Path("stamp.json").write_text(json.dumps({**record, "note": note}))

    @command()
    def remark(self) -> None:
        self.ctx.summary.info(f"remark from {Path.cwd().name}")

    @command()
    def boom(self) -> None:
        Path("boom.txt").write_text("ran")
        if Path("fail").exists():
            print("first out", flush=True)
            print("then err", file=sys.stderr, flush=True)
            print("last out", flush=True)
            raise SystemExit(3)
{extra}

bakebook = LeafBakebook()
"""

ONLY_A = """
    @command()
    def only_a(self) -> None:
        pass
"""


@pytest.fixture
def monorepo(tmp_path: Path, isolate_virtual_env: None) -> Path:
    _ = isolate_virtual_env
    (tmp_path / "bakefile.py").write_text(textwrap.dedent(ROOT_BAKEFILE))
    for name, extra in [("a", ONLY_A), ("b", "")]:
        (tmp_path / name).mkdir()
        text = SUB_BAKEFILE.replace("{extra}", extra)
        (tmp_path / name / "bakefile.py").write_text(
            text.replace("{budget_variable}", ENV__BAKE_CONCURRENCY_BUDGET)
        )
    return tmp_path


def bake(root: Path, *args: str) -> int:
    return run(["bake", *args], cwd=root, check=False, capture_output=True).returncode


def bake_output(root: Path, *args: str) -> str:
    result = run(["bake", *args], cwd=root, check=False, capture_output=True)
    # Python ends its lines with \r\n on Windows, and a capture keeps them
    return (result.stdout + result.stderr).replace("\r\n", "\n")


def stamp(root: Path, sub: str) -> dict:
    return json.loads((root / sub / "stamp.json").read_text())


def overlaps(first: dict, second: dict) -> bool:
    return first["start"] < second["end"] and second["start"] < first["end"]


def _unprefixed(line: str, prefixes: list[str]) -> str:
    for prefix in prefixes:
        line = line.removeprefix(prefix)
    return line


def test_foreach_runs_each_sub_bakebook_in_its_own_bake_process(monorepo: Path) -> None:
    # Parallel by default, forwarding args and per-SubBakebook env vars
    assert bake(monorepo, "foreach", "stamp", "--note", "hi") == 0
    a, b = stamp(monorepo, "a"), stamp(monorepo, "b")
    assert overlaps(a, b)
    assert (a["greeting"], b["greeting"]) == ("from-root", None)
    assert a["note"] == b["note"] == "hi"

    # -c 1 runs one SubBakebook at a time
    assert bake(monorepo, "foreach", "-c", "1", "stamp") == 0
    assert not overlaps(stamp(monorepo, "a"), stamp(monorepo, "b"))
    assert stamp(monorepo, "a")["budget"] == stamp(monorepo, "b")["budget"] == "1"

    # --include / --exclude pick SubBakebooks by path (=* dodges Windows arg expansion)
    (monorepo / "a" / "stamp.json").unlink()
    (monorepo / "b" / "stamp.json").unlink()
    assert bake(monorepo, "foreach", "--include=*", "--exclude", "b", "stamp") == 0
    assert (monorepo / "a" / "stamp.json").exists()
    assert not (monorepo / "b" / "stamp.json").exists()

    # A SubBakebook missing the command fails like any failure
    assert bake(monorepo, "foreach", "only-a") != 0

    # Without --no-fail-fast no SubBakebook starts after a failure
    (monorepo / "a" / "fail").touch()
    assert bake(monorepo, "foreach", "-c", "1", "boom") != 0
    assert (monorepo / "a" / "boom.txt").exists()
    assert not (monorepo / "b" / "boom.txt").exists()

    # a failed SubBakebook's output keeps stdout and stderr in written order
    output = bake_output(monorepo, "foreach", "boom")
    assert "\x1b" not in output
    assert "\r" not in output
    # on a pty (not Windows) live frames come first, so the last copy is the final output
    # a child whose stdout is not UTF-8 (a Windows pipe before Python 3.15) prints ASCII marks
    gutters = [f"{marks.gutter} " for marks in (UNICODE_MARKS, ASCII_MARKS)]
    lines = [_unprefixed(line.strip(), gutters) for line in output.splitlines()]
    last = len(lines) - 1 - lines[::-1].index("first out")
    assert lines[last : last + 3] == ["first out", "then err", "last out"]
    # it failed outside any step, so the root names it rather than read as a pass
    assert "a: boom failed (exit 3)" in output

    # the root gathers each SubBakebook's summary after every result row, in declared order
    lines = bake_output(monorepo, "foreach", "-c", "1", "remark").splitlines()
    remarks = [i for i, line in enumerate(lines) if "remark from" in line]
    oks = (UNICODE_MARKS.ok, ASCII_MARKS.ok)
    results = [i for i, line in enumerate(lines) if line.startswith(oks)]
    assert [lines[i].split(": ", 1)[1] for i in remarks] == ["remark from a", "remark from b"]
    marks = UNICODE_MARKS if lines[results[-1]].startswith(UNICODE_MARKS.ok) else ASCII_MARKS
    assert [lines[i].split(": ", 1)[0] for i in remarks] == [f"{marks.start} a", f"{marks.start} b"]
    assert results[-1] < remarks[0]


LOCK_ROOT_BAKEFILE = """
from bakelib import ForeachCommand, MetaBakebook

bakebook = MetaBakebook(sub_bakebooks=["a", "b"], foreach_commands={"warm": ForeachCommand()})
"""

LOCK_SUB_BAKEFILE = """
import json
import time
from pathlib import Path

from bake import Bakebook, Step, Steps, command
from bake.steps import machine_lock
from bake.steps.runner import run_stepped

# machine_lock exposes no hook a fixture can inject, so this patches its private wait
_wait = machine_lock._wait


def _marked_wait(*args, **kwargs) -> None:
    Path("waited").touch()
    _wait(*args, **kwargs)


# the lock holder keeps the lock until the other one waits, so the wait never depends on timing
machine_lock._wait = _marked_wait


def fill() -> None:
    start = time.time()
    other = Path("..", "b" if Path.cwd().name == "a" else "a", "waited")
    deadline = time.monotonic() + 120
    while not Path("waited").exists() and not other.exists():
        if time.monotonic() > deadline:
            raise TimeoutError("the other sub-bakebook never waited for the lock")
        time.sleep(0.05)
    Path("fill.json").write_text(json.dumps({"start": start, "end": time.time()}))


class LeafBakebook(Bakebook):
    @command()
    def warm(self) -> None:
        run_stepped(
            self.ctx, "warm", lambda: Steps({"fill": Step(fill, machine_lock="it-cache")})
        )


bakebook = LeafBakebook()
"""


def test_foreach_shows_one_sub_bakebook_waiting_for_the_others_machine_lock(
    tmp_path: Path, isolate_virtual_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = isolate_virtual_env
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    # captured output runs on a pty: without this every redraw of the live rows is counted
    monkeypatch.setenv("TTY_INTERACTIVE", "0")
    (tmp_path / "bakefile.py").write_text(textwrap.dedent(LOCK_ROOT_BAKEFILE))
    for name in ["a", "b"]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "bakefile.py").write_text(textwrap.dedent(LOCK_SUB_BAKEFILE))

    output = bake_output(tmp_path, "foreach", "-v", "warm")

    assert output.count('waiting for machine lock "it-cache"') == 1
    fills = [json.loads((tmp_path / name / "fill.json").read_text()) for name in ["a", "b"]]
    assert not overlaps(*fills)


ENV_ROOT_BAKEFILE = """
from bakelib import ForeachCommand, MetaBakebook, SubBakebook

bakebook = MetaBakebook(
    sub_bakebooks=[SubBakebook("a", envs=["dev", "prod"]), SubBakebook("b", envs=["dev"])],
    foreach_commands={"deploy": ForeachCommand()},
)
"""

ENV_SUB_BAKEFILE = """
from pathlib import Path

from bake import command
from bakelib.bakebooks.environ import EnvBakebook, EnvBakebooks
from bakelib.bakebooks.environ.base import BaseEnv


class LeafBakebook(EnvBakebook[BaseEnv]):
    @command()
    def deploy(self) -> None:
        Path("deployed.txt").write_text(str(self.env))
{classes}

bakebook = LeafBakebooks.get()
"""


def _env_sub_bakebook(envs: list[str]) -> str:
    lines = [
        f"class {env.title()}(LeafBakebook):\n    env: BaseEnv = BaseEnv({env!r})\n" for env in envs
    ]
    attrs = "".join(f"    {env} = {env.title()}()\n" for env in envs)
    classes = (
        "\n\n"
        + "\n\n".join(lines)
        + "\n\nclass LeafBakebooks(EnvBakebooks[LeafBakebook]):\n"
        + attrs
    )
    return ENV_SUB_BAKEFILE.replace("{classes}", classes)


def test_foreach_skips_a_sub_bakebook_without_the_env_and_runs_the_others(
    tmp_path: Path, isolate_virtual_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = isolate_virtual_env
    monkeypatch.setenv("TTY_INTERACTIVE", "0")
    monkeypatch.setenv("ENV", "prod")
    (tmp_path / "bakefile.py").write_text(textwrap.dedent(ENV_ROOT_BAKEFILE))
    for name, envs in [("a", ["dev", "prod"]), ("b", ["dev"])]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "bakefile.py").write_text(_env_sub_bakebook(envs))

    result = run(["bake", "foreach", "deploy"], cwd=tmp_path, check=False, capture_output=True)

    output = (result.stdout or "") + (result.stderr or "")
    assert result.returncode == 0, output
    assert (tmp_path / "a" / "deployed.txt").read_text() == "prod"
    assert not (tmp_path / "b" / "deployed.txt").exists()
    assert "b  skipped (no Env prod)" in output
    assert "1 passed, 1 skipped" in output


def _root_summary(output: str) -> list[str]:
    # the root's run summary follows the batch's count line and one blank line
    lines = [line.rstrip() for line in output.splitlines()]
    count = next(i for i, line in enumerate(lines) if re.match(r"\S \d+ passed", line))
    start = lines.index("", count)
    return [re.sub(r"  \d+\.\d+s$", "  0.0s", line) for line in lines[start + 1 :]]


def test_foreach_gathers_each_sub_bakebook_summary_at_the_root(
    monorepo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # captured output runs on a pty: without this every redraw of the live rows is counted
    monkeypatch.setenv("TTY_INTERACTIVE", "0")
    (monorepo / "a" / "check-fails").touch()
    marks = UNICODE_MARKS if "\u2713" in bake_output(monorepo, "foreach", "stamp") else ASCII_MARKS
    expected = [
        f"{marks.fail} a: check  1 passed, 1 warned, 1 failed  0.0s",
        f"    {marks.fail} mypy (exit 2)",
        f"    {marks.warn} ty",
        f"  {marks.warn} a: ty: 2 issues",
        f"{marks.warn} b: check  2 passed, 1 warned  0.0s",
        f"    {marks.warn} ty",
        f"  {marks.warn} b: ty: 2 issues",
    ]

    for args in [["--no-fail-fast", "check"], ["--no-fail-fast", "-c", "1", "check"]]:
        result = run(["bake", "foreach", *args], cwd=monorepo, check=False, capture_output=True)
        output = (result.stdout or "") + (result.stderr or "")

        # the exit code and the count are the batch's own, as before the roll-up
        assert result.returncode == 1
        assert re.search(rf"^{re.escape(marks.fail)} 1 passed, 1 failed  \d", output, re.MULTILINE)
        assert _root_summary(output) == expected
        # each SubBakebook's own summary is gone from its output: the root prints it once
        assert output.count("2 issues") == 2

    output = bake_output(monorepo, "foreach", "--include", "b", "check")
    assert "a: " not in output
    assert f"{marks.warn} b: ty: 2 issues" in output
