# Stdlib only and self-contained: the re-invocation runs this file's source with -c (ADR 0021).
import os
import sys

# top-level import names of bake, its dependencies (base and lib, with theirs) and the CLI module
PACKAGES = frozenset(
    {
        "__main__",
        "_bake_launcher",
        "annotated_doc",
        "annotated_types",
        "bake",
        "bakelib",
        "beautysh",
        "click",
        "colorama",
        "dotenv",
        "editorconfig",
        "filelock",
        "jaraco",
        "keyring",
        "loguru",
        "markdown_it",
        "mdurl",
        "more_itertools",
        "orjson",
        "pathspec",
        "pydantic",
        "pydantic_core",
        "pydantic_settings",
        "pygments",
        "rich",
        "ruff",
        "shellingham",
        "tenacity",
        "ty",
        "typer",
        "typing_extensions",
        "typing_inspection",
        "uv",
        "yaml",
        "zerv",
    }
)

_DEFERRED = PACKAGES | sys.stdlib_module_names


def defers(importer: str, _name: str, _fromlist: object = None) -> bool:
    return importer.partition(".")[0] in _DEFERRED


def enable() -> None:
    # a user who sets PYTHON_LAZY_IMPORTS or -X lazy_imports (normal forces eager) keeps that mode
    if (
        sys.version_info >= (3, 15)
        and "PYTHON_LAZY_IMPORTS" not in os.environ
        and "lazy_imports" not in sys._xoptions
    ):
        sys.set_lazy_imports_filter(defers)
        sys.set_lazy_imports("all")


if __name__ == "__main__":
    import runpy

    enable()
    runpy.run_module(sys.argv.pop(1), run_name="__main__", alter_sys=True)
