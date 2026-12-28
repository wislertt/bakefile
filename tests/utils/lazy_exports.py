import ast
from pathlib import Path
from types import ModuleType


def type_checking_block(package: ModuleType) -> list[ast.stmt]:
    tree = ast.parse(Path(str(package.__file__)).read_text(encoding="utf-8"))
    return next(
        node.body
        for node in tree.body
        if isinstance(node, ast.If) and ast.unparse(node.test) == "TYPE_CHECKING"
    )


def type_checking_names(package: ModuleType) -> set[str]:
    names = set()
    for node in type_checking_block(package):
        if isinstance(node, ast.ImportFrom):
            names |= {alias.asname or alias.name for alias in node.names}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def real_import(package: ModuleType, name: str) -> object:
    imports = [node for node in type_checking_block(package) if isinstance(node, ast.ImportFrom)]
    node, alias = next(
        (node, alias)
        for node in imports
        for alias in node.names
        if (alias.asname or alias.name) == name
    )
    statement = ast.Module(
        body=[ast.ImportFrom(module=node.module, names=[alias], level=0)], type_ignores=[]
    )
    namespace: dict[str, object] = {}
    exec(compile(ast.fix_missing_locations(statement), "<type-checking>", "exec"), namespace)
    return namespace[name]
