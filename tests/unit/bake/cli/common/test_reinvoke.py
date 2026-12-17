import importlib
from pathlib import Path
from typing import NamedTuple
from unittest.mock import patch

import pytest
import typer

from _bake_launcher.lazy_imports import EXIT_BAKEFILE_NOT_LOADED as NOT_LOADED
from bake.cli.common import reinvocation
from bake.cli.common.reinvocation import _reinvoke_with_detected_python, detect_target_python
from bake.ui.logger.capsys import strip_ansi
from bake.utils import ENV__BAKE_REINVOKED, settings


class SubprocessCall(NamedTuple):
    args: list[str]
    env: dict[str, str]


@pytest.fixture
def subprocess_mock(monkeypatch: pytest.MonkeyPatch):
    """Mock subprocess.run to capture calls and prevent actual execution."""
    calls = []

    def fake_run(args, env=None, cwd=None):
        _ = cwd
        calls.append(SubprocessCall(args=args, env=env or {}))
        return type("CompletedProcess", (), {"returncode": 0})()

    monkeypatch.setattr("_bake_launcher.reinvoke.subprocess.run", fake_run)
    return calls


@pytest.mark.parametrize(
    "marker_set, detected_python, current_python, should_reinvoke",
    [
        # Marker already set - skip reinvocation
        (True, Path("/venv/bin/python"), Path("/usr/bin/python3"), False),
        # Marker not set, Python differs - should reinvoke
        (False, Path("/venv/bin/python"), Path("/usr/bin/python3"), True),
        # Marker not set, Python same - skip reinvocation
        (False, Path("/usr/bin/python3"), Path("/usr/bin/python3"), False),
    ],
)
def test_reinvoke_with_detected_python(
    marker_set: bool,
    detected_python: Path,
    current_python: Path,
    should_reinvoke: bool,
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if marker_set:
        monkeypatch.setenv(ENV__BAKE_REINVOKED, "1")
    else:
        monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=detected_python),
        patch("sys.executable", str(current_python)),
    ):
        if should_reinvoke:
            with pytest.raises(SystemExit) as exc_info:
                _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")
            assert exc_info.value.code == 0
        else:
            _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert len(subprocess_mock) == (1 if should_reinvoke else 0)

    if should_reinvoke:
        call = subprocess_mock[0]
        assert call.args[0] == str(detected_python)
        assert call.args[1:3] == ["-P", "-c"]
        assert call.args[4] == "bake.cli.bake"
        assert call.env.get(ENV__BAKE_REINVOKED) == "1"


def test_reinvoke_graceful_degradation_on_error(
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that errors in find_python_path don't crash the process."""
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)

    with patch("bake.manage.find_python.find_python_path", side_effect=Exception("Failed")):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert len(subprocess_mock) == 0


