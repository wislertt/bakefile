import inspect
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX shells", allow_module_level=True)

from bake import run, run_script
from bake.ui.run import run_uv
from bake.ui.run.result import HIDDEN_OUTPUT
from tests.utils.interrupt import wait_until
from tests.utils.run_usages import OPTIONS
from tests.utils.ways import ALL, CAPTURE, CAPTURES, IN_BAKE, WAYS, Call, Way, play, ways

FORMS = {"run": Way(), "run_script": Way("script"), "ctx.run": Way("bare")}

GONE: dict[str, Any] = {
    "color": True,
    "clean_capture_output": True,
    "decode_errors": "replace",
    "drain_timeout": 1,
    "keep_temp_file": True,
    "_encoding": "utf-8",
    "shell": True,
}
NOT_FROM_POPEN: dict[str, Any] = {
    "stdout": subprocess.DEVNULL,
    "stderr": subprocess.DEVNULL,
    "bufsize": 1,
    "executable": "/bin/sh",
    "preexec_fn": None,
    "close_fds": True,
    "universal_newlines": True,
    "startupinfo": None,
    "creationflags": 0,
    "restore_signals": True,
    "start_new_session": True,
    "pass_fds": (),
    "user": None,
    "group": None,
    "extra_groups": None,
    "encoding": "utf-8",
    "errors": "replace",
    "text": True,
    "umask": -1,
    "pipesize": -1,
    "process_group": None,
}
NEVER_THERE: dict[str, Any] = {"retries": 1, "skip": True, "parallel": True}


# the options


class TestTheOptions:
    @pytest.mark.parametrize(
        "form",
        ["run", "ctx.run", "run_script"],
    )
    def test_there_are_14(self, form: str, tmp_path: Path) -> None:
        calls: dict[str, Call] = {
            name: ("true", {name: option.value}) for name, option in OPTIONS.items()
        }

        program = play(tmp_path, FORMS[form], calls)

        assert {name: program.outcome(name).message for name in calls} == dict.fromkeys(calls, "")
        assert {program.outcome(name).returncode for name in calls} == {0}

    @pytest.mark.parametrize("form", FORMS)
    @pytest.mark.parametrize(
        "names",
        [
            pytest.param(GONE, id="gone"),
            pytest.param(NOT_FROM_POPEN, id="Popen"),
            pytest.param(NEVER_THERE, id="never there"),
        ],
    )
    def test_any_other_is_refused(self, form: str, names: dict[str, Any], tmp_path: Path) -> None:
        calls: dict[str, Call] = {
            name: ("touch started", {name: value}) for name, value in names.items()
        }

        program = play(tmp_path, FORMS[form], calls)

        assert [name for name in calls if program.outcome(name).raised[:1] != ["TypeError"]] == []
        assert not (tmp_path / "started").exists()


def test_what_ctx_run_gives_is_what_run_gives(tmp_path: Path) -> None:
    calls: dict[str, Call] = {
        "passes": ("echo out; echo err >&2", {}),
        "is captured": ("echo out; echo err >&2", CAPTURE),
        "fails": ("echo out; exit 3", CAPTURE),
        "fails unchecked": (["false"], {"check": False}),
        "times out": ("echo out; exec sleep 30", {**CAPTURE, "timeout": 1.5}),
        "is previewed": ("exit 3", {"dry_run": True}),
    }
    names = ("cmd", "returncode", "stdout", "stderr", "raised", "message")

    # a bake command has Typer loaded
    direct = play(tmp_path / "run", Way(), calls, env={"WAYS_SETUP": "typer"})
    through = play(tmp_path / "ctx", Way("bare"), calls)

    for name in calls:
        expected, got = direct.told[name], through.told[name]
        assert {key: got[key] for key in names} == {key: expected[key] for key in names}
        assert through.seen(name) == direct.seen(name)


