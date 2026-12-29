import importlib
import json
import os
import sys
from pathlib import Path

import pytest

from _bake_launcher import cli, script_env_cleanup, trace
from _bake_launcher.handover import Handover
from _bake_launcher.target_python import TargetPythonLookup
from bake.ui.logger import strip_ansi
from bake.utils.settings import bake_settings

# taken at import: a fixture turns the cleanup off for every test
claim_script_env = script_env_cleanup.claim_script_env
remove_orphaned_script_envs = script_env_cleanup.remove_orphaned_script_envs

BAKEFILE = """\
from bake import Bakebook, command, console


class Book(Bakebook):
    greeting: str = "hi"

    @command()
    def hello(self) -> None:
        console.echo("hello from the task")


bakebook = Book()
"""


@pytest.fixture(autouse=True)
def eager_imports(monkeypatch: pytest.MonkeyPatch) -> None:
    # an in-process run would otherwise turn lazy imports on for the whole test session
    monkeypatch.setenv("PYTHON_LAZY_IMPORTS", "normal")


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Handover | None]:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "p"\nversion = "0"\n')
    (tmp_path / "bakefile.py").write_text("")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BAKE_SCRIPT_ENV_WARN_LIMIT", "35")
    other_python = tmp_path / ".venv" / "bin" / "python"
    lookup = TargetPythonLookup(standalone=False, python=other_python, project_root=tmp_path)
    monkeypatch.setattr(cli, "resolve_target_python", lambda *_: lookup)

    def no_reinvoke(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("reinvoked")

    monkeypatch.setattr(cli, "reinvoke", no_reinvoke)
    handovers: list[Handover | None] = []
    monkeypatch.setattr(cli, "_run_bake", handovers.append)
    monkeypatch.setattr(cli, "_run_bakefile", handovers.append)
    return handovers


def _boom(*_args: object, **_kwargs: object) -> None:
    raise OSError("boom")


def test_bake_runs_in_process_when_counting_script_envs_fails(
    ran: list[Handover | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["bake", "hello"])
    monkeypatch.setattr(cli, "count_script_envs", _boom)

    cli.bake()

    assert ran == [None]


def test_bakefile_runs_in_process_when_printing_using_fails(
    ran: list[Handover | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["bakefile", "env", "greeting"])
    monkeypatch.setattr(cli, "print_using", _boom)

    cli.bakefile()

    assert ran == [None]


def test_bakefile_runs_a_command_that_skips_the_bakebook_without_a_handover(
    ran: list[Handover | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["bakefile", "which"])

    cli.bakefile()

    assert ran == [None]


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text('[project]\nname = "p"\nversion = "0"\n')
    (project / "bakefile.py").write_text(BAKEFILE)
    monkeypatch.chdir(project)
    return project


@pytest.fixture
def trace_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setattr(trace, "_path", str(trace_file))
    return trace_file


def _traced(trace_file: Path, event: str) -> list[dict]:
    lines = trace_file.read_text(encoding="utf-8").splitlines()
    return [e for e in map(json.loads, lines) if e["event"] == event]


def _launcher_path(trace_file: Path) -> tuple[str, str | None]:
    [event] = _traced(trace_file, "launcher")
    return event["path"], event["reason"]


def _target(
    monkeypatch: pytest.MonkeyPatch, python: Path | None, *, standalone: bool = False
) -> None:
    lookup = TargetPythonLookup(standalone=standalone, python=python)
    # finding the target Python runs uv in a subprocess
    monkeypatch.setattr(cli, "resolve_target_python", lambda *_: lookup)


@pytest.fixture
def reinvoked(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    calls: list[dict] = []

    def fake_reinvoke(python: Path, cli_module: str, **kwargs: object) -> None:
        calls.append({"python": python, "cli_module": cli_module, **kwargs})
        raise SystemExit(0)

    monkeypatch.setattr(cli, "reinvoke", fake_reinvoke)
    return calls


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    argv: list[str],
) -> tuple[int | str | None, str, str]:
    monkeypatch.setattr(sys, "argv", argv)
    entry = cli.bake if argv[0] == "bake" else cli.bakefile
    capfd.readouterr()
    with pytest.raises(SystemExit) as exc_info:
        entry()
    captured = capfd.readouterr()
    return exc_info.value.code, strip_ansi(captured.out), strip_ansi(captured.err)


def test_bake_runs_the_task_in_process_when_already_on_the_target_python(
    project: Path,
    trace_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    _target(monkeypatch, Path(sys.executable))

    code, out, _ = _run(monkeypatch, capfd, ["bake", "hello"])

    assert code == 0
    assert "hello from the task" in out
    assert _launcher_path(trace_file) == ("fast", None)
    assert [e["mode"] for e in _traced(trace_file, "handover")] == ["in_process"]
    assert _traced(trace_file, "resolved")[-1]["bakefile"] == str(project / "bakefile.py")


def test_bake_hands_over_to_the_target_python(
    project: Path,
    trace_file: Path,
    reinvoked: list[dict],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    other_python = project / ".venv" / "bin" / "python"
    _target(monkeypatch, other_python)

    code, _, _ = _run(monkeypatch, capfd, ["bake", "-b", "bakebook", "hello"])

    assert code == 0
    assert reinvoked == [
        {
            "python": other_python,
            "cli_module": "bake.cli.bake",
            "args": ["-b", "bakebook", "hello"],
            "bakefile_path": project / "bakefile.py",
            "cwd": project,
        }
    ]
    [resolved] = _traced(trace_file, "resolved")
    assert resolved["book"] == "bakebook"


def test_bake_warns_about_many_script_envs_in_the_standalone_python_cache(
    project: Path,
    reinvoked: list[dict],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    cache_dir = project.parent / "uv-cache"
    for i in range(3):
        (cache_dir / "environments-v2" / f"bakefile-{i:016x}").mkdir(parents=True)
    script_python = cache_dir / "environments-v2" / "bakefile-0000000000000000" / "bin" / "python"
    _target(monkeypatch, script_python, standalone=True)
    monkeypatch.setenv("BAKE_SCRIPT_ENV_WARN_LIMIT", "3")
    monkeypatch.setattr(bake_settings, "bake_script_env_warn_limit", 3)
    # the launcher runs in the first process, which the session fixture marks as reinvoked
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    # uv's default cache holds none of them, so only the script env's own cache can warn
    monkeypatch.setenv("UV_CACHE_DIR", str(project.parent / "empty-cache"))

    code, _, err = _run(monkeypatch, capfd, ["bake", "hello"])

    assert code == 0
    assert "uv has 3 bakefile-* script environments" in err
    assert [c["python"] for c in reinvoked] == [script_python]


def test_bake_reports_a_missing_bakefile_after_the_fast_path(
    tmp_path: Path,
    trace_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.chdir(empty)

    def no_lookup(*_args: object) -> None:
        raise AssertionError("looked for a target Python without a bakefile")

    monkeypatch.setattr(cli, "resolve_target_python", no_lookup)

    code, _, err = _run(monkeypatch, capfd, ["bake", "hello"])

    assert code == 1
    assert "bakefile.py not found" in err
    assert _launcher_path(trace_file) == ("fast", None)


def test_bake_leaves_options_it_does_not_parse_to_bake(
    project: Path,
    trace_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    _ = project

    code, out, _ = _run(monkeypatch, capfd, ["bake", "--bake-log", "info", "hello"])

    assert code == 0
    assert "hello from the task" in out
    assert _launcher_path(trace_file) == ("fallback", "options")


def test_bake_leaves_a_dotenv_setting_to_bake(
    project: Path,
    trace_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    (project / ".env").write_text("BAKE_SCRIPT_ENV_WARN_LIMIT=0\n")

    code, out, _ = _run(monkeypatch, capfd, ["bake", "hello"])

    assert code == 0
    assert "hello from the task" in out
    assert _launcher_path(trace_file) == ("fallback", "dotenv")


def test_ctrl_c_while_finding_the_target_python_exits_130(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = project

    def interrupted(*_args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "resolve_target_python", interrupted)
    monkeypatch.setattr(sys, "argv", ["bake", "hello"])

    with pytest.raises(SystemExit) as exc_info:
        cli.bake()

    assert exc_info.value.code == 130


def test_bakefile_runs_commands_that_skip_the_bakebook_in_process(
    project: Path,
    trace_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    _ = project

    def no_lookup(*_args: object) -> None:
        raise AssertionError("looked for a target Python")

    monkeypatch.setattr(cli, "resolve_target_python", no_lookup)

    code, out, _ = _run(monkeypatch, capfd, ["bakefile", "env"])

    assert code == 1
    assert "Print variable values" in out
    assert _launcher_path(trace_file) == ("fast", "in_process")


def test_bakefile_leaves_help_to_bake(
    project: Path,
    trace_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    _ = project

    code, out, _ = _run(monkeypatch, capfd, ["bakefile", "--help"])

    assert code == 0
    assert "Usage" in out
    assert _launcher_path(trace_file) == ("fallback", "options")


def test_bakefile_prints_using_then_hands_over_to_the_target_python(
    project: Path,
    reinvoked: list[dict],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    other_python = project / ".venv" / "bin" / "python"
    _target(monkeypatch, other_python)

    code, _, err = _run(monkeypatch, capfd, ["bakefile", "env", "greeting"])

    assert code == 0
    assert err == f"Using: {project / 'bakefile.py'}\n"
    assert [(c["python"], c["cli_module"]) for c in reinvoked] == [
        (other_python, "bake.cli.bakefile")
    ]


def test_bakefile_loads_the_bakebook_in_process_when_already_on_the_target_python(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    _ = project
    _target(monkeypatch, Path(sys.executable))

    code, out, _ = _run(monkeypatch, capfd, ["bakefile", "env", "greeting"])

    assert code == 0
    assert out.strip() == "hi"


@pytest.mark.parametrize("name", ["bake", "bakefile"])
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("raise KeyboardInterrupt", SystemExit, id="ctrl-c"),
        pytest.param(
            "raise ImportError('lazy import of x') from KeyboardInterrupt()",
            SystemExit,
            id="ctrl-c in a lazy import",
        ),
        pytest.param("raise ImportError('x')", ImportError, id="a real import error"),
    ],
)
def test_ctrl_c_while_importing_bake_in_process_exits_130(
    name: str,
    source: str,
    expected: type[BaseException],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    (tmp_path / "main.py").write_text(source)
    module = f"bake.cli.{name}.main"
    package = importlib.import_module(f"bake.cli.{name}")
    monkeypatch.delitem(sys.modules, module, raising=False)
    monkeypatch.setattr(package, "__path__", [str(tmp_path)])

    with pytest.raises(expected) as raised:
        getattr(cli, f"_run_{name}")(None)

    if expected is SystemExit:
        assert getattr(raised.value, "code", None) == 130
        # nothing is left for the interpreter to print
        assert raised.value.__suppress_context__


@pytest.mark.parametrize("name", ["bake", "bakefile"])
@pytest.mark.parametrize(
    "source",
    [
        pytest.param("raise InvalidSettingsError('CI: bad')", id="eager"),
        pytest.param(
            "raise ImportError('lazy import of x') from InvalidSettingsError('CI: bad')",
            id="in a lazy import",
        ),
    ],
)
def test_an_invalid_setting_prints_one_line_and_exits_1(
    name: str,
    source: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "main.py").write_text(
        f"from _bake_launcher.settings import InvalidSettingsError\n{source}\n"
    )
    package = importlib.import_module(f"bake.cli.{name}")
    monkeypatch.delitem(sys.modules, f"bake.cli.{name}.main", raising=False)
    monkeypatch.setattr(package, "__path__", [str(tmp_path)])

    with pytest.raises(SystemExit) as raised:
        getattr(cli, f"_run_{name}")(None)

    assert raised.value.code == 1
    assert raised.value.__suppress_context__
    assert capsys.readouterr().err == "CI: bad\n"


@pytest.mark.parametrize("name", ["bake", "bakefile"])
@pytest.mark.parametrize(
    ("bake_log", "args"),
    [
        pytest.param("hunter2", [], id="unknown level"),
        pytest.param("warning,bake", [], id="pair without a level"),
        pytest.param("warning,=debug", [], id="empty module name"),
        pytest.param("bake=debug", [], id="no default level"),
        pytest.param("hunter2", ["-v"], id="with -v"),
        pytest.param(None, ["--bake-log", "hunter2"], id="option"),
    ],
)
def test_an_invalid_bake_log_prints_one_line_without_its_value_and_exits_1(
    name: str,
    bake_log: str | None,
    args: list[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _ = project
    if bake_log is not None:
        monkeypatch.setenv("BAKE_LOG", bake_log)
    monkeypatch.setattr(sys, "argv", [name, *args, "--help"])

    with pytest.raises(SystemExit) as raised:
        getattr(cli, f"_run_{name}")(None)

    assert raised.value.code == 1
    assert raised.value.__suppress_context__
    assert capsys.readouterr().err == (
        "Invalid --bake-log or environment variable BAKE_LOG: "
        "Input should be a default level, then any module=level pairs, "
        "such as 'warning,bake=debug'\n"
    )


@pytest.fixture
def orphaned_env(project: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    environments = project.parent / "uv-cache" / "environments-v2"
    orphaned = environments / "bakefile-1111111111111111"
    orphaned.mkdir(parents=True)
    (orphaned / ".bakefile-path").write_bytes(os.fsencode(project.parent / "gone" / "bakefile.py"))
    python = environments / "bakefile-0000000000000000" / "bin" / "python"
    python.parent.mkdir(parents=True)
    _target(monkeypatch, python, standalone=True)
    monkeypatch.setattr(bake_settings, "bake_reinvoked", False)
    monkeypatch.setattr(script_env_cleanup, "_claimed", {})
    monkeypatch.setattr(script_env_cleanup, "claim_script_env", claim_script_env)
    monkeypatch.setattr(
        script_env_cleanup, "remove_orphaned_script_envs", remove_orphaned_script_envs
    )
    return orphaned


def test_bake_removes_orphaned_script_envs_before_it_counts_them(
    orphaned_env: Path,
    trace_file: Path,
    reinvoked: list[dict],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(script_env_cleanup, "start_deletion", lambda _: None)
    monkeypatch.setenv("BAKE_SCRIPT_ENV_WARN_LIMIT", "2")
    monkeypatch.setattr(bake_settings, "bake_script_env_warn_limit", 2)

    code, out, err = _run(monkeypatch, capfd, ["bake", "hello"])

    assert (code, out, err) == (0, "", "")
    assert _launcher_path(trace_file) == ("fast", None)
    assert len(reinvoked) == 1
    assert not orphaned_env.exists()


@pytest.mark.parametrize(
    ("argv", "removed"),
    [
        (["bake", "hello"], True),
        (["bake", "-n", "hello"], False),
        (["bakefile", "export"], True),
    ],
)
def test_a_project_level_run_removes_orphaned_script_envs(
    orphaned_env: Path,
    project: Path,
    trace_file: Path,
    reinvoked: list[dict],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    argv: list[str],
    removed: bool,
) -> None:
    monkeypatch.setattr(script_env_cleanup, "start_deletion", lambda _: None)
    monkeypatch.setenv("UV_CACHE_DIR", str(orphaned_env.parents[1]))
    _target(monkeypatch, project / ".venv" / "bin" / "python")

    code, _, _ = _run(monkeypatch, capfd, argv)

    assert code == 0
    assert _launcher_path(trace_file) == ("fast", None)
    assert len(reinvoked) == 1
    assert orphaned_env.exists() is not removed


def test_a_dry_run_records_nothing_in_the_script_env(
    orphaned_env: Path,
    reinvoked: list[dict],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    _run(monkeypatch, capfd, ["bake", "-n", "hello"])

    [call] = reinvoked
    assert call["python"].parents[1].is_dir()
    assert not (call["python"].parents[1] / ".bakefile-path").exists()
    assert orphaned_env.exists()


def test_bake_goes_on_and_warns_when_the_script_env_cleanup_cannot_start(
    orphaned_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    ran_on: list[Path] = []

    def reinvoke(python: Path, *_args: object, **_kwargs: object) -> None:
        ran_on.append(python)
        raise SystemExit(0)

    monkeypatch.setattr("bake.cli.common.reinvocation.reinvoke", reinvoke)
    lookup = cli.resolve_target_python
    monkeypatch.setattr("bake.manage.find_python.resolve_target_python", lookup)
    monkeypatch.setattr(script_env_cleanup, "start_deletion", _boom)

    code, _, err = _run(monkeypatch, capfd, ["bake", "-v", "hello"])

    assert code == 0
    assert len(ran_on) == 1
    assert "Could not remove orphaned script environments: boom" in err
    assert not orphaned_env.exists()