@pytest.mark.parametrize("inline", [True, False], ids=["inline header", "project"])
def test_a_failed_sync_stops_bake_only_for_an_inline_bakefile(
    inline: bool,
    tmp_path: Path,
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text('# /// script\n# dependencies = ["bakefile"]\n# ///\n' if inline else "")

    with patch("bake.manage.find_python.find_python_path", side_effect=typer.Exit(2)):
        if inline:
            with pytest.raises(SystemExit) as exc_info:
                reinvocation._reinvoke_with_detected_python(bakefile, cli_module="bake.cli.bake")
            assert exc_info.value.code == 2
        else:
            reinvocation._reinvoke_with_detected_python(bakefile, cli_module="bake.cli.bake")

    assert len(subprocess_mock) == 0


def test_an_inline_header_without_bakefile_stops_bake(
    tmp_path: Path,
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text('# /// script\n# dependencies = ["rich"]\n# ///\n')

    with pytest.raises(SystemExit) as exc_info:
        reinvocation._reinvoke_with_detected_python(bakefile, cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(subprocess_mock) == 0
    err = " ".join(strip_ansi(capfd.readouterr().err).split())
    assert "'bakefile' dependency is missing" in err
    assert "Run 'bakefile add-inline' to fix." in err


def test_reinvoke_keyboard_interrupt_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that KeyboardInterrupt during subprocess.run exits with code 130 (SIGINT)."""
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)

    def fake_run_raises_keyboard_interrupt(args, env=None, cwd=None):
        _ = args, env, cwd
        raise KeyboardInterrupt()

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run_raises_keyboard_interrupt),
    ):
        with pytest.raises(SystemExit) as exc_info:
            _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")
        assert exc_info.value.code == 130  # Standard SIGINT exit code (128 + 2)


def test_reinvoke_failed_child_with_broken_env_prints_hint(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Child re-invoke fails AND env cannot import CLI module -> actionable hint on stderr."""
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)

    def fake_run_fails(args, env=None, cwd=None):
        _ = args, env, cwd
        return type("CompletedProcess", (), {"returncode": 1})()

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run_fails),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(
            Path("/home/me/.config/bake/bakefile.py"), cli_module="bake.cli.bake"
        )

    assert exc_info.value.code == 1
    err = strip_ansi(capsys.readouterr().err)
    # str(Path(...)): output renders via Path str(), separator differs on Windows
    assert str(Path("/venv/bin/python")) in err
    assert f"uv sync --script {Path('/home/me/.config/bake/bakefile.py')}" in err


def test_reinvoke_failed_child_with_healthy_env_no_hint(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Child re-invoke fails but env is healthy -> no remediation hint, exit code preserved."""
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)

    def fake_run_fails(args, env=None, cwd=None):
        _ = args, env, cwd
        return type("CompletedProcess", (), {"returncode": 1})()

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=True),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run_fails),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    err = strip_ansi(capsys.readouterr().err)
    assert "broken" not in err


def _run_cli_returning(*codes: int) -> tuple[list[str], object]:
    pythons: list[str] = []
    remaining = list(codes)

    def fake_run(args, env=None, cwd=None):
        _ = env, cwd
        pythons.append(args[0])
        return type("CompletedProcess", (), {"returncode": remaining.pop(0)})()

    return pythons, fake_run


def test_reinvoke_resyncs_a_broken_env_and_runs_once_more(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    pythons, fake_run = _run_cli_returning(NOT_LOADED, 0)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch(
            "bake.manage.find_python.resync_script_env", return_value=Path("/healed/bin/python")
        ) as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 0
    resync.assert_called_once_with(Path("bakefile.py"), Path("/venv/bin/python"), "bake.cli.bake")
    assert pythons == [str(Path("/venv/bin/python")), str(Path("/healed/bin/python"))]
    assert "Re-invoked CLI failed" not in strip_ansi(capsys.readouterr().err)


def test_reinvoke_prints_the_hint_when_the_resync_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    pythons, fake_run = _run_cli_returning(NOT_LOADED)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("bake.manage.find_python.resync_script_env", return_value=None),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(pythons) == 1
    assert "uv sync --script bakefile.py" in strip_ansi(capsys.readouterr().err)


def test_reinvoke_never_reruns_a_failed_task_in_a_healthy_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    pythons, fake_run = _run_cli_returning(2)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=True),
        patch("bake.manage.find_python.resync_script_env") as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 2
    assert len(pythons) == 1
    resync.assert_not_called()


def test_reinvoke_never_reruns_a_task_that_failed_in_a_broken_env(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    pythons, fake_run = _run_cli_returning(1)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("bake.manage.find_python.resync_script_env") as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(pythons) == 1
    resync.assert_not_called()
    assert "uv sync --script bakefile.py" in strip_ansi(capsys.readouterr().err)


def test_reinvoke_reports_a_cli_failure_in_a_healthy_env_as_exit_code_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
    importlib.reload(settings)
    importlib.reload(reinvocation)
    pythons, fake_run = _run_cli_returning(NOT_LOADED)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=True),
        patch("bake.manage.find_python.resync_script_env") as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.run", fake_run),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(pythons) == 1
    resync.assert_not_called()


def test_detect_target_python_switch_when_differs() -> None:
    detected = Path("/venv/bin/python")
    with (
        patch("bake.manage.find_python.find_python_path", return_value=detected),
        patch("sys.executable", "/usr/bin/python3"),
    ):
        result = detect_target_python(Path("bakefile.py"))
    assert result.status == "switch"
    assert result.python == detected


def test_detect_target_python_unified_when_same() -> None:
    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/usr/bin/python3")),
        patch("sys.executable", "/usr/bin/python3"),
    ):
        result = detect_target_python(Path("bakefile.py"))
    assert result.status == "unified"
    assert result.python == Path("/usr/bin/python3")


def test_detect_target_python_no_project_python_on_error() -> None:
    with (
        patch("bake.manage.find_python.find_python_path", side_effect=Exception("Failed")),
        patch("sys.executable", "/usr/bin/python3"),
    ):
        result = detect_target_python(Path("bakefile.py"))
    assert result.status == "no_project_python"
    assert result.python is None


def test_detect_target_python_no_bakefile_when_missing() -> None:
    with patch("sys.executable", "/usr/bin/python3"):
        result = detect_target_python(Path("/nonexistent/bakefile.py"))
    assert result.status == "no_bakefile"
    assert result.python is None


@pytest.mark.parametrize("inline", [True, False], ids=["inline header", "project"])
def test_detect_target_python_stops_on_a_failed_inline_sync(inline: bool, tmp_path: Path) -> None:
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text('# /// script\n# dependencies = ["bakefile"]\n# ///\n' if inline else "")

    with patch("bake.manage.find_python.find_python_path", side_effect=typer.Exit(2)):
        if inline:
            with pytest.raises(typer.Exit):
                detect_target_python(bakefile)
        else:
            assert detect_target_python(bakefile).status == "no_project_python"
