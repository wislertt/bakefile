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
    "bake/ui/run/main.py::_pipe_sigwinch_forwarder",
    "bake/ui/run/main.py::_sigint_handled_by",
    "bake/ui/run/main.py::_sigwinch_forwarder",
    "bake/utils/_sigterm.py::_restore_in_forked_child",
    "bake/utils/_sigterm.py::sigterm_interrupts",
}
# function that starts threads without the guard -> why it may
UNGUARDED = {
    "bake/ui/run/batch.py::_start_workers": "its one caller holds the guard",
    "bake/ui/run/main.py::_kill_all": "its threads kill commands, they run none",
    "bake/ui/run/main.py::_start_feeder": "every way of running that calls it holds the guard",
    "bake/ui/run/splitter.py::OutputSplitter.attach": "its threads only read output",
    "bake/ui/run/waiting.py::_Workers.start": "its one caller, call_together, holds the guard",
}


def _functions(body: list[ast.stmt], prefix: str = "") -> Iterator[tuple[str, ast.stmt]]:
    # a nested function counts as part of the one around it
    for node in body:
        if isinstance(node, ast.ClassDef):
            yield from _functions(node.body, f"{prefix}{node.name}.")
        else:
            yield prefix + getattr(node, "name", "<module>"), node


def _scan(source: str) -> tuple[set[str], set[str]]:
    sets_handlers, unguarded = set(), set()
    for name, function in _functions(ast.parse(source).body):
        calls = {ast.unparse(n.func) for n in ast.walk(function) if isinstance(n, ast.Call)}
        if calls & {"signal.signal", "signal"}:
            sets_handlers.add(name)
        called = {call.rpartition(".")[2] for call in calls}
        if called & {"ThreadPoolExecutor", "Thread"} and "_sigint_guard" not in called:
            unguarded.add(name)
    return sets_handlers, unguarded


def test_only_the_shared_code_handles_signals() -> None:
    sets_handlers, unguarded = set(), set()
    for path in (path for source in SOURCES for path in source.rglob("*.py")):
        name = path.relative_to(Path(bake.__file__).parents[1]).as_posix()
        found = _scan(path.read_text(encoding="utf-8"))
        sets_handlers |= {f"{name}::{function}" for function in found[0]}
        unguarded |= {f"{name}::{function}" for function in found[1]}
    assert sets_handlers == SETS_HANDLERS, "use _sigint_guard, or update the list"
    assert unguarded == UNGUARDED.keys(), "hold _sigint_guard while the threads run"


@pytest.mark.parametrize("start", ["ThreadPoolExecutor()", "threading.Thread(target=work)"])
def test_the_scan_catches_a_runner_without_the_guard(start: str) -> None:
    assert _scan(f"def go():\n    signal.signal(2, stop)\n    {start}") == ({"go"}, {"go"})
    assert _scan(f"def go():\n    with _sigint_guard():\n        {start}") == (set(), set())
