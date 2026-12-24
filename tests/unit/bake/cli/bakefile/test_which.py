from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from bake.cli.bakefile import which as which_mod
from bake.cli.bakefile.which import _fmt_commands, _print_which, _probe_target_version_string, which
from bake.cli.common.context import context
from bake.cli.common.reinvocation import DetectResult, DetectStatus
from bake.ui.console import ARROW
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from tests.utils.cli import record_terminal

_TARGET_RAW = "bakefile 0.0.54 from /venv/lib/bake (python 3.12.1)"


def _completed(stdout: str = "", returncode: int = 0) -> Any:
    return type(
        "CompletedProcess", (), {"stdout": stdout, "stderr": "", "returncode": returncode}
    )()


def _fake_run_success(_args: list[str], **_kwargs: Any) -> Any:
    return _completed(_TARGET_RAW)


def _fake_run_fail(*_args: Any, **_kwargs: Any) -> Any:
    return _completed("", returncode=1)


def _detect(status: DetectStatus, python: Path | None = None) -> Any:
    return lambda _p: DetectResult(status, python)


def test_fmt_commands_collapses_shared_prefix() -> None:
    assert _fmt_commands(("bake", "bakefile env", "bakefile export")) == "bake, bakefile env/export"


def test_fmt_commands_single_group() -> None:
    assert _fmt_commands(("bakefile run", "bakefile lint")) == "bakefile run/lint"


def test_fmt_commands_combined_groups() -> None:
    assert (
        _fmt_commands(("bake", "bakefile env", "bakefile export", "bakefile run", "bakefile lint"))
        == "bake, bakefile env/export/run/lint"
    )


def test_probe_target_version_string_returns_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(which_mod.subprocess, "run", _fake_run_success)
    assert _probe_target_version_string(Path("/venv/python")) == _TARGET_RAW


def test_probe_target_version_string_none_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(which_mod.subprocess, "run", _fake_run_fail)
    assert _probe_target_version_string(Path("/venv/python")) is None


def test_probe_target_version_string_none_on_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(which_mod.subprocess, "run", lambda *_a, **_k: _completed(""))
    assert _probe_target_version_string(Path("/venv/python")) is None


def _is_dash_c_call(args: list[str]) -> bool:
    return "-c" in args


@dataclass
class _Probe:
    calls: list[list[str]] = field(default_factory=list)
    metadata: Any = field(default_factory=lambda: _completed("", 1))
    cli: Any = field(default_factory=lambda: _completed("", 1))


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> _Probe:
    probe = _Probe()

    def fake_run(args: list[str], **_kwargs: Any) -> Any:
        probe.calls.append(args)
        return probe.metadata if _is_dash_c_call(args) else probe.cli

    monkeypatch.setattr(which_mod.subprocess, "run", fake_run)
    return probe


def test_probe_target_version_string_reads_metadata_without_the_cli(probe: _Probe) -> None:
    probe.metadata = _completed(_TARGET_RAW)
    assert _probe_target_version_string(Path("/venv/python")) == _TARGET_RAW
    [args] = probe.calls
    assert args[:3] == [str(Path("/venv/python")), "-I", "-c"]


def test_probe_target_version_string_falls_back_to_the_cli(probe: _Probe) -> None:
    probe.cli = _completed(_TARGET_RAW)
    assert _probe_target_version_string(Path("/venv/python")) == _TARGET_RAW
    assert [args[1:] for args in probe.calls[1:]] == [["-m", "bake.cli.bake", "--version"]]


def test_probe_target_version_string_none_when_metadata_and_cli_fail(probe: _Probe) -> None:
    assert _probe_target_version_string(Path("/venv/python")) is None
    assert _is_dash_c_call(probe.calls[0])
    assert [args[1:3] for args in probe.calls[1:]] == [
        ["-m", "bake.cli.bake"],
        ["-m", "bake.cli.bakefile"],
    ]


def test_print_which_no_bakefile(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("no_bakefile"))
    monkeypatch.setattr(which_mod, "_get_version", lambda: "0.0.0")
    _print_which(Path("bakefile.py"))
    out = strip_ansi(capsys.readouterr().out)
    assert "No bakefile.py found here." in out
    assert "would error" in out
    assert "INVOKED Python" in out
    assert "bakefile 0.0.0 from" in out
    assert "Nothing to reinvoke." in out
    assert "Reinvokes under a different Python" not in out


def test_a_script_reads_the_paths_as_given(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("unified"))
    monkeypatch.setattr(which_mod.sys, "executable", "/work/##[x]/python")
    _print_which(Path("bakefile.py"))
    assert " from /work/##[x]/python (python " in capsys.readouterr().out


