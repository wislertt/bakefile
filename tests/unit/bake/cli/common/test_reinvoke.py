import signal
import venv
from collections.abc import Generator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple
from unittest.mock import patch

import pytest

from _bake_launcher import lazy_imports
from _bake_launcher.lazy_imports import EXIT_BAKEFILE_NOT_LOADED as NOT_LOADED
from _bake_launcher.reinvoke import reinvoke, run_cli
from bake.cli.common.obj import BakefileObject
from bake.cli.common.reinvocation import (
    _reinvoke_with_detected_python,
    detect_target_python,
    restart_after_sync,
)
from bake.ui.logger.capsys import strip_ansi
from bake.utils import ENV__BAKE_PROJECT_SYNCED, ENV__BAKE_REINVOKED, bake_settings
from bake.utils.constants import DEFAULT_BAKEBOOK_NAME, DEFAULT_FILE_NAME
from tests.utils.startup_trace import venv_python


class SubprocessCall(NamedTuple):
    args: list[str]
    env: dict[str, str]


class FakeChild:
    def __init__(self, returncode: int, signals_while_running: Sequence[int] = ()) -> None:
        self.returncode = returncode
        self.signals_while_running = signals_while_running
        self.terminate_calls = 0

    def wait(self) -> int:
        for signum in self.signals_while_running:
            signal.raise_signal(signum)
        return self.returncode

    def terminate(self) -> None:
        self.terminate_calls += 1


@pytest.fixture
def subprocess_mock(monkeypatch: pytest.MonkeyPatch):
    """Mock subprocess.Popen to capture calls and prevent actual execution."""
    calls = []

    def fake_popen(args, env=None, cwd=None, **_):
        _ = cwd
        calls.append(SubprocessCall(args=args, env=env or {}))
        return FakeChild(0)

    # only the launcher's name: script env teardown starts real processes through subprocess
    monkeypatch.setattr("_bake_launcher.reinvoke.subprocess", SimpleNamespace(Popen=fake_popen))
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
    monkeypatch.setattr(bake_settings, "bake_reinvoked", marker_set)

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


@pytest.mark.parametrize("bakefile", ["project/bakefile.py", "link/bakefile.py"])
def test_a_restart_after_a_sync_names_the_real_project_folder(
    bakefile: str,
    subprocess_mock: list[SubprocessCall],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "link").symlink_to(project, target_is_directory=True)
    monkeypatch.chdir(tmp_path)

    restart = restart_after_sync(Path(bakefile), cli_module="bake.cli.bake", cwd=tmp_path)
    with pytest.raises(SystemExit):
        restart()

    assert subprocess_mock[0].env[ENV__BAKE_PROJECT_SYNCED] == str(project.resolve())


def test_a_restart_after_a_sync_runs_on_the_venv_the_sync_made(
    subprocess_mock: list[SubprocessCall], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "")
    child = tmp_path / "child"
    child.mkdir()
    (child / "pyproject.toml").write_text('[project]\nname = "child"\nversion = "0"\n')
    venv.create(tmp_path / ".venv", with_pip=False)

    restart = restart_after_sync(child / "bakefile.py", cli_module="bake.cli.bake", cwd=child)
    venv.create(child / ".venv", with_pip=False)
    with pytest.raises(SystemExit):
        restart()

    [restarted] = subprocess_mock
    assert Path(restarted.args[0]).parent.parent.resolve() == (child / ".venv").resolve()


def test_bake_restarts_once_it_has_synced_a_missing_dependency(
    subprocess_mock: list[SubprocessCall], tmp_path: Path
) -> None:
    bakefile_path = tmp_path / DEFAULT_FILE_NAME
    bakefile_path.write_text("import nonexistent_module\n")
    obj = BakefileObject(
        chdir=tmp_path, file_name=DEFAULT_FILE_NAME, bakebook_name=DEFAULT_BAKEBOOK_NAME
    )
    obj.resolve_bakefile_path()

    with patch("bake.bakebook.get.run_uv") as sync, pytest.raises(SystemExit) as exc_info:
        obj.get_bakebook(allow_missing=False, reinvoke_cli_module="bake.cli.bake")

    assert exc_info.value.code == 0
    sync.assert_called_once()
    [restarted] = subprocess_mock
    assert restarted.args[4] == "bake.cli.bake"
    assert restarted.env[ENV__BAKE_PROJECT_SYNCED] == str(tmp_path.resolve())


