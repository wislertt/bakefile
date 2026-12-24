# text from outside (a file name, an error) must reach the output through a guarded print
import ast
from pathlib import Path

import pytest

import _bake_launcher
import bake
import bakelib

SOURCES = [Path(package.__file__).parent for package in (_bake_launcher, bake, bakelib)]
GUARDS = {"bake/ui/console.py", "bake/ui/look.py", "bake/ui/rows.py"}
# file and call, without its options -> why that print may stay raw
ALLOWED = {
    "_bake_launcher/lazy_imports.py::sys.stderr.write(defuse_commands(held.getvalue()))": (
        "defused by the launcher's own guard"
    ),
    "_bake_launcher/output.py::console.print(line)": "defused in GitHub Actions, just before",
    "_bake_launcher/output.py::sys.stderr.write(line + '\\n')": "never runs in GitHub Actions",
    "bake/_typer_compat.py::rich_utils._get_rich_console().print(panel)": (
        "a panel around text already defused"
    ),
    "bake/cli/bakefile/env.py::console.echo(_format_shell_value(value))": (
        "a value a script reads, so it stays exact"
    ),
    "bake/cli/bakefile/env.py::typer.echo(ctx.get_help())": "click's help",
    "bake/cli/bakefile/export.py::console.echo(content)": (
        "values a shell or a file reads, so they stay exact"
    ),
    "bake/cli/bakefile/find_python.py::console.echo(python_path.as_posix())": (
        "a path a script reads, so it stays exact"
    ),
    "bake/cli/bakefile/run.py::typer.echo(ctx.get_help())": "click's help",
    "bake/cli/bakefile/which.py::typer.echo(acc.plain)": (
        "paths a script reads, so they stay exact"
    ),
    "bake/cli/common/app.py::console.echo(ctx.get_help())": "click's help",
    "bake/cli/common/debug_command.py::rich_utils.rich_format_error(ClickException(told))": (
        "inside guarded_stderr"
    ),
    "bake/cli/common/exception_handler.py::echo(gettext('Aborted!'))": "click's fixed 'Aborted!'",
    "bake/cli/common/exception_handler.py::typer.rich_utils.rich_format_error(e)": (
        "inside guarded_stderr"
    ),
    "bake/cli/common/obj.py::console.err.print(Traceback.from_exception("
    "type(exc_to_show), exc_to_show, exc_to_show.__traceback__))": "inside guarded_stderr",
    "bake/cli/utils/version.py::typer.echo(raw)": (
        "a version and path a script reads, so they stay exact"
    ),
    "bake/samples/simple.py::console.echo(f'Hello {name}!')": (
        "a user's bakefile, which prints as given"
    ),
    "bake/ui/run/step.py::console.err.print(marker)": "bake's own group lines, their title escaped",
    "bake/ui/run/step_batch.py::console.err.print("
    "Text(text.plain) if console.err.no_color else text)": (
        "group lines, and lines the gutter defused"
    ),
    "bake/ui/summary.py::console.echo(text)": (
        "lines the summary defused before it cut or wrapped them"
    ),
    "bakelib/bakebooks/misc/clean.py::sys.stdout.write(removed.get())": (
        "a guarded row, held until the end"
    ),
    "bakelib/bakebooks/secret/secret.py::typer.echo(value.encode())": (
        "a value a script reads, so it stays exact"
    ),
    "bakelib/refreshable_cache/utils.py::typer.echo(f'{MARK_PASTES}{prompt}')": (
        "a prompt, only on a terminal"
    ),
    "bakelib/spaces/base/_tools.py::console.echo(to_json_text(tools, indent=2))": (
        "JSON a script reads, so it stays exact"
    ),
    "bakelib/spaces/base/_versioning.py::typer.echo(str(self._version))": (
        "a version a script reads, so it stays exact"
    ),
}


def _is_print(call: ast.Call) -> bool:
    match call.func:
        case ast.Name(id="print" | "echo" | "secho" | "rich_format_error"):
            return True
        case ast.Attribute(value=ast.Name(id="console" | "typer" | "click"), attr="echo" | "secho"):
            return True
        case ast.Attribute(attr="print" | "rich_format_error"):
            return True
        case ast.Attribute(value=ast.Attribute(attr="stdout" | "stderr"), attr="write"):
            return True
    return False


def _said(call: ast.Call) -> list[ast.expr]:
    return [*call.args, *(kw.value for kw in call.keywords if kw.arg == "message")]


def _is_fixed(call: ast.Call) -> bool:
    # a literal or a CONSTANT holds no outside text; `style` only colours one
    names = [n.id for arg in _said(call) for n in ast.walk(arg) if isinstance(n, ast.Name)]
    return all(name.isupper() or name == "style" for name in names)


def _raw_prints(source: str) -> set[str]:
    return {
        ast.unparse(ast.Call(func=node.func, args=_said(node), keywords=[]))
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and _is_print(node) and not _is_fixed(node)
    }


def test_every_print_of_outside_text_is_guarded() -> None:
    found = {
        f"{name}::{call}"
        for source in SOURCES
        for path in source.rglob("*.py")
        if (name := path.relative_to(source.parent).as_posix()) not in GUARDS
        for call in _raw_prints(path.read_text(encoding="utf-8"))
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
        ("typer.echo(message=text)", True),
        ("typer.secho(text)", True),
        ("click.secho(message=text)", True),
        ("rich_utils.rich_format_error(error)", True),
        ("echo_line(name)", False),
        ("console.info(name)", False),
        ('console.echo("No checks.")', False),
        ("console.echo(NO_CHECKS, stderr=not dry_run)", False),
    ],
)
def test_the_scan_catches_a_raw_print(source: str, caught: bool) -> None:
    assert bool(_raw_prints(source)) is caught