def test_a_terminal_gets_the_paths_styled(monkeypatch: pytest.MonkeyPatch) -> None:
    shown, terminal = record_terminal(coloured=True)
    monkeypatch.setattr("bake.ui.console.out", terminal)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("unified"))
    _print_which(Path("bakefile.py"))
    assert "\x1b[1m" in shown.getvalue()


def test_print_which_no_project_python(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("no_project_python"))
    monkeypatch.setattr(which_mod, "_get_version", lambda: "0.0.0")
    _print_which(Path("bakefile.py"))
    out = strip_ansi(capsys.readouterr().out)
    assert "no reinvoked Python could be determined" in out
    assert "would error" in out
    assert "bakefile venv" in out
    assert "bakefile add-inline" in out
    assert "Nothing to reinvoke." in out
    assert "Reinvokes under a different Python" not in out


def test_print_which_unified(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("unified"))
    monkeypatch.setattr(which_mod, "_get_version", lambda: "0.0.0")
    _print_which(Path("bakefile.py"))
    out = strip_ansi(capsys.readouterr().out)
    assert "All commands run on the same Python (invoked == reinvoked):" in out
    assert "bakefile 0.0.0 from" in out
    assert "No reinvoke" in out
    assert ARROW in out
    assert "Reinvokes under a different Python" not in out


def test_print_which_switch_version_differs(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("switch", Path("/venv/python")))
    monkeypatch.setattr(which_mod, "_get_version", lambda: "0.0.63")
    monkeypatch.setattr(which_mod, "_probe_target_version_string", lambda _t: _TARGET_RAW)
    _print_which(Path("bakefile.py"))
    out = strip_ansi(capsys.readouterr().out)
    assert "Reinvokes under a different Python" in out
    assert "bakefile env" in out
    assert "bakefile run" in out
    assert "bakefile lint" in out
    assert "Spawns the reinvoked Python" in out
    assert "All other bakefile subcommands use INVOKED Python" in out
    assert f"Reinvoked Python:  bakefile 0.0.54 from {Path('/venv/python')}" in out
    assert "python 3.12.1" in out
    assert "Invoked Python:" in out
    assert "bakefile 0.0.63" in out
    # Invoked is listed first (chronological: invoke -> reinvoke)
    assert out.index("Invoked Python:") < out.index("Reinvoked Python:")
    assert "3 commands reinvoke to a different Python" in out
    assert "0.0.63 (invoked) → 0.0.54 (reinvoked)" in out
    assert ARROW in out


def test_print_which_shows_its_wait_on_a_live_terminal_only(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("switch", Path("/venv/python")))
    monkeypatch.setattr(which_mod, "_probe_target_version_string", lambda _t: _TARGET_RAW)
    _print_which(Path("bakefile.py"))
    assert capsys.readouterr().err == ""

    shown, terminal = record_terminal(coloured=False)
    terminal.is_interactive = True
    terminal.width = 80
    monkeypatch.setattr("bake.ui.console.err", terminal)
    _print_which(Path("bakefile.py"))
    assert "Reinvoked Python" in shown.getvalue()
    assert MARKS.ok not in shown.getvalue()


def test_print_which_switch_same_version(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("switch", Path("/venv/python")))
    monkeypatch.setattr(which_mod, "_get_version", lambda: "0.0.0")
    monkeypatch.setattr(
        which_mod,
        "_probe_target_version_string",
        lambda _t: "bakefile 0.0.0 from /venv/lib/bake (python 3.12.1)",
    )
    _print_which(Path("bakefile.py"))
    out = strip_ansi(capsys.readouterr().out)
    assert "reinvoke to a different Python; bakefile version unchanged" in out
    assert "bakefile version unchanged (0.0.0)" in out


def test_print_which_switch_probe_fails(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("switch", Path("/venv/python")))
    monkeypatch.setattr(which_mod, "_probe_target_version_string", lambda _t: None)
    _print_which(Path("bakefile.py"))
    out = strip_ansi(capsys.readouterr().out)
    assert "(unable to query)" in out
    assert "could not be queried" in out


def test_which_entry_delegates_to_print(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(which_mod, "detect_target_python", _detect("no_bakefile"))
    monkeypatch.setattr(which_mod, "_get_version", lambda: "0.0.0")
    ctx = context()
    which(ctx)
    out = strip_ansi(capsys.readouterr().out)
    assert "No bakefile.py found here." in out
    assert "bakefile 0.0.0 from" in out