def test_bake_restarts_when_the_sync_installs_a_release_without_the_bootstrap_file(
    subprocess_mock: list[SubprocessCall], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Path(lazy_imports.__file__).read_text(encoding="utf-8")
    restart = restart_after_sync(
        tmp_path / DEFAULT_FILE_NAME, cli_module="bake.cli.bake", cwd=tmp_path
    )
    monkeypatch.setattr(lazy_imports, "__file__", str(tmp_path / "removed_by_the_sync.py"))

    with pytest.raises(SystemExit) as exc_info:
        restart()

    assert exc_info.value.code == 0
    [restarted] = subprocess_mock
    assert restarted.args[3].endswith(source)


def test_reinvoke_graceful_degradation_on_error(
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that errors in find_python_path don't crash the process."""
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)

    with patch("bake.manage.find_python.find_python_path", side_effect=Exception("Failed")):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert len(subprocess_mock) == 0


@pytest.mark.parametrize("inline", [True, False], ids=["inline header", "project"])
def test_an_unexpected_error_stops_bake_only_for_an_inline_bakefile(
    inline: bool,
    tmp_path: Path,
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text('# /// script\n# dependencies = ["bakefile"]\n# ///\n' if inline else "")

    with patch("bake.manage.find_python.find_python_path", side_effect=FileNotFoundError("uv")):
        if inline:
            with pytest.raises(FileNotFoundError):
                _reinvoke_with_detected_python(bakefile, cli_module="bake.cli.bake")
        else:
            _reinvoke_with_detected_python(bakefile, cli_module="bake.cli.bake")

    assert len(subprocess_mock) == 0


def test_an_inline_header_without_bakefile_stops_bake(
    tmp_path: Path,
    subprocess_mock: list[SubprocessCall],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text('# /// script\n# dependencies = ["rich"]\n# ///\n')

    with pytest.raises(SystemExit) as exc_info:
        _reinvoke_with_detected_python(bakefile, cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(subprocess_mock) == 0
    err = " ".join(strip_ansi(capfd.readouterr().err).split())
    assert "'bakefile' dependency is missing" in err
    assert "Run 'bakefile add-inline' to fix." in err


@pytest.fixture
def default_sigterm() -> Generator[None]:
    before = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    yield
    signal.signal(signal.SIGTERM, before)


def _reinvoke_exit_code(child: FakeChild, *, signal_before_start: int | None = None) -> object:
    def fake_popen(args, env=None, cwd=None, **_):
        _ = args, env, cwd
        if signal_before_start is not None:
            signal.raise_signal(signal_before_start)
        return child

    with (
        # after an interrupt nothing probes the environment, so nothing runs the command again
        patch("_bake_launcher.target_python.can_import", side_effect=AssertionError("probed")),
        patch("_bake_launcher.reinvoke.subprocess.Popen", side_effect=fake_popen) as popen,
        pytest.raises(SystemExit) as exc_info,
    ):
        reinvoke(
            Path("/venv/bin/python"),
            "bake.cli.bake",
            args=["build"],
            bakefile_path=Path("bakefile.py"),
            cwd=None,
        )
    popen.assert_called_once()
    return exc_info.value.code


@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize(
    "child_code, exit_code",
    [
        pytest.param(130, 130, id="child cleaned up"),
        pytest.param(3, 3, id="child's own code"),
        pytest.param(-2, 130, id="child died from SIGINT"),
        pytest.param(0xC000013A, 130, id="child died from Ctrl-C on Windows"),
        pytest.param(NOT_LOADED, 1, id="bakefile not loaded"),
    ],
)
def test_ctrl_c_exits_with_the_code_of_the_child(child_code: int, exit_code: int) -> None:
    child = FakeChild(child_code, [signal.SIGINT, signal.SIGINT])

    assert _reinvoke_exit_code(child) == exit_code
    assert child.terminate_calls == 0
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


@pytest.mark.usefixtures("default_sigint")
def test_a_child_that_only_its_own_sigint_ended_exits_130() -> None:
    assert _reinvoke_exit_code(FakeChild(-signal.SIGINT)) == 130


@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize("child_code", [-15, 143, 0])
def test_ctrl_c_before_the_child_started_stops_it_and_exits_130(child_code: int) -> None:
    child = FakeChild(child_code)

    assert _reinvoke_exit_code(child, signal_before_start=signal.SIGINT) == 130
    assert child.terminate_calls == 1


@pytest.mark.usefixtures("default_sigterm")
def test_sigterm_is_forwarded_once_and_exits_143() -> None:
    child = FakeChild(0, [signal.SIGTERM, signal.SIGTERM])

    assert _reinvoke_exit_code(child) == 143
    assert child.terminate_calls == 1
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


@pytest.mark.usefixtures("default_sigterm")
def test_sigterm_before_the_child_started_is_forwarded_to_it() -> None:
    child = FakeChild(-15)

    assert _reinvoke_exit_code(child, signal_before_start=signal.SIGTERM) == 143
    assert child.terminate_calls == 1


@pytest.mark.usefixtures("default_sigint")
def test_an_ignored_sigint_stays_ignored_for_the_child() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    seen: list[object] = []

    def fake_popen(args, env=None, cwd=None, **_):
        _ = args, env, cwd
        seen.append(signal.getsignal(signal.SIGINT))
        return FakeChild(0)

    with patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen):
        assert run_cli(Path("/venv/bin/python"), "bake.cli.bake", [], env={}, cwd=None) == 0

    assert seen == [signal.SIG_IGN]


def test_reinvoke_failed_child_with_broken_env_prints_hint(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Child re-invoke fails AND env cannot import CLI module -> actionable hint on stderr."""
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)

    def fake_popen_fails(args, env=None, cwd=None, **_):
        _ = args, env, cwd
        return FakeChild(1)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen_fails),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(tmp_path / "bakefile.py", cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    err = strip_ansi(capsys.readouterr().err)
    # str(Path(...)): output renders via Path str(), separator differs on Windows
    assert str(Path("/venv/bin/python")) in err
    assert f"uv sync --script {tmp_path / 'bakefile.py'}" in err


@pytest.fixture
def inline_bakefile(tmp_path: Path) -> Path:
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text('# /// script\n# dependencies = ["bakefile"]\n# ///\n', encoding="utf-8")
    return bakefile


def test_a_project_python_without_bakefile_ends_with_a_hint_and_no_traceback(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    bakefile = tmp_path / "bakefile.py"
    bakefile.write_text("from bake import Bakebook\n\nbakebook = Bakebook()\n", encoding="utf-8")
    venv.create(tmp_path / ".venv")
    python = venv_python(tmp_path / ".venv")

    with pytest.raises(SystemExit) as exc_info:
        reinvoke(python, "bake.cli.bake", args=["hello"], bakefile_path=bakefile, cwd=tmp_path)

    assert exc_info.value.code == 1
    err = strip_ansi(capfd.readouterr().err)
    assert "Traceback" not in err
    assert "No module named" not in err
    assert str(python) in err
    assert "Add `bakefile` to the project's dependencies" in err
    assert "bakefile add-inline" in err
    assert "uv sync --script" not in err


def test_reinvoke_failed_child_with_healthy_env_no_hint(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Child re-invoke fails but env is healthy -> no remediation hint, exit code preserved."""
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)

    def fake_popen_fails(args, env=None, cwd=None, **_):
        _ = args, env, cwd
        return FakeChild(1)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=True),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen_fails),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    err = strip_ansi(capsys.readouterr().err)
    assert "broken" not in err


def _run_cli_returning(*codes: int) -> tuple[list[str], object]:
    pythons: list[str] = []
    remaining = list(codes)

    def fake_popen(args, env=None, cwd=None, **_):
        _ = env, cwd
        pythons.append(args[0])
        return FakeChild(remaining.pop(0))

    return pythons, fake_popen


def test_reinvoke_resyncs_a_broken_env_and_runs_once_more(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    pythons, fake_popen = _run_cli_returning(NOT_LOADED, 0)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch(
            "bake.manage.find_python.resync_script_env", return_value=Path("/healed/bin/python")
        ) as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen),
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
    inline_bakefile: Path,
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    pythons, fake_popen = _run_cli_returning(NOT_LOADED)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("bake.manage.find_python.resync_script_env", return_value=None),
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(inline_bakefile, cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(pythons) == 1
    assert f"uv sync --script {inline_bakefile}" in strip_ansi(capsys.readouterr().err)


def test_reinvoke_never_reruns_a_failed_task_in_a_healthy_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    pythons, fake_popen = _run_cli_returning(2)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=True),
        patch("bake.manage.find_python.resync_script_env") as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(Path("bakefile.py"), cli_module="bake.cli.bake")

    assert exc_info.value.code == 2
    assert len(pythons) == 1
    resync.assert_not_called()


def test_reinvoke_never_reruns_a_task_that_failed_in_a_broken_env(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    inline_bakefile: Path,
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    pythons, fake_popen = _run_cli_returning(1)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("bake.manage.find_python.resync_script_env") as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(inline_bakefile, cli_module="bake.cli.bake")

    assert exc_info.value.code == 1
    assert len(pythons) == 1
    resync.assert_not_called()
    assert f"uv sync --script {inline_bakefile}" in strip_ansi(capsys.readouterr().err)


def test_reinvoke_blames_no_env_for_a_task_that_deleted_its_project(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    _, fake_popen = _run_cli_returning(7)
    gone = tmp_path / "gone"

    with (
        patch("bake.manage.find_python.find_python_path", return_value=gone / ".venv/bin/python"),
        patch("_bake_launcher.target_python.can_import", return_value=False),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen),
        pytest.raises(SystemExit) as exc_info,
    ):
        _reinvoke_with_detected_python(gone / "bakefile.py", cli_module="bake.cli.bake")

    assert exc_info.value.code == 7
    assert capsys.readouterr().err == ""


def test_reinvoke_reports_a_cli_failure_in_a_healthy_env_as_exit_code_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    pythons, fake_popen = _run_cli_returning(NOT_LOADED)

    with (
        patch("bake.manage.find_python.find_python_path", return_value=Path("/venv/bin/python")),
        patch("_bake_launcher.target_python.can_import", return_value=True),
        patch("bake.manage.find_python.resync_script_env") as resync,
        patch("sys.executable", "/usr/bin/python3"),
        patch("_bake_launcher.reinvoke.subprocess.Popen", fake_popen),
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
