import subprocess
import sys

import pytest

import bakelib


@pytest.mark.parametrize("name", sorted(bakelib.__all__))
def test_public_name_imports_first_in_a_fresh_interpreter(name: str) -> None:
    code = (
        f"from bakelib import {name}\nimport bakelib\nassert {name} is getattr(bakelib, {name!r})"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
