import dataclasses
import inspect
import logging
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import PLAIN_OUTPUT_ENV, Context
from bake.ui import run, run_script, run_uv
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run import main
from bake.ui.run.options import Options, RunKwargs, RunUvKwargs
from bake.ui.run.result import HIDDEN_OUTPUT
from bake.utils.settings import bake_settings
from tests.unit.bake.ui.run.time_out import time_out_once
from tests.utils.errors import all_an_error_holds

SECRET = "SECRETVALUE-do-not-show-123"
INTERACTIVE = (
    "`interactive=True` cannot take `{}`: the command writes straight to the terminal, "
    "bake never reads its output"
)
REDACT = (
    "redact=True hides the output, so it cannot go with {}. "
    'To hide only the command, use echo_cmd="..." instead of redact.'
)
GONE = [
    "color",
    "clean_capture_output",
    "decode_errors",
    "drain_timeout",
    "keep_temp_file",
    "_encoding",
    "shell",
    "executable",
    "preexec_fn",
    "text",
    "stdout",
]


def _print_env(*names: str) -> list[str]:
    return [sys.executable, "-c", f"import os; print([os.environ.get(n) for n in {names}])"]


def _ways(real_ctx: Context) -> list[Callable[..., Any]]:
    return [
        lambda **options: run("true", **options),
        lambda **options: run_script("Title", "true", **options),
        lambda **options: real_ctx.run("true", **options),
        lambda **options: real_ctx.run_script("Title", "true", **options),
    ]


class TestTheSameOptionsEverywhere:
    def test_run_names_each_option_with_its_default(self) -> None:
        parameters = list(inspect.signature(run).parameters.values())[1:]
        fields = dataclasses.fields(Options)

        assert [(p.name, p.default) for p in parameters] == [(f.name, f.default) for f in fields]
        assert len(fields) == 14

    def test_the_wrappers_take_them_all(self) -> None:
        options = {field.name for field in dataclasses.fields(Options)}

        assert RunKwargs.__optional_keys__ == options - {"capture_output"}
        assert RunUvKwargs.__optional_keys__ == options - {"capture_output", "echo_cmd"}

    @pytest.mark.parametrize("option", GONE)
    def test_a_removed_option_is_an_unknown_one(self, option: str, real_ctx: Context) -> None:
        for way in _ways(real_ctx):
            with pytest.raises(TypeError, match=option):
                way(**{option: None})


class TestRefusals:
    @pytest.mark.parametrize(
        ("options", "message"),
        [
            ({"capture_output": True}, INTERACTIVE.format("capture_output=True")),
            ({"stream": True}, INTERACTIVE.format("stream=True")),
            ({"stream": False}, INTERACTIVE.format("stream=False")),
            ({"collapse": True}, INTERACTIVE.format("collapse=True")),
            ({"input": ""}, INTERACTIVE.format("input")),
            (
                {"redact": True},
                INTERACTIVE.format("redact=True") + '; use echo_cmd="..." to hide the command.',
            ),
        ],
        ids=str,
    )
    def test_interactive(self, options: dict[str, Any], message: str, real_ctx: Context) -> None:
        for way in _ways(real_ctx):
            with pytest.raises(ValueError) as raised:
                way(interactive=True, **options)
            assert str(raised.value) == message

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            (
                {"input": "x", "stdin": subprocess.DEVNULL},
                "input and stdin both set the command's stdin; keep one.",
            ),
            (
                {"collapse": True, "stream": False},
                "collapse=True shows the output in a window; drop stream=False.",
            ),
            ({"redact": True, "stream": True}, REDACT.format("stream=True")),
            ({"redact": True, "collapse": True}, REDACT.format("collapse=True")),
        ],
        ids=str,
    )
    def test_the_other_pairs(
        self, options: dict[str, Any], message: str, real_ctx: Context
    ) -> None:
        for way in _ways(real_ctx):
            with pytest.raises(ValueError) as raised:
                way(**options)
            assert str(raised.value) == message

    @pytest.mark.parametrize("value", [SECRET, 1, None], ids=["secret", "int", "none"])
    def test_redact_takes_only_a_bool_and_never_names_the_value(
        self, value: Any, real_ctx: Context
    ) -> None:
        for way in _ways(real_ctx):
            with pytest.raises(TypeError) as raised:
                way(redact=value)
            assert SECRET not in all_an_error_holds(raised.value)

    @pytest.mark.parametrize("dry_run", [False, True])
    def test_a_string_that_is_a_script_names_run_script(self, dry_run: bool) -> None:
        with pytest.raises(ValueError, match=r"run_script\(title, script\)"):
            run("\n  #!/usr/bin/env python3\nprint(1)", dry_run=dry_run)


