# text from outside (a file name, an error) must reach the output through a guarded print
import ast
from pathlib import Path

import pytest

import bake
import bakelib

SOURCES = [Path(bake.__file__).parent, Path(bakelib.__file__).parent]
GUARDS = {"bake/ui/console.py", "bake/ui/look.py", "bake/ui/rows.py"}
# file and function -> why its print may stay raw
ALLOWED = {
    "bake/_typer_compat.py::print_help_panel": "a panel around text already defused",
    "bake/cli/bakefile/env.py::_env_print": "a value a script reads, so it stays exact",
    "bake/cli/bakefile/env.py::env": "click's help",
    "bake/cli/bakefile/export.py::_export": "values a shell or a file reads, so they stay exact",
    "bake/cli/bakefile/find_python.py::find_python": "a path a script reads, so it stays exact",
    "bake/cli/bakefile/run.py::run": "click's help",
    "bake/cli/common/app.py::show_help_if_no_command": "click's help",
    "bake/cli/common/exception_handler.py::typer_exception_handler": "click's fixed 'Aborted!'",
    "bake/cli/common/obj.py::_print_bakebook_error": "a traceback inside guarded_stderr",
    "bake/samples/simple.py::hello": "a user's bakefile, which prints as given",
    "bake/ui/run/step.py::_print_marker": "bake's own group lines, their title escaped",
    "bake/ui/run/step_batch.py::_print_whole_line": "group lines, and lines the gutter defused",
    "bake/ui/summary.py::_echo": "lines the summary defused before it cut or wrapped them",
    "bakelib/bakebooks/misc/clean.py::_remove_running_venv": "a guarded row, held until the end",
    "bakelib/bakebooks/secret/secret.py::secret_get": "a value a script reads, so it stays exact",
    "bakelib/refreshable_cache/utils.py::_read_hidden": "a prompt, only on a terminal",
    "bakelib/spaces/base/_tools.py::tools": "JSON a script reads, so it stays exact",
}


def _is_print(call: ast.Call) -> bool:
    match call.func:
        case ast.Name(id="print" | "echo"):
            return True
        case ast.Attribute(value=ast.Name(id="console" | "typer" | "click"), attr="echo"):
            return True
        case ast.Attribute(attr="print"):
            return True
        case ast.Attribute(value=ast.Attribute(attr="stdout" | "stderr"), attr="write"):
            return True
    return False


def _is_fixed(call: ast.Call) -> bool:
    # a literal or a CONSTANT holds no outside text; `style` only colours one
    names = [n.id for arg in call.args for n in ast.walk(arg) if isinstance(n, ast.Name)]
    return all(name.isupper() or name == "style" for name in names)


def _raw_prints(node: ast.AST, function: str = "") -> set[str]:
    if isinstance(node, ast.FunctionDef):
        function = node.name
    found = {function} if isinstance(node, ast.Call) and _is_print(node) else set()
    if found and isinstance(node, ast.Call) and _is_fixed(node):
        found = set()
    return found.union(*(_raw_prints(child, function) for child in ast.iter_child_nodes(node)))


def test_every_print_of_outside_text_is_guarded() -> None:
    found = {
        f"{name}::{function}"
        for source in SOURCES
        for path in source.rglob("*.py")
        if (name := path.relative_to(source.parent).as_posix()) not in GUARDS
        for function in _raw_prints(ast.parse(path.read_text(encoding="utf-8")))
    }
    assert found - ALLOWED.keys() == set(), "print it with bake.ui.rows.echo_line"
    assert ALLOWED.keys() - found == set(), "no longer prints raw: drop its entry"


@pytest.mark.parametrize(
    ("source", "caught"),
    [
        ("console.echo(name)", True),
        ('console.echo(f"Removed {name}")', True),
        ("console.err.print(row)", True),
        ("typer.echo(text)", True),
        ("print(text)", True),
        ("sys.stderr.write(text)", True),
        ("echo_line(name)", False),
        ("console.info(name)", False),
        ('console.echo("No checks.")', False),
        ("console.echo(NO_CHECKS, stderr=not dry_run)", False),
    ],
)
def test_the_scan_catches_a_raw_print(source: str, caught: bool) -> None:
    assert bool(_raw_prints(ast.parse(source))) is caught
