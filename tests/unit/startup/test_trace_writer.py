import json
import os
import subprocess
import sys
from pathlib import Path

from tests.utils.startup_trace import TRACE_ENV, read_trace

_WRITE_EVERY_KIND = (
    "import sys; before = set(sys.modules); from _bake_launcher import trace;"
    " trace.phase('p'); trace.subprocess_started(['uv', 'python', 'find'], 'uv');"
    " trace.resolved(None, 'bakebook', '.'); trace.handover('in_process'); trace.command_start();"
    " loaded = set(sys.modules) - before;"
    " extra = sorted(m for m in loaded"
    " if m.partition('.')[0] not in sys.stdlib_module_names | {'_bake_launcher'});"
    " import json; print(json.dumps(extra))"
)


def _run(env: dict[str, str], cwd: Path) -> list[str]:
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("_BAKE_") and not k.startswith("COVERAGE_")
    }
    result = subprocess.run(
        [sys.executable, "-c", _WRITE_EVERY_KIND],
        env={**base, **env},
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_trace_off_writes_nothing_and_loads_only_stdlib(tmp_path: Path) -> None:
    assert _run({}, tmp_path) == []
    assert list(tmp_path.iterdir()) == []


def test_trace_on_loads_only_stdlib(tmp_path: Path) -> None:
    assert _run({TRACE_ENV: str(tmp_path / "trace.jsonl")}, tmp_path) == []


def test_trace_tells_first_and_reinvoked_processes_apart(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"
    _run({TRACE_ENV: str(trace_file)}, tmp_path)
    _run({TRACE_ENV: str(trace_file), "_BAKE_REINVOKED": "1"}, tmp_path)

    lines = read_trace(trace_file)
    by_role = {
        role: [line for line in lines if line["role"] == role] for role in ("first", "reinvoked")
    }
    assert [line["event"] for line in by_role["first"]] == [
        "phase",
        "subprocess",
        "resolved",
        "handover",
        "command_start",
    ]
    assert len(by_role["reinvoked"]) == 5
    assert len({line["pid"] for line in by_role["first"]}) == 1
    assert {line["pid"] for line in by_role["first"]}.isdisjoint(
        line["pid"] for line in by_role["reinvoked"]
    )
