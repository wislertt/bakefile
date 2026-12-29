# Stdlib only and self-contained: the re-invocation runs this file's source with -c.
# not signal: its own imports would still be open to a lost Ctrl-C
import _signal  # ty: ignore[import-not-found]
import os
import sys

# user imports stay eager: lazy ones fail off sys.path, lose import-time commands, skip the uv sync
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
        "pathspec",
        "pydantic",
        "pydantic_core",
        "pydantic_settings",
        "pygments",
        "rich",
        "shellingham",
        "tenacity",
        "typer",
        "typing_extensions",
        "typing_inspection",
        "uv",
        "win32_setctime",
        "yaml",
        "zerv",
    }
)

# os is always loaded from the stdlib folder; sysconfig costs an import and points into venvs
_STDLIB_DIR = os.path.normcase(os.path.dirname(os.__file__)) + os.sep
_SITE_PACKAGES = "site-packages" + os.sep
_stdlib_importers: dict[str, bool] = {}

# outside the codes of click (1, 2), bake (127, 130), sysexits (64 to 78), shells and signals (126+)
# a task exiting 86 reads as this signal and reports 1: the accepted cost of a stdlib-only signal
EXIT_BAKEFILE_NOT_LOADED = 86
# bake.bakebook.get.load_module registers the user's bakefile under this name before running it
BAKEFILE_MODULE = "bakefile"


def defers(importer: str, _name: str, _fromlist: object = None) -> bool:
    top = importer.partition(".")[0]
    if top in PACKAGES:
        return True
    if top not in sys.stdlib_module_names:
        return False
    found = _stdlib_importers.get(importer)
    if found is None:
        module = sys.modules.get(importer)
        if module is None:
            return False
        found = _stdlib_importers[importer] = _loaded_from_stdlib(module)
    return found


def _loaded_from_stdlib(module: object) -> bool:
    # a user's sibling named like a stdlib module (tabnanny.py) is user code, so it stays eager
    path = getattr(module, "__file__", None)
    if not isinstance(path, str):
        # builtin and frozen modules have no file
        return True
    path = os.path.normcase(path)
    return path.startswith(_STDLIB_DIR) and not path[len(_STDLIB_DIR) :].startswith(_SITE_PACKAGES)


def enable() -> None:
    if sys.version_info >= (3, 15):
        # a user's PYTHON_LAZY_IMPORTS or -X lazy_imports (normal forces eager) keeps its mode
        if "PYTHON_LAZY_IMPORTS" not in os.environ and "lazy_imports" not in sys._xoptions:
            sys.set_lazy_imports_filter(defers)
            sys.set_lazy_imports("all")


class SystemCtrlC:
    # Python can drop a KeyboardInterrupt inside its import code, but not the end of the process
    def __enter__(self) -> None:
        self._was_python = sys.platform != "win32" and (
            _signal.getsignal(_signal.SIGINT) is _signal.default_int_handler
        )
        if self._was_python:
            self._set(_signal.SIG_DFL)

    def __exit__(self, *_error: object) -> None:
        if self._was_python:
            self._set(_signal.default_int_handler)

    def _set(self, handler: object) -> None:
        try:
            _signal.signal(_signal.SIGINT, handler)
        except ValueError:
            # only the main thread may set it
            self._was_python = False


def import_cli(cli_module: str) -> None:
    with SystemCtrlC():
        __import__(cli_module, fromlist=["main"])
        # the first name that main uses, still lazy on 3.15
        getattr(sys.modules.get(f"{cli_module}.main"), "load_bakefile_object", None)


def defuse_commands(text: str) -> str:
    import re

    # as bake.ui.look.defuse_commands does: bake itself may be what failed to load
    text = re.sub(r"(?m)(^|\r)(?=[^\S\r\n]*::.*?::)", r"\1| ", text)
    return text.replace("##[", "## [")


def _guard_traceback() -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    import contextlib
    import io
    import types

    hook = sys.excepthook

    def guarded(
        kind: type[BaseException], error: BaseException, trace: types.TracebackType | None
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as held:
            hook(kind, error, trace)
        sys.stderr.write(defuse_commands(held.getvalue()))

    sys.excepthook = guarded


def unwrap(error: BaseException) -> BaseException:
    # a lazy import wraps what is raised while it resolves, a Ctrl-C too
    while isinstance(error, ImportError) and error.__cause__ is not None:
        error = error.__cause__
    return error


def is_interrupt(error: BaseException) -> bool:
    return isinstance(unwrap(error), KeyboardInterrupt)


def main(argv: list[str]) -> None:
    try:
        enable()
        import_cli(argv[1])
        import runpy

        runpy.run_module(argv.pop(1), run_name="__main__", alter_sys=True)
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as e:
        if is_interrupt(e):
            raise SystemExit(130) from None
        # the interpreter prints a raised one through the same hook
        _guard_traceback()
        if BAKEFILE_MODULE in sys.modules:
            raise
        sys.excepthook(type(e), e, e.__traceback__)
        raise SystemExit(EXIT_BAKEFILE_NOT_LOADED) from None


# runs only as the -c bootstrap in the re-invoked process, which coverage does not trace
if __name__ == "__main__":  # pragma: no cover
    main(sys.argv)
