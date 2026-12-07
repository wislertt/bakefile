import os
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from _bake_launcher import lazy_imports
from tests.utils.startup_trace import LAZY_IMPORTS, needs_lazy_imports


@pytest.mark.parametrize(
    "importer",
    [
        "bake",
        "bake.cli.bake.main",
        "bakelib.spaces.python",
        "_bake_launcher.cli",
        "typer.main",
        "pydantic_settings.sources",
        "zerv",
        "json.decoder",
        "__main__",
    ],
)
def test_defers_imports_made_by_bake_its_dependencies_and_the_standard_library(
    importer: str,
) -> None:
    assert lazy_imports.defers(importer, "anything", None)


@pytest.mark.parametrize("importer", ["bakefile", "helpers", "tasks.deploy", "numpy", "bakery"])
def test_keeps_imports_made_by_the_bakefile_and_other_packages_eager(importer: str) -> None:
    assert not lazy_imports.defers(importer, "anything", None)


@pytest.fixture
def lazy_state() -> Iterator[Callable[[], tuple[str, object]]]:
    def state() -> tuple[str, object]:
        if LAZY_IMPORTS:
            return sys.get_lazy_imports(), sys.get_lazy_imports_filter()
        return "unsupported", None

    yield state
    # enable() changes the whole test process, so put the default back
    if LAZY_IMPORTS:
        sys.set_lazy_imports_filter(None)
        sys.set_lazy_imports("normal")


@needs_lazy_imports
def test_enable_turns_lazy_imports_on_with_the_filter(
    lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHON_LAZY_IMPORTS", raising=False)

    lazy_imports.enable()

    assert lazy_state() == ("all", lazy_imports.defers)


@needs_lazy_imports
@pytest.mark.parametrize("mode", ["normal", "all"])
def test_enable_leaves_lazy_imports_alone_when_the_user_sets_a_mode(
    mode: str, lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHON_LAZY_IMPORTS", mode)

    lazy_imports.enable()

    assert lazy_state() == ("normal", None)


@pytest.mark.skipif(LAZY_IMPORTS, reason="Python 3.15+ has lazy imports")
def test_enable_does_nothing_before_python_3_15(
    lazy_state: Callable[[], tuple[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHON_LAZY_IMPORTS", raising=False)

    lazy_imports.enable()

    assert lazy_state() == ("unsupported", None)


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


@pytest.fixture
def run_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    # forced eager so enable() leaves this test process alone on 3.15
    monkeypatch.setenv("PYTHON_LAZY_IMPORTS", "normal")
    monkeypatch.syspath_prepend(str(tmp_path))
    # other tests may leave a loaded bakefile behind, which main reads as "already loaded"
    monkeypatch.delitem(sys.modules, lazy_imports.BAKEFILE_MODULE, raising=False)

    def run(cli_source: str) -> None:
        (tmp_path / "fake_cli_in_process.py").write_text(
            textwrap.dedent(cli_source), encoding="utf-8"
        )
        lazy_imports.main(["-c", "fake_cli_in_process"])

    yield run
    sys.modules.pop("fake_cli_in_process", None)
    sys.modules.pop(lazy_imports.BAKEFILE_MODULE, None)


def test_main_signals_a_cli_that_fails_before_the_bakefile_loads(
    run_main: Callable[[str], None], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run_main("import missing_dependency_of_bake\n")

    assert exit_info.value.code == lazy_imports.EXIT_BAKEFILE_NOT_LOADED
    assert "No module named 'missing_dependency_of_bake'" in capsys.readouterr().err


def test_main_raises_the_error_of_a_cli_that_fails_after_the_bakefile_loads(
    run_main: Callable[[str], None],
) -> None:
    with pytest.raises(ModuleNotFoundError, match="missing_dependency_of_bake"):
        run_main(
            """\
            import sys
            import types

            sys.modules["bakefile"] = types.ModuleType("bakefile")
            import missing_dependency_of_bake
            """
        )


def test_main_passes_a_task_exit_code_through(run_main: Callable[[str], None]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run_main("raise SystemExit(3)\n")

    assert exit_info.value.code == 3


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
