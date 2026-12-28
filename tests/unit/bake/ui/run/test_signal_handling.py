# a runner without the shared Ctrl-C handling leaves its commands running, or prints a traceback
import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import _bake_launcher
import bake
import bakelib

SOURCES = [Path(package.__file__).parent for package in (_bake_launcher, bake, bakelib)]
SETS_HANDLERS = {
    "_bake_launcher/reinvoke.py::_child_signals",
    "bake/ui/run/stopping.py::_Recorder._put_back",
    "bake/ui/run/stopping.py::_Recorder.open",
    "bake/utils/_sigterm.py::_restore_in_forked_child",
    "bake/utils/_sigterm.py::sigterm_interrupts",
}
# function that starts threads -> why it may
STARTS_THREADS = {
    "bake/ui/run/core.py::execute": "it records every ask while its thread runs",
    "bake/ui/run/output.py::Reader": "it only reads output, and `execute` records every ask",
    "bake/ui/run/output.py::feed": "its thread only writes input",
    "bake/ui/run/step.py::_Ending": "its thread only prints how a step ended",
    "bake/ui/run/window.py::Folded.close": "its thread only erases the live rows",
    "bake/ui/run/workers.py::_Crew._run_jobs": "its caller records every ask while they run",
    "bake/ui/run/workers.py::workers": "it records every ask while its thread runs",
}


def _functions(body: list[ast.stmt], prefix: str = "") -> Iterator[tuple[str, ast.stmt]]:
    # a nested function counts as part of the one around it
    for node in body:
        if isinstance(node, ast.ClassDef):
            yield from _functions(node.body, f"{prefix}{node.name}.")
        else:
            yield prefix + getattr(node, "name", "<module>"), node


def _scan(source: str) -> tuple[set[str], set[str]]:
    sets_handlers, starts_threads = set(), set()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            bases = {ast.unparse(base).rpartition(".")[2] for base in node.bases}
            if "Thread" in bases:
                starts_threads.add(node.name)
    for name, function in _functions(tree.body):
        calls = {ast.unparse(n.func) for n in ast.walk(function) if isinstance(n, ast.Call)}
        if calls & {"signal.signal", "signal"}:
            sets_handlers.add(name)
        called = {call.rpartition(".")[2] for call in calls}
        if called & {"ThreadPoolExecutor", "Thread"}:
            starts_threads.add(name)
    return sets_handlers, starts_threads


def test_only_the_shared_code_handles_signals() -> None:
    sets_handlers, starts_threads = set(), set()
    for path in (path for source in SOURCES for path in source.rglob("*.py")):
        name = path.relative_to(Path(bake.__file__).parents[1]).as_posix()
        found = _scan(path.read_text(encoding="utf-8"))
        sets_handlers |= {f"{name}::{function}" for function in found[0]}
        starts_threads |= {f"{name}::{function}" for function in found[1]}
    assert sets_handlers == SETS_HANDLERS, "use `execute` or `workers`, or update the list"
    assert starts_threads == STARTS_THREADS.keys(), "run them through `workers`, or update the list"


@pytest.mark.parametrize("start", ["ThreadPoolExecutor()", "threading.Thread(target=work)"])
def test_the_scan_catches_a_runner_of_its_own(start: str) -> None:
    assert _scan(f"def go():\n    signal.signal(2, stop)\n    {start}") == ({"go"}, {"go"})


def test_the_scan_catches_a_thread_class() -> None:
    assert _scan("class Go(threading.Thread):\n    pass") == (set(), {"Go"})
