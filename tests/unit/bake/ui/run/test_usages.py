import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from bake import Context, console, run
from bake.steps.runner import StepRunOptions
from bake.ui.run import (
    CliTask,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    run_lines,
    run_script,
    run_uv,
)
from tests.utils.run_usages import CALLS, MEET, OPTIONS, unplanned_pairs

ROOT = Path(__file__).parents[5]
TABLE = "tests/utils/run_usages.py"
REAL: dict[str, Callable[..., Any]] = {
    "run_script": run_script,
    "ctx.run": Context.run,
    "ctx.run_script": Context.run_script,
    "run_uv": run_uv,
    "run_lines": run_lines,
    "console.step": console.step,
    "ctx.step": Context.step,
    "ParallelCliTaskRunner": ParallelCliTaskRunner,
    "SequentialCliTaskRunner": SequentialCliTaskRunner,
    "CliTask": CliTask,
    "stepped steps": StepRunOptions,
}


def _parameters(call: Callable[..., Any]) -> set[str]:
    named = inspect.signature(call).parameters.values()
    return {p.name for p in named if p.kind is not p.VAR_KEYWORD} - {"self"}


def test_every_option_of_run_has_a_test_and_a_word_on_each_other_option() -> None:
    options = _parameters(run) - {"cmd"}

    assert options == set(OPTIONS), f"give each option of run() its row in OPTIONS of {TABLE}"
    assert unplanned_pairs(options) == [], (
        f"in {TABLE}, name the test of each pair in MEET, or say why an option is `alone`"
    )
    assert {name for pair in MEET for name in pair} <= options


@pytest.mark.parametrize("name", sorted(CALLS.keys() | REAL.keys()))
def test_every_parameter_of_a_call_has_a_test(name: str) -> None:
    assert _parameters(REAL[name]) == set(CALLS[name]), (
        f"name the test of each parameter of {name} in CALLS of {TABLE}"
    )


def test_every_test_the_table_names_exists() -> None:
    named = {option.test for option in OPTIONS.values()} | set(MEET.values())
    named |= {test for tests in CALLS.values() for test in tests.values()}
    texts = {file: (ROOT / file).read_text(encoding="utf-8") for file, _ in _split(named)}

    assert [
        f"{file}::{test}" for file, test in _split(named) if f"def {test}(" not in texts[file]
    ] == []


def _split(tests: set[str]) -> list[tuple[str, str]]:
    return [(file, name) for file, _, name in (test.partition("::") for test in sorted(tests))]
