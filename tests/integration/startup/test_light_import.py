import json
import os
import subprocess
import sys
from importlib import import_module

import pytest

import bake
import bake.ui
import bake.utils
from tests.utils.startup_trace import EAGER_IMPORTS, needs_lazy_imports

HEAVY = ["asyncio", "loguru", "pydantic", "pydantic_core", "pydantic_settings", "rich", "typer"]

LIGHT_STATEMENTS = [
    "import bake",
    "import bake.ui",
    "import bake.ui.logger",
    "import bake.utils",
    "from bake import LogKey, parse_bake_log, setup_logging, style, unwrap",
    "from bake.utils.constants import ENV__BAKE_NESTED, INTERNAL_ENV_PREFIX",
    "import bake.utils._concurrency",
    "import bake.utils._sigterm",
    "from bake import run",
    "from bake.ui import run",
    "import bake.ui.run.core",
    "import bake.ui.run.main",
    "import bake.ui.plain_lines",
    "import bake.utils.environment",
]


ALL_LAZY = {"PYTHON_LAZY_IMPORTS": "all"}

IMPORT_MODES = [
    pytest.param(EAGER_IMPORTS, id="eager"),
    pytest.param(ALL_LAZY, id="all_lazy", marks=needs_lazy_imports),
]


def _run_fresh(code: str, mode: dict[str, str] = EAGER_IMPORTS) -> str:
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **mode},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("statement", LIGHT_STATEMENTS)
def test_loads_no_heavy_module(statement: str) -> None:
    loaded = json.loads(
        _run_fresh(f"{statement}\nimport json, sys\nprint(json.dumps([*sys.modules]))")
    )

    assert "bake" in loaded
    assert [name for name in HEAVY if name in loaded] == []


@pytest.mark.parametrize(
    ("package", "name"),
    [
        (package.__name__, name)
        for package in (bake, bake.ui, bake.utils)
        for name in sorted(package.__all__)
    ],
)
def test_public_name_imports_first_in_a_fresh_interpreter(package: str, name: str) -> None:
    _run_fresh(
        f"from {package} import {name}\nimport {package}\n"
        f"assert {name} is getattr({package}, {name!r})"
    )


# `bake.ui.run` as an attribute is the function, so only `sys.modules` holds the package
@pytest.mark.parametrize("name", sorted(import_module("bake.ui.run").__all__))
def test_public_name_of_the_run_folder_imports_first_in_a_fresh_interpreter(name: str) -> None:
    _run_fresh(
        f"from bake.ui.run import {name}\nimport sys\n"
        f"assert {name} is getattr(sys.modules['bake.ui.run'], {name!r})"
    )


@pytest.mark.parametrize("mode", IMPORT_MODES)
@pytest.mark.parametrize(
    "before",
    [
        "",
        "import bake.ui.run",
        "import bake.ui.run.main",
        "import bake.ui.run.core",
        "from bake.ui.run import RunError\nRunError",
        "from bake import run",
        "from bake.ui.run.main import run as loaded\nloaded",
        "import bake.cli.bake",
    ],
)
def test_run_of_bake_ui_is_the_function_whatever_loaded_first(
    before: str, mode: dict[str, str]
) -> None:
    _run_fresh(
        f"{before}\nimport bake.ui\nfrom bake import run as public\nfrom bake.ui import run\n"
        "import types\n"
        "assert isinstance(run, types.FunctionType) and run is public is bake.ui.run",
        mode,
    )


@pytest.mark.parametrize("mode", IMPORT_MODES)
def test_unwrap_of_bake_utils_is_the_function_after_the_one_of_bake(mode: dict[str, str]) -> None:
    _run_fresh(
        "from bake import unwrap as public\nassert public(1) == 1\n"
        "from bake.utils import unwrap\nassert unwrap(1) == 1",
        mode,
    )


@pytest.mark.parametrize("mode", IMPORT_MODES)
@pytest.mark.parametrize("before", ["", "import bake.ui.run", "from bake.ui import run\nrun"])
def test_run_of_bake_ui_can_be_patched_and_comes_back(before: str, mode: dict[str, str]) -> None:
    _run_fresh(
        f"{before}\nfrom types import FunctionType\nfrom unittest import mock\nimport bake.ui\n"
        "for _ in range(2):\n"
        "    with mock.patch('bake.ui.run') as fake:\n"
        "        import bake.ui.run.main\n"
        "        assert bake.ui.run is fake\n"
        "    assert isinstance(bake.ui.run, FunctionType)",
        mode,
    )


@pytest.mark.parametrize("mode", IMPORT_MODES)
def test_threads_that_use_run_first_at_once_all_get_the_function(mode: dict[str, str]) -> None:
    _run_fresh(
        "import threading\nfrom concurrent.futures import ThreadPoolExecutor\n"
        "from types import FunctionType\nimport bake\nimport bake.ui\n"
        "gate = threading.Barrier(8)\n"
        "def use(number):\n"
        "    gate.wait()\n"
        "    return bake.ui.run if number % 2 else bake.run\n"
        "with ThreadPoolExecutor(8) as pool:\n"
        "    found = set(pool.map(use, range(8)))\n"
        "assert len(found) == 1 and isinstance(found.pop(), FunctionType)",
        mode,
    )


@pytest.mark.parametrize(
    "path",
    [
        *(f"bake.{name}" for name in ("bakebook", "cli", "manage", "ui", "utils")),
        *(f"bake.ui.{name}" for name in ("console", "logger", "look", "params", "style")),
        "bake.ui.summary",
        "bake.utils.settings",
    ],
)
def test_a_plain_import_of_bake_still_reaches_its_parts(path: str) -> None:
    _run_fresh(
        f"import bake\nimport bake.ui\nimport bake.utils\nassert {path}.__name__ == {path!r}"
    )


@pytest.mark.parametrize("package", ["bake", "bake.utils"])
def test_a_patch_during_the_first_use_of_the_settings_does_not_stay(package: str) -> None:
    _run_fresh(
        f"import bake\nimport bake.utils\nfrom unittest import mock\n"
        "with mock.patch('bake.utils.settings.bake_settings') as fake:\n"
        f"    assert {package}.bake_settings is fake\n"
        f"assert {package}.bake_settings is bake.utils.settings.bake_settings"
    )


@pytest.mark.parametrize(
    ("package", "name", "module"),
    [
        ("bake", "Bakebook", "bake.bakebook.bakebook"),
        ("bake.ui", "console", "bake.ui.console"),
        ("bake.ui", "run", "bake.ui.run"),
        ("bake.utils", "bake_settings", "bake.utils.settings"),
    ],
)
def test_an_attribute_error_inside_a_lazy_module_is_shown(
    package: str, name: str, module: str
) -> None:
    said = _run_fresh(
        "import importlib, traceback\nreal = importlib.import_module\n"
        "def broken(name, package=None):\n"
        f"    if name == {module!r}:\n"
        "        raise AttributeError('the real cause')\n"
        "    return real(name, package)\n"
        "importlib.import_module = broken\n"
        "try:\n"
        f"    from {package} import {name}\n"
        "except Exception:\n"
        "    print(traceback.format_exc())"
    )

    assert "the real cause" in said
