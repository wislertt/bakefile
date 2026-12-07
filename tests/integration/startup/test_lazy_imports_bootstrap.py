import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from _bake_launcher import lazy_imports


# the re-invocation passes the module source with -c, so these run it the same way
def _run_bootstrap(tmp_path: Path, cli_source: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "fake_cli.py").write_text(textwrap.dedent(cli_source), encoding="utf-8")
    bootstrap = Path(lazy_imports.__file__).read_text(encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(tmp_path)}
    env.pop("PYTHON_LAZY_IMPORTS", None)
    return subprocess.run(
        [sys.executable, "-P", "-c", bootstrap, "fake_cli"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_bootstrap_signals_a_cli_that_fails_before_the_bakefile_loads(tmp_path: Path) -> None:
    result = _run_bootstrap(
        tmp_path,
        """\
        import missing_dependency_of_bake

        missing_dependency_of_bake.main()
        """,
    )

    assert result.returncode == lazy_imports.EXIT_BAKEFILE_NOT_LOADED
    assert "No module named 'missing_dependency_of_bake'" in result.stderr


def test_bootstrap_keeps_the_exit_code_of_a_cli_that_fails_after_the_bakefile_loads(
    tmp_path: Path,
) -> None:
    # imported inside the task, as a deferred import on 3.15 or an in-function one before it
    result = _run_bootstrap(
        tmp_path,
        """\
        import sys
        import types

        sys.modules["bakefile"] = types.ModuleType("bakefile")
        print("task started", flush=True)
        import missing_dependency_of_bake

        missing_dependency_of_bake.main()
        """,
    )

    assert result.returncode == 1
    assert result.stdout == "task started\n"
    assert "No module named 'missing_dependency_of_bake'" in result.stderr


@pytest.mark.parametrize("code", [0, 1, 2, 3])
def test_bootstrap_passes_a_task_exit_code_through(tmp_path: Path, code: int) -> None:
    result = _run_bootstrap(
        tmp_path,
        f"""\
        import sys
        import types

        sys.modules["bakefile"] = types.ModuleType("bakefile")
        raise SystemExit({code})
        """,
    )

    assert result.returncode == code
    assert result.stderr == ""
