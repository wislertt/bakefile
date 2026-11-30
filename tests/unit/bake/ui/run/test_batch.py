import importlib
import os
import re
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import typer

from bake import strip_ansi
from bake.ui.run.batch import (
    CliTask,
    CliTaskRunner,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    spawn_env,
)

# Import the module (not the re-exported classes) so monkeypatch can patch its globals.
rc = importlib.import_module("bake.ui.run.batch")

Outputs = dict[str, tuple[list[str], int]]
TIME = r"\d+\.\ds"


def fake_commands(monkeypatch: pytest.MonkeyPatch, outputs: Outputs | None = None) -> list[dict]:
    # Hands the runner each output line while the command "runs", then its exit code.
    calls: list[dict] = []

    def _run_lines(cmd, *, on_line, cwd=None, env=None, **_):
        calls.append({"cmd": cmd, "cwd": cwd, "env": env})
        lines, code = (outputs or {}).get(cmd[0], ([], 0))
        for line in lines:
            on_line(line)
        return code

    monkeypatch.setattr(rc, "run_lines", _run_lines)
    return calls


def fake_sequential_run(
    monkeypatch: pytest.MonkeyPatch, failing: set[str] | None = None
) -> list[dict]:
    calls: list[dict] = []

    def _run(cmd, **kwargs):
        calls.append({"cmd": cmd, **kwargs})
        return subprocess.CompletedProcess(cmd, int(cmd[0] in (failing or set())), None, None)

    monkeypatch.setattr(rc, "run", _run)
    return calls


def task(name: str) -> CliTask:
    return CliTask(name=name, command=[name])


def printed(capsys: pytest.CaptureFixture) -> list[str]:
    captured = capsys.readouterr()
    return strip_ansi(captured.out + captured.err).splitlines()


class _SpyExecutor(ThreadPoolExecutor):
    _captured_max_workers: int | None = None

    def __init__(self, max_workers=None):
        type(self)._captured_max_workers = max_workers
        super().__init__(max_workers=max_workers)


class TestParallelResultLines:
    def test_passing_entries_print_one_result_line_each(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"alpha": (["hidden"], 0)})

        ParallelCliTaskRunner([task("alpha"), task("b")], max_workers=1).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✓ alpha  {TIME}", lines[0])
        assert re.fullmatch(rf"✓ b      {TIME}", lines[1])
        assert "hidden" not in "\n".join(lines)

    def test_failed_entry_prints_its_output_under_a_gutter_in_written_order(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"boom": (["out", "err from stderr", "out again"], 3)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("boom")]).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✗ boom  exit 3  {TIME}", lines[0])
        assert lines[1:4] == ["  │ out", "  │ err from stderr", "  │ out again"]

    def test_failure_output_comes_right_after_its_line_before_later_entries(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": (["first"], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a"), task("b")], max_workers=1).run()

        lines = printed(capsys)
        assert lines[0].startswith("✗ a")
        assert lines[1] == "  │ first"
        assert lines[2].startswith("✓ b")

    def test_progress_line_shows_its_last_state(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"a": (["10%\r50%\r100%"], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a")]).run()

        assert "  │ 100%" in printed(capsys)

    def test_no_start_lines(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)

        ParallelCliTaskRunner([task("a")]).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"✓ a  {TIME}", lines[0])
        assert len(lines) == 3  # result, blank, summary

    def test_show_fail_output_false_keeps_a_failure_to_one_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"boom": (["out blob"], 3)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("boom")], show_fail_output=False).run()

        assert "out blob" not in "\n".join(printed(capsys))

    def test_show_success_output_prints_a_passing_entry_output(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"ok": (["out blob", "err blob"], 0)})

        ParallelCliTaskRunner([task("ok")], show_success_output=True).run()

        lines = printed(capsys)
        assert lines[0].startswith("✓ ok")
        assert lines[1:3] == ["  │ out blob", "  │ err blob"]


class TestParallelSummary:
    def test_all_pass_prints_one_summary_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch)

        assert ParallelCliTaskRunner([task("a"), task("b")]).run() is None

        lines = printed(capsys)
        assert lines[-2] == ""
        assert re.fullmatch(rf"2 passed in {TIME}", lines[-1])

    def test_lists_only_failed_names_with_exit_codes(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"b": ([], 2), "c": ([], 5)})

        with pytest.raises(typer.Exit) as exc:
            ParallelCliTaskRunner([task("a"), task("b"), task("c")], max_workers=1).run()

        assert exc.value.exit_code == 1
        lines = printed(capsys)
        assert re.fullmatch(rf"1 passed, 2 failed in {TIME}", lines[-3])
        assert lines[-2:] == ["  ✗ b (exit 2)", "  ✗ c (exit 5)"]

    def test_show_summary_false_drops_it_and_still_exits_1(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"boom": ([], 1)})

        with pytest.raises(typer.Exit) as exc:
            ParallelCliTaskRunner([task("boom")], show_summary=False).run()

        assert exc.value.exit_code == 1
        lines = printed(capsys)
        assert len(lines) == 1
        assert lines[0].startswith("✗ boom")

    def test_entries_sharing_a_name_are_counted_apart(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_commands(monkeypatch, {"b": ([], 2)})
        tasks = [CliTask("dup", ["a"]), CliTask("dup", ["b"]), CliTask("dup", ["c"])]

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner(tasks, max_workers=1).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"2 passed, 1 failed in {TIME}", lines[-2])
        assert lines[-1] == "  ✗ dup (exit 2)"


