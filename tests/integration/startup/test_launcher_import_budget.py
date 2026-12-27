import json
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

LAUNCHER_MODULES = [
    "_bake_launcher.cli",
    "_bake_launcher.handover",
    "_bake_launcher.inline",
    "_bake_launcher.options",
    "_bake_launcher.output",
    "_bake_launcher.reinvoke",
    "_bake_launcher.resolution",
    "_bake_launcher.script_env_cleanup",
    "_bake_launcher.script_env_deletion",
    "_bake_launcher.script_envs",
    "_bake_launcher.settings",
    "_bake_launcher.target_python",
    "_bake_launcher.trace",
    "_bake_launcher.uv",
]

# compares against the modules site and .pth files already loaded at startup
_NEW_MODULES = """
import importlib, json, sys
before = set(sys.modules)
importlib.import_module(sys.argv[1])
new = sorted(set(sys.modules) - before)
print(json.dumps({name: getattr(sys.modules[name], "__file__", None) for name in new}))
"""

_STDLIB_DIRS = {Path(sysconfig.get_path(key)).resolve() for key in ("stdlib", "platstdlib")}


def _is_stdlib(name: str, file: str | None) -> bool:
    if name.partition(".")[0] in sys.stdlib_module_names:
        return True
    # private helpers such as 3.15's _missing_stdlib_info are not in stdlib_module_names
    return file is not None and Path(file).resolve().parent in _STDLIB_DIRS


@pytest.mark.parametrize("module", LAUNCHER_MODULES)
def test_launcher_module_loads_only_the_standard_library(module: str) -> None:
    result = subprocess.run(
        [sys.executable, "-I", "-c", _NEW_MODULES, module],
        capture_output=True,
        text=True,
        check=True,
    )
    loaded: dict[str, str | None] = json.loads(result.stdout)

    assert module in loaded
    outside = [
        name
        for name, file in loaded.items()
        if name.partition(".")[0] != "_bake_launcher" and not _is_stdlib(name, file)
    ]
    assert outside == []
