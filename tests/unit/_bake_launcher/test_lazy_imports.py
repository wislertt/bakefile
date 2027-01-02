import signal
import sys
import textwrap
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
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
def fresh_importer_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lazy_imports, "_stdlib_importers", {})


@pytest.mark.usefixtures("fresh_importer_cache")
def test_defers_imports_made_by_a_builtin_stdlib_module() -> None:
    assert lazy_imports.defers("sys", "anything", None)


@pytest.mark.usefixtures("fresh_importer_cache")
def test_keeps_imports_eager_for_a_stdlib_named_importer_that_is_not_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(sys.modules, "tabnanny", raising=False)

    assert not lazy_imports.defers("tabnanny", "anything", None)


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


@pytest.fixture
def run_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    # forced eager so enable() leaves this test process alone on 3.15
    monkeypatch.setenv("PYTHON_LAZY_IMPORTS", "normal")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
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


@pytest.mark.parametrize("in_github", [True, False])
def test_main_prints_a_traceback_that_is_no_live_command_in_github_actions(
    run_main: Callable[[str], None],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    in_github: bool,
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true" if in_github else "")
    with pytest.raises(SystemExit):
        run_main("raise ValueError('a\\n  ::error::x ##[error]y')\n")

    said = "|   ::error::x ## [error]y" if in_github else "  ::error::x ##[error]y"
    assert capsys.readouterr().err.splitlines()[-1] == said


def test_main_runs_the_cli_as_the_main_module(run_main: Callable[[str], None]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run_main("if __name__ == '__main__':\n    raise SystemExit(4)\n")

    assert exit_info.value.code == 4


def test_main_passes_a_task_exit_code_through(run_main: Callable[[str], None]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run_main("raise SystemExit(3)\n")

    assert exit_info.value.code == 3


@pytest.mark.parametrize(
    "cli_source",
    [
        "raise KeyboardInterrupt\n",
        "raise ImportError('lazy import of x') from KeyboardInterrupt()\n",
        "raise ImportError('x') from ImportError('y')\n",
    ],
    ids=["ctrl-c", "ctrl-c in a lazy import", "a real import error"],
)
def test_main_ends_quietly_only_on_ctrl_c(
    run_main: Callable[[str], None], capsys: pytest.CaptureFixture[str], cli_source: str
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run_main(cli_source)

    interrupted = "KeyboardInterrupt" in cli_source
    assert exit_info.value.code == (130 if interrupted else lazy_imports.EXIT_BAKEFILE_NOT_LOADED)
    assert ("Traceback" in capsys.readouterr().err) is not interrupted


def test_system_ctrl_c_leaves_the_handler_alone_off_the_main_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    before = signal.signal(signal.SIGINT, signal.default_int_handler)

    def handler_inside() -> object:
        with lazy_imports.SystemCtrlC():
            return signal.getsignal(signal.SIGINT)

    try:
        with ThreadPoolExecutor(1) as pool:
            assert pool.submit(handler_inside).result() is signal.default_int_handler
        assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    finally:
        signal.signal(signal.SIGINT, before)