def test_dry_run_of_bake_reaches_ctx_run_but_not_run(tmp_path: Path) -> None:
    calls: dict[str, Call] = {
        "asked": ("touch asked", {}),
        "told not to": ("touch told", {"dry_run": False}),
    }

    play(tmp_path, Way("bare"), calls, flags=("--dry-run",))
    play(
        tmp_path / "run",
        Way(),
        {"direct": ("touch direct", {})},
        in_bake=True,
        flags=("--dry-run",),
    )

    made = {path.name for path in (*tmp_path.iterdir(), *(tmp_path / "run").iterdir())}
    assert made & {"asked", "told", "direct"} == {"told", "direct"}


# a preview


@ways(ALL)
def test_a_preview_prints_the_command_and_runs_nothing(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {
        "said": ("touch started; exit 3", {"dry_run": True}),
        "unsaid": ("touch started; exit 3", {"dry_run": True, "echo": False}),
    }

    program = play(tmp_path, way, calls, terminal=False)

    kept = ("", "", b"", b"") if way in CAPTURES else (None,) * 4
    for name in calls:
        told = program.outcome(name)
        assert (told.returncode, told.raised) == (0, [])
        assert (told.stdout, told.stderr, told.stdout_bytes, told.stderr_bytes) == kept
    assert not (tmp_path / "started").exists()
    assert "touch started; exit 3" in "\n".join(program.seen())
    if way not in ("parallel", "parallel-captured"):
        assert "touch started; exit 3" in "\n".join(program.seen("said"))
        assert program.seen("unsaid") == []


# refusals

HIDES = (
    "redact=True hides the output, so it cannot go with {}. "
    'To hide only the command, use echo_cmd="..." instead of redact.'
)
TERMINAL = "the command writes straight to the terminal"
REFUSED: dict[str, tuple[dict[str, Any], str]] = {
    "interactive, capture_output": ({"interactive": True, "capture_output": True}, TERMINAL),
    "interactive, stream": ({"interactive": True, "stream": True}, TERMINAL),
    "interactive, collapse": ({"interactive": True, "collapse": True}, TERMINAL),
    "interactive, input": ({"interactive": True, "input": "hunter2"}, "terminal"),
    "interactive, redact": (
        {"interactive": True, "redact": True},
        'use echo_cmd="..." to hide the command.',
    ),
    "input, stdin": (
        {"input": "hunter2", "stdin": subprocess.DEVNULL},
        "both set the command's stdin; keep one.",
    ),
    "input, stdin, capture_output": (
        {"input": "hunter2", "stdin": subprocess.DEVNULL, "capture_output": True},
        "both set the command's stdin; keep one.",
    ),
    "collapse, stream=False": (
        {"collapse": True, "stream": False},
        "collapse=True shows the output in a window; drop stream=False.",
    ),
    "redact, stream": ({"redact": True, "stream": True}, HIDES.format("stream=True")),
    "redact, stream, capture_output": (
        {"redact": True, "stream": True, "capture_output": True},
        HIDES.format("stream=True"),
    ),
    "redact, collapse": ({"redact": True, "collapse": True}, HIDES.format("collapse=True")),
}


@pytest.mark.parametrize(
    ("form", "pair"),
    [(form, pair) for form in ("run", "run_script") for pair in REFUSED],
)
def test_a_contradiction_is_refused_and_names_the_way_out(
    form: str, pair: str, tmp_path: Path
) -> None:
    options, message = REFUSED[pair]
    calls: dict[str, Call] = {
        "really": ("touch started; hunter2", options),
        "as a preview": ("touch started; hunter2", {**options, "dry_run": True}),
    }

    program = play(tmp_path, FORMS[form], calls)

    for name in calls:
        told = program.outcome(name)
        assert told.raised[:1] == ["ValueError"]
        assert message in told.message
        assert "hunter2" not in told.message
    assert not (tmp_path / "started").exists()


@ways(["plain", "captured"])
def test_redact_takes_only_true_or_false(way: str, tmp_path: Path) -> None:
    values = {"a secret": "hunter2", "a number": 1, "nothing": None}
    calls: dict[str, Call] = {
        name: ("touch started; hunter2", {"redact": value}) for name, value in values.items()
    }

    program = play(tmp_path, way, calls)

    for name in calls:
        told = program.outcome(name)
        assert (told.raised[:1], told.message) == (["TypeError"], "redact is True or False")
    assert not (tmp_path / "started").exists()


@pytest.mark.parametrize("dry_run", [False, True])
@ways(["plain", "captured", "collapsed"])
def test_a_script_given_to_run_is_sent_to_run_script(
    way: str, dry_run: bool, tmp_path: Path
) -> None:
    calls: dict[str, Call] = {"script": ("#!/bin/sh\ntouch started", {"dry_run": dry_run})}

    told = play(tmp_path, way, calls).outcome("script")

    assert told.raised[:1] == ["ValueError"]
    assert "run_script" in told.message
    assert not (tmp_path / "started").exists()


def test_run_script_runs_a_script_with_the_program_it_names(tmp_path: Path) -> None:
    script = f"#!{sys.executable}\nimport sys\nprint(sys.version_info[0])\n"

    told = play(tmp_path, "script-captured", {"script": (script, {})}).outcome("script")

    assert told.stdout == "3\n"


# run() in a program of your own


def _program(here: Path, source: str) -> subprocess.CompletedProcess[str]:
    path = here / "program.py"
    path.write_text(inspect.cleandoc(source), encoding="utf-8")
    command = [sys.executable, str(path)]
    return subprocess.run(
        command, cwd=here, capture_output=True, text=True, timeout=20, check=False
    )


@ways(ALL)
@pytest.mark.parametrize("setup", ["", "typer"])
def test_a_failure_does_not_exit_the_program(way: str, setup: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {
        "fails": ("exit 3", {}),
        "times out": ("exec sleep 9", {"timeout": 0.3}),
        "goes on": ("true", {}),
    }

    program = play(tmp_path, way, calls, env={"WAYS_SETUP": setup})

    assert program.outcome("fails").raised
    assert program.outcome("goes on").returncode == 0
    assert program.process.returncode == 0


@pytest.mark.parametrize(
    ("options", "said"),
    [
        ("", ["✗ echo why; exit 3  exit 3"]),
        ("capture_output=True", ["✗ echo why; exit 3  exit 3", "  │ why"]),
        ("stream=False, echo_cmd='deploy'", ["✗ deploy  exit 3", "  │ why"]),
        ("redact=True", ["✗ <redacted>  exit 3", f"  │ {HIDDEN_OUTPUT}"]),
    ],
)
def test_a_typer_app_says_why_a_checked_result_ends_it(
    options: str, said: list[str], tmp_path: Path
) -> None:
    ended = _program(
        tmp_path,
        f"""
        import typer
        from bake import run

        app = typer.Typer()

        @app.command()
        def main() -> None:
            run("echo why; exit 3", check=False, echo=False, {options}).check_returncode()

        app()
        """,
    )

    assert ended.returncode == 3
    assert re.sub(r"  \d+\.\ds$", "", ended.stderr, flags=re.M).splitlines() == said


@pytest.mark.parametrize(
    ("command", "code"),
    [
        ("exit 3", 3),
        ("kill -KILL $$", 137),
        ("no-such-program", 127),
    ],
)
@pytest.mark.parametrize("options", ["", ", capture_output=True"], ids=["plain", "captured"])
def test_a_typer_app_ends_with_the_code_of_the_command(
    command: str, code: int, options: str, tmp_path: Path
) -> None:
    ended = _program(
        tmp_path,
        f"""
        import typer
        from bake import run

        app = typer.Typer()

        @app.command()
        def main() -> None:
            run({command!r}{options})

        app()
        """,
    )

    assert ended.returncode == code
    assert "Traceback" not in ended.stderr


@pytest.mark.parametrize("options", ["", ", capture_output=True"], ids=["plain", "captured"])
def test_typer_is_never_loaded_for_a_failure(options: str, tmp_path: Path) -> None:
    ended = _program(
        tmp_path,
        f"""
        import subprocess, sys
        from bake import run

        try:
            run("exit 3"{options})
        except subprocess.CalledProcessError as error:
            print(error.returncode, "typer" in sys.modules)
        """,
    )

    assert ended.stdout == "3 False\n"


@pytest.mark.parametrize("options", ["", ", echo=False"], ids=["said", "unsaid"])
def test_a_plain_run_loads_only_the_core(options: str, tmp_path: Path) -> None:
    ended = _program(
        tmp_path,
        f"""
        import sys
        from bake import run

        run("true"{options})
        print([name for name in ("rich", "typer", "pydantic") if name in sys.modules])
        """,
    )

    assert ended.stdout == "[]\n"


# a command of bake itself still refuses them, before it runs anything
@pytest.mark.parametrize("name", ["PLATFORM", "CI", "GITHUB_ACTIONS"])
@ways([name for name, way in WAYS.items() if way.place not in IN_BAKE])
def test_a_variable_meant_for_another_tool_changes_nothing(
    way: str, name: str, tmp_path: Path
) -> None:
    calls: dict[str, Call] = {"passes": ("true", {}), "fails": ("exit 3", {"check": False})}
    (tmp_path / ".env").write_text(f"{name}=linux/amd64\n", encoding="utf-8")

    program = play(tmp_path, way, calls, env={name: "linux/amd64"})

    assert [program.outcome(call).returncode for call in calls] == [0, 3]


def test_an_unknown_option_names_the_function_that_was_called() -> None:
    calls: dict[str, tuple[Callable[..., object], list[object]]] = {
        "run": (run, ["true"]),
        "run_script": (run_script, ["Title", "true"]),
        "run_uv": (run_uv, [["--version"]]),
    }

    for name, (function, given) in calls.items():
        with pytest.raises(TypeError) as raised:
            function(*given, color=False)
        said = str(raised.value)
        assert said == f"{name}() got an unexpected keyword argument 'color'"


@pytest.mark.parametrize(
    "options", ["", "capture_output=True", "capture_output=True, stream=True", "interactive=True"]
)
def test_20_threads_at_once_each_get_their_own_result(options: str, tmp_path: Path) -> None:
    ended = _program(
        tmp_path,
        f"""
        import signal
        from concurrent.futures import ThreadPoolExecutor
        from bake import run

        def play(number):
            result = run(f"echo {{number}}; exit {{number}}", check=False, {options})
            return result.returncode, result.stdout

        numbers = (signal.SIGINT, signal.SIGTERM)
        before = [signal.getsignal(number) for number in numbers]
        with ThreadPoolExecutor(20) as pool:
            got = list(pool.map(play, range(20)))
        assert [signal.getsignal(number) for number in numbers] == before
        texts = [f"{{n}}\\n" if "capture" in {options!r} else None for n in range(20)]
        print("end", got == list(enumerate(texts)))
        """,
    )

    assert ended.returncode == 0, ended.stderr
    assert ended.stdout.endswith("end True\n")


def test_asyncio_runs_it_in_a_thread_and_a_cancel_leaves_the_command(tmp_path: Path) -> None:
    ended = _program(
        tmp_path,
        """
        import asyncio
        import pathlib
        from bake import run

        async def main():
            result = await asyncio.to_thread(run, "echo hi", capture_output=True)
            task = asyncio.create_task(asyncio.to_thread(run, "touch on; sleep 0.5; touch over"))
            while not pathlib.Path("on").exists():
                await asyncio.sleep(0.01)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                print(result.stdout.strip(), "cancelled", pathlib.Path("over").exists(), flush=True)

        asyncio.run(main())
        """,
    )

    assert ended.stdout == "hi cancelled False\n"
    assert wait_until(lambda: (tmp_path / "over").exists(), timeout=5)
