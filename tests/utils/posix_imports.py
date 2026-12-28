import ast
from collections.abc import Iterable, Mapping

# the standard library's modules that Windows lacks
POSIX_ONLY = frozenset(
    {"fcntl", "grp", "posix", "pty", "pwd", "readline", "resource", "syslog", "termios", "tty"}
)


def _stops_on_windows(statement: ast.If) -> bool:
    return "allow_module_level=True" in ast.unparse(statement)


# what importing the module imports on Windows
def _imports_on_windows(body: Iterable[ast.stmt]) -> set[str]:
    found: set[str] = set()
    for statement in body:
        match statement:
            case ast.If(test=test, body=then, orelse=other):
                condition = ast.unparse(test)
                if condition == "sys.platform == 'win32'":
                    found |= _imports_on_windows(then)
                    if _stops_on_windows(statement):
                        return found
                elif condition == "sys.platform != 'win32'":
                    found |= _imports_on_windows(other)
                elif condition != "TYPE_CHECKING":
                    found |= _imports_on_windows([*then, *other])
            case ast.Import(names=names):
                found |= {name.name for name in names}
            case ast.ImportFrom(module=str(module), names=names, level=0):
                found |= {module, *(f"{module}.{name.name}" for name in names)}
            case ast.Try(body=tried) | ast.With(body=tried) | ast.ClassDef(body=tried):
                found |= _imports_on_windows(tried)
    return found


# the modules, by dotted name, whose import fails on Windows, directly or through another one
def fail_on_windows(sources: Mapping[str, str]) -> set[str]:
    imports = {
        name: _imports_on_windows(ast.parse(source).body) for name, source in sources.items()
    }
    failing: set[str] = set()
    while more := {
        name
        for name, imported in imports.items()
        if name not in failing and imported & (POSIX_ONLY | failing)
    }:
        failing |= more
    return failing