class TestParallelFailFast:
    def test_fail_fast_starts_no_task_after_a_failure_and_counts_skipped(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_commands(monkeypatch, {"a": ([], 1)})
        runner = ParallelCliTaskRunner(
            [task("a"), task("b"), task("c")], max_workers=1, fail_fast=True
        )

        with pytest.raises(typer.Exit):
            runner.run()

        assert [c["cmd"] for c in calls] == [["a"]]
        assert re.fullmatch(rf"0 passed, 1 failed, 2 skipped in {TIME}", printed(capsys)[-2])

    def test_without_fail_fast_runs_every_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_commands(monkeypatch, {"a": ([], 1), "b": ([], 1)})

        with pytest.raises(typer.Exit):
            ParallelCliTaskRunner([task("a"), task("b")], max_workers=1).run()

        assert sorted(c["cmd"][0] for c in calls) == ["a", "b"]


class TestParallelRun:
    def test_forwards_cwd_and_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_commands(monkeypatch)

        ParallelCliTaskRunner(
            [CliTask(name="t", command=["c"], cwd="d", env={"VIRTUAL_ENV": ""})]
        ).run()

        assert calls == [{"cmd": ["c"], "cwd": "d", "env": {"VIRTUAL_ENV": ""}}]

    def test_completed_in_input_order(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_commands(monkeypatch)
        runner = ParallelCliTaskRunner([task(f"t{i}") for i in range(3)])

        runner.run()
        runner.run()

        assert [c.task.name for c in runner.completed] == ["t0", "t1", "t2"]

    def test_empty_batch_passes(self, capsys: pytest.CaptureFixture) -> None:
        ParallelCliTaskRunner([]).run()

        assert re.fullmatch(rf"0 passed in {TIME}", printed(capsys)[-1])

    def test_default_max_workers_clamped_to_task_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_commands(monkeypatch)
        monkeypatch.setattr(rc, "ThreadPoolExecutor", _SpyExecutor)

        ParallelCliTaskRunner([task("a"), task("b")]).run()

        assert _SpyExecutor._captured_max_workers == 2

    def test_explicit_max_workers_clamped_to_task_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_commands(monkeypatch)
        monkeypatch.setattr(rc, "ThreadPoolExecutor", _SpyExecutor)

        ParallelCliTaskRunner([task("a"), task("b"), task("c")], max_workers=10).run()

        assert _SpyExecutor._captured_max_workers == 3


@pytest.mark.skipif(sys.platform == "win32", reason="SIGINT to self is POSIX only")
class TestParallelCtrlC:
    def test_kills_running_entries_and_returns_at_once(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        killed = threading.Event()
        child = object()
        monkeypatch.setattr(rc, "_kill_process_tree", lambda proc: proc is child and killed.set())

        def _run_lines(_cmd, *, on_line, on_start, **_):
            on_start(child)
            on_line("working")
            os.kill(os.getpid(), signal.SIGINT)
            killed.wait(5)
            return -15

        monkeypatch.setattr(rc, "run_lines", _run_lines)
        start = time.monotonic()

        with pytest.raises(KeyboardInterrupt):
            ParallelCliTaskRunner([task("a")]).run()

        assert killed.is_set()
        assert time.monotonic() - start < 2
        assert printed(capsys) == []


class TestDryRun:
    @pytest.mark.parametrize("runner_cls", [ParallelCliTaskRunner, SequentialCliTaskRunner])
    def test_prints_one_start_line_per_entry_and_no_summary(
        self,
        runner_cls: type[CliTaskRunner],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ) -> None:
        calls = fake_commands(monkeypatch)
        calls += fake_sequential_run(monkeypatch)
        tasks = [CliTask("examples/a", ["bake", "lint"]), CliTask("b", "bake test -x")]

        assert runner_cls(tasks, dry_run=True).run() is None

        assert calls == []
        assert printed(capsys) == ["● examples/a  $ bake lint", "● b           $ bake test -x"]


class TestSequential:
    def test_runs_in_order_streaming_raw_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_sequential_run(monkeypatch)

        SequentialCliTaskRunner(
            [CliTask(name=f"t{i}", command=[f"cmd{i}"], cwd=f"cwd{i}") for i in range(3)]
        ).run()

        assert [c["cmd"] for c in calls] == [["cmd0"], ["cmd1"], ["cmd2"]]
        assert [c["cwd"] for c in calls] == ["cwd0", "cwd1", "cwd2"]
        assert all(c["stream"] and not c["capture_output"] and not c["check"] for c in calls)

    def test_forwards_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_sequential_run(monkeypatch)

        SequentialCliTaskRunner([CliTask(name="t", command=["c"], env={"VIRTUAL_ENV": ""})]).run()

        assert calls[0]["env"] == {"VIRTUAL_ENV": ""}

    def test_frames_each_entry_with_a_start_line_and_a_result_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_sequential_run(monkeypatch)
        tasks = [CliTask("examples/a", ["a", "lint"]), CliTask("b", "b test -x")]

        SequentialCliTaskRunner(tasks, show_summary=False).run()

        lines = printed(capsys)
        assert lines[0] == "● examples/a  $ a lint"
        assert re.fullmatch(rf"✓ examples/a  {TIME}", lines[1])
        assert lines[2] == "● b           $ b test -x"
        assert re.fullmatch(rf"✓ b           {TIME}", lines[3])
        assert len(lines) == 4
        assert all(c["echo"] is False for c in calls)

    def test_failed_entry_gets_an_exit_code_and_no_replayed_output(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("b")], show_summary=False).run()

        lines = printed(capsys)
        assert lines[0] == "● b  $ b"
        assert re.fullmatch(rf"✗ b  exit 1  {TIME}", lines[1])
        assert len(lines) == 2

    def test_prints_no_old_status_lines(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")]).run()

        out = "\n".join(printed(capsys))
        assert not any(old in out for old in ("[START]", "[SUCCESS]", "[ERROR]", "Running", "─"))

    def test_takes_the_new_summary(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit) as exc:
            SequentialCliTaskRunner([task("a"), task("b")]).run()

        assert exc.value.exit_code == 1
        lines = printed(capsys)
        assert re.fullmatch(rf"1 passed, 1 failed in {TIME}", lines[-2])
        assert lines[-1] == "  ✗ b (exit 1)"

    def test_entries_sharing_a_name_are_counted_apart(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"b"})
        tasks = [CliTask("dup", ["a"]), CliTask("dup", ["b"]), CliTask("dup", ["c"])]

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner(tasks).run()

        lines = printed(capsys)
        assert re.fullmatch(rf"2 passed, 1 failed in {TIME}", lines[-2])
        assert lines[-1] == "  ✗ dup (exit 1)"

    def test_fail_fast_starts_no_task_after_a_failure(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        calls = fake_sequential_run(monkeypatch, failing={"b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b"), task("c")], fail_fast=True).run()

        assert [c["cmd"] for c in calls] == [["a"], ["b"]]
        assert "1 passed, 1 failed, 1 skipped" in "\n".join(printed(capsys))

    def test_without_fail_fast_runs_every_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_sequential_run(monkeypatch, failing={"a", "b"})

        with pytest.raises(typer.Exit):
            SequentialCliTaskRunner([task("a"), task("b")]).run()

        assert [c["cmd"] for c in calls] == [["a"], ["b"]]

    def test_show_summary_false_still_exits_1(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        fake_sequential_run(monkeypatch, failing={"boom"})

        with pytest.raises(typer.Exit) as exc:
            SequentialCliTaskRunner([task("boom")], show_summary=False).run()

        assert exc.value.exit_code == 1
        assert "failed in" not in "\n".join(printed(capsys))


class TestCliTaskRunnerBase:
    def test_base_run_tasks_raises_not_implemented(self) -> None:
        with pytest.raises(NotImplementedError):
            CliTaskRunner([task("a")]).run()


class TestSpawnEnv:
    def test_no_args_clears_virtual_env_only(self) -> None:
        assert spawn_env() == {"VIRTUAL_ENV": ""}

    def test_clears_virtual_env_by_default(self) -> None:
        assert spawn_env("some/dir") == {"VIRTUAL_ENV": ""}

    def test_no_path_key_when_not_prepend(self) -> None:
        assert "PATH" not in spawn_env("proj")

    def test_prepend_venv_prepends_child_bin(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PATH", "/usr/bin:/bin")
        env = spawn_env("proj", prepend_venv=True)

        venv_bin = os.path.join(os.path.abspath("proj"), ".venv", "bin")
        assert env["PATH"] == f"{venv_bin}:/usr/bin:/bin"

    def test_prepend_venv_with_none_cwd_uses_getcwd(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", "/usr/bin")
        monkeypatch.chdir(tmp_path)
        env = spawn_env(prepend_venv=True)

        assert env["PATH"].startswith(str(tmp_path / ".venv" / "bin"))

    def test_prepend_venv_resolves_relative_cwd_to_absolute(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "/usr/bin")
        env = spawn_env(tmp_path, prepend_venv=True)

        assert env["PATH"].startswith(str(tmp_path / ".venv" / "bin"))
        assert not str(tmp_path / ".venv" / "bin").startswith(".")