OWN_ECHO = pytest.mark.skipif(
    sys.platform == "win32", reason="Git's echo.exe splits and expands its command line itself"
)


class TestTheCommand:
    @pytest.mark.parametrize(
        ("cmd", "shown"),
        [
            pytest.param(
                ["echo", "a b", "it's", ""],
                """echo 'a b' 'it'"'"'s' ''""",
                id="quotes",
                marks=OWN_ECHO,
            ),
            pytest.param(
                ("echo", "$HOME", "*"), "echo '$HOME' '*'", id="shell-signs", marks=OWN_ECHO
            ),
            pytest.param("echo $HOME", "echo $HOME", id="string"),
            pytest.param(
                [Path("/bin/echo"), Path("a b")], "/bin/echo 'a b'", id="paths", marks=OWN_ECHO
            ),
        ],
    )
    def test_it_is_printed_so_that_it_can_be_pasted_back(
        self, cmd: Any, shown: str, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        result = run(cmd, capture_output=True)

        assert strip_ansi(capfd.readouterr().err).splitlines()[0] == f"{MARKS.cmd} {shown}"
        assert run(shown, capture_output=True).stdout == result.stdout
        assert result.args == cmd

    @pytest.mark.skipif(sys.platform == "win32", reason="a POSIX program")
    def test_a_bare_path_runs_directly(self, tmp_path: Path) -> None:
        program = tmp_path / "a program"
        program.write_text("#!/bin/sh\necho ran\n")
        program.chmod(0o700)

        assert run(program, capture_output=True).stdout == "ran\n"


class TestEchoCmd:
    @pytest.mark.parametrize("redact", [False, True])
    def test_it_stands_for_the_command_in_lines_and_logs(
        self,
        redact: bool,
        capfd: pytest.CaptureFixture[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        _ = capfd.readouterr()

        with caplog.at_level(logging.DEBUG):
            result = run(["true", SECRET], echo_cmd="log in", redact=redact)

        printed = capfd.readouterr()
        assert SECRET not in printed.out + printed.err
        assert SECRET not in str([vars(record) for record in caplog.records])
        assert "log in" in printed.err
        assert result.args == ("log in" if redact else ["true", SECRET])
        assert (SECRET in repr(result)) is not redact


class TestRedact:
    @pytest.mark.parametrize("check", [True, False])
    def test_a_failure_that_raises_says_how_to_read_the_output(
        self, check: bool, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        try:
            run(f"echo {SECRET}; exit 3", redact=True, check=check)
        except typer.Exit:
            assert check

        printed = capfd.readouterr()
        assert SECRET not in printed.out + printed.err
        assert (HIDDEN_OUTPUT in printed.err) is check

    def test_a_timeout_does_not_hold_the_output(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        said = tmp_path / "said"
        timeout = time_out_once(said.exists, monkeypatch)

        with pytest.raises(subprocess.TimeoutExpired) as raised:
            run(
                f"echo {SECRET}; touch {said}; sleep 60",
                redact=True,
                capture_output=True,
                timeout=timeout,
            )

        assert SECRET not in all_an_error_holds(raised.value)


class TestQuiet:
    def test_a_failure_shows_the_last_50_lines(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        with pytest.raises(typer.Exit):
            run("for i in $(seq 1 80); do echo line $i; done; exit 3", stream=False, echo_cmd="q")

        printed = capfd.readouterr()
        shown = [line for line in strip_ansi(printed.err).splitlines() if "line" in line]
        assert [line.split()[-1] for line in shown] == [str(i) for i in range(31, 81)]
        assert printed.out == ""

    def test_a_failure_the_caller_allows_shows_no_output(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        _ = capfd.readouterr()

        run("echo boom; exit 3", stream=False, check=False, echo_cmd="q")

        printed = capfd.readouterr()
        assert "boom" not in printed.out + printed.err


class TestTheEnvironment:
    NAMES = ("FORCE_COLOR", "CLICOLOR_FORCE", "NO_COLOR", "COLUMNS", "LINES", "UV_NO_PROGRESS")

    @pytest.fixture(autouse=True)
    def clean(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in self.NAMES:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(bake_settings, "github_actions", False)

    @pytest.mark.parametrize("options", [{}, {"stream": True}], ids=["quiet", "shown"])
    def test_a_capture_adds_nothing(self, options: dict[str, Any]) -> None:
        result = run(_print_env(*self.NAMES), capture_output=True, **options)

        assert result.stdout.strip() == str([None] * len(self.NAMES))

    def test_output_to_a_file_adds_nothing(self, capfd: pytest.CaptureFixture[str]) -> None:
        _ = capfd.readouterr()

        run(_print_env(*self.NAMES))

        assert capfd.readouterr().out.strip() == str([None] * len(self.NAMES))

    @pytest.mark.parametrize(
        ("env", "added"),
        [
            ({}, {"FORCE_COLOR": "1", "CLICOLOR_FORCE": "1"}),
            ({"NO_COLOR": "1"}, {"NO_COLOR": "1"}),
            ({"FORCE_COLOR": "3", "CLICOLOR_FORCE": None}, {"FORCE_COLOR": "3"}),
        ],
        ids=["nothing", "no-color", "own-values"],
    )
    @pytest.mark.usefixtures("no_bake")
    def test_live_output_on_a_terminal_gets_only_what_keeps_colour(
        self, env: dict[str, str | None], added: dict[str, str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[dict[str, str]] = []
        monkeypatch.setattr(bake_settings, "no_color", None, raising=False)
        monkeypatch.setattr(main, "_keeps_color", lambda _stream: True)
        real = main.execute

        def spy(command: main.Command, display: Any) -> Any:
            assert command.env is not None
            seen.append(dict(command.env))
            return real(command, display)

        monkeypatch.setattr(main, "execute", spy)
        run("true", env=env)

        inherited = {k: v for k, v in os.environ.items() if not k.startswith("_BAKE_")}
        assert {k: v for k, v in seen[0].items() if inherited.get(k) != v} == added

    @pytest.fixture
    def no_bake(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(bake_settings, "bake_nested", False)

    def test_none_removes_an_inherited_variable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ONLY_IN_PARENT", "x")

        result = run(
            _print_env("ONLY_IN_PARENT"), env={"ONLY_IN_PARENT": None}, capture_output=True
        )

        assert result.stdout.strip() == "[None]"

    def test_plain_output_env_wins_over_an_inherited_force(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FORCE_COLOR", "1")
        monkeypatch.setenv("CLICOLOR_FORCE", "1")

        result = run(_print_env(*self.NAMES[:3]), env=PLAIN_OUTPUT_ENV, capture_output=True)

        assert result.stdout.strip() == "[None, None, '1']"


def test_run_uv_names_its_command(capfd: pytest.CaptureFixture[str]) -> None:
    _ = capfd.readouterr()

    result = run_uv(["--version"])

    assert result.args[1:] == ["--version"]
    assert result.stdout.startswith("uv ")
    assert f"{MARKS.cmd} uv --version" in strip_ansi(capfd.readouterr().err)
