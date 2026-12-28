import errno
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX shells and terminals", allow_module_level=True)

from tests.utils.ways import ALL, CAPTURES, WAYS, Call, Program, Way, play, ways

NO_LIST = ("script", "script-captured")
TAKE_LISTS = tuple(name for name in ALL if name not in NO_LIST)
FOLDED = ("collapsed", "collapsed-capture")
TAKE_INPUT = tuple(name for name in ALL if name != "interactive")

COLOUR = {"FORCE_COLOR", "CLICOLOR_FORCE"}
# a shell sets these for the commands it starts
OF_THE_SHELL = {"PWD", "OLDPWD", "SHLVL", "_"}

# colour codes, CRLF, a character on the edge of a read, bytes that are no text, no last line end
PIECE = b"\x1b[31mred\x1b[0m\r\none\rtwo\n"
MEGABYTE = b"x" * 4095 + "é".encode() + PIECE * 40_000 + b"\xff\xfe\r\n\n\x00no end"
ON_STDERR = b"\x1b[1mwarn\x1b[0m\r\n50%\r100%\n\n\xe2\x82"

SAVES_ENVIRONMENT = "import os; open('env', 'wb').write(repr(dict(os.environ)).encode())"
SAVES_ITEMS = "import sys; open('items', 'w').write(repr(sys.argv[1:]))"
ITEMS = ["a b", "$HOME", "*", "", "it's", Path("a folder/file")]

CALLS: dict[str, Call] = {
    "waits": ("sleep 0.2; echo done > waited", {}),
    **{f"code {code}": (f"exit {code}", {"check": False}) for code in (0, 1, 3)},
    "killed": ("kill -KILL $$", {"check": False}),
    "fails": ("echo out; echo err >&2; exit 3", {}),
    "times out": ("printf 'so far'; exec sleep 30", {"timeout": 1.5, "check": False}),
    "missing in a string": ("no-such-program", {"check": False}),
    "missing in a string, checked": ("no-such-program", {}),
    "shell": ("ps -o args= -p $$ | cat > shell", {}),
    "environment": (f'{sys.executable} -c "{SAVES_ENVIRONMENT}"; mv env env-as-it-is', {}),
    "named environment": (
        f'{sys.executable} -c "{SAVES_ENVIRONMENT}"; mv env env-named',
        {"env": {"NAMED": "1", "PATHLIKE": "/a b", "HOME": None}},
    ),
    "folder": ("pwd -P > where", {"cwd": Path("below")}),
    "inherited stdin": ("cat > from-stdin", {}),
    "closed stdin": ("read answer", {"stdin": subprocess.DEVNULL, "check": False}),
    "pipe": ("false | cat", {"check": False}),
    "set -e": ("set -e\nfalse\ntrue", {"check": False}),
    "redirected": ("echo out > redirected", {}),
    "no folder": ("true", {"cwd": "no-such-folder"}),
}
WITH_A_CAPTURE: dict[str, Call] = {
    "text": ("cat megabyte; cat on-stderr >&2; exit 3", {"check": False}),
}
WITH_A_LIST: dict[str, Call] = {
    "items": ([sys.executable, "-c", SAVES_ITEMS, *ITEMS], {}),
    "missing in a list": (["no-such-program"], {"check": False}),
    "missing in a list, checked": (["no-such-program"], {}),
    "not executable": (["./megabyte"], {}),
    "pipefail": (["bash", "-o", "pipefail", "-c", "false | cat"], {"check": False}),
}
WITH_INPUT: dict[str, Call] = {
    "text in": ("cat > text-in", {"input": "é\r\nsecret-input"}),
    "bytes in": ("cat > bytes-in", {"input": b"\xff\x00secret-input"}),
    "unread": ("true", {"input": "x" * 1_000_000}),
}

Played = Callable[[str], Program]


def _prepare(here: Path) -> None:
    (here / "below").mkdir(parents=True)
    (here / "megabyte").write_bytes(MEGABYTE)
    (here / "on-stderr").write_bytes(ON_STDERR)
    (here / "stdin").write_bytes(b"piped in")


def _calls(way: str) -> dict[str, Call]:
    calls = dict(CALLS)
    if way in TAKE_LISTS:
        calls |= WITH_A_LIST
    if way in CAPTURES:
        calls |= WITH_A_CAPTURE
    if way in TAKE_INPUT:
        calls |= WITH_INPUT
    return calls


# one program per way makes all the calls, so that the file stays fast
@pytest.fixture(scope="module")
def played(tmp_path_factory: pytest.TempPathFactory) -> Played:
    programs: dict[str, Program | Exception] = {}

    def play_once(way: str) -> Program:
        if way not in programs:
            here = tmp_path_factory.mktemp(way)
            _prepare(here)
            variables = {"WAYS_STDIN": str(here / "stdin"), "WAYS_SETUP": "log"}
            try:
                programs[way] = play(here, way, _calls(way), env=variables)
            except (AssertionError, subprocess.TimeoutExpired) as error:
                programs[way] = error
        program = programs[way]
        # a program that hangs is waited for once, not by every test
        if isinstance(program, Exception):
            raise program
        return program

    return play_once


def _is_in_the_log(program: Program, text: str) -> bool:
    return text in (program.here / "log").read_text(encoding="utf-8")


@ways(ALL)
class TestTheCode:
    def test_run_waits_for_the_command(self, way: str, played: Played) -> None:
        assert played(way).outcome("waits").returncode == 0
        assert (played(way).here / "waited").read_text() == "done\n"

    def test_it_is_the_commands_own(self, way: str, played: Played) -> None:
        names = ["code 0", "code 1", "code 3", "killed"]

        got = [played(way).outcome(name).returncode for name in names]

        assert got == [0, 1, 3, -9]

    def test_only_the_shells_last_code_counts(self, way: str, played: Played) -> None:
        got = [played(way).outcome(name).returncode for name in ("pipe", "set -e")]

        assert got == [0, 1]


@ways(TAKE_LISTS)
def test_pipefail_in_a_list_reports_the_first_failure(way: str, played: Played) -> None:
    assert played(way).outcome("pipefail").returncode == 1


@ways(ALL)
class TestWhatRuns:
    def test_a_string_runs_in_bin_sh(self, way: str, played: Played) -> None:
        assert played(way).outcome("shell").returncode == 0
        assert (played(way).here / "shell").read_text().startswith("/bin/sh ")

    def test_the_named_variables_are_added_and_none_removes_one(
        self, way: str, played: Played
    ) -> None:
        program = played(way)
        got = eval((program.here / "env-named").read_text())

        assert (got["NAMED"], got["PATHLIKE"]) == ("1", "/a b")
        assert "HOME" not in got
        assert "HOME" in program.told["environ"]
        assert program.outcome("named environment").variables_are_unchanged

    def test_it_runs_in_the_folder_given(self, way: str, played: Played) -> None:
        where = (played(way).here / "below" / "where").read_text().strip()

        assert where == str((played(way).here / "below").resolve())

    def test_it_inherits_stdin(self, way: str, played: Played) -> None:
        assert (played(way).here / "from-stdin").read_bytes() == b"piped in"

    def test_a_closed_stdin_makes_a_question_fail(self, way: str, played: Played) -> None:
        assert played(way).outcome("closed stdin").returncode == 1

    def test_a_string_can_send_the_output_to_a_file(self, way: str, played: Played) -> None:
        assert (played(way).here / "redirected").read_text() == "out\n"


@ways(ALL)
def test_no_variable_is_added_or_removed(way: str, played: Played) -> None:
    program = played(way)
    got = eval((program.here / "env-as-it-is").read_text())
    own = {k: v for k, v in program.told["environ"].items() if not k.startswith("_BAKE_")}

    differing = {name for name, _ in got.items() ^ own.items()} - OF_THE_SHELL

    shown_on_a_terminal = WAYS[way].terminal and way not in CAPTURES
    assert differing - {"_BAKE_NESTED"} == (COLOUR if shown_on_a_terminal else set())


@ways(TAKE_LISTS)
def test_a_list_arrives_as_it_was_written(way: str, played: Played) -> None:
    assert played(way).outcome("items").returncode == 0
    got = (played(way).here / "items").read_text()
    assert got == repr([str(item) for item in ITEMS])


@ways(TAKE_INPUT)
def test_input_arrives_exact_and_is_never_shown(way: str, played: Played) -> None:
    program = played(way)

    assert (program.here / "text-in").read_bytes() == "é\r\nsecret-input".encode()
    assert (program.here / "bytes-in").read_bytes() == b"\xff\x00secret-input"
    assert program.outcome("unread").returncode == 0
    shown = bytes(program.screen) if WAYS[way].terminal else (program.here / "err").read_bytes()
    assert b"secret-input" not in shown
    assert not _is_in_the_log(program, "secret-input")


def _is_exact(outcome: SimpleNamespace) -> bool:
    return (outcome.returncode, outcome.stdout_bytes, outcome.stderr_bytes) == (
        3,
        MEGABYTE,
        ON_STDERR,
    )


@ways(CAPTURES)
class TestTheTextOfACapture:
    def test_it_is_exact_however_it_looks(self, way: str, played: Played) -> None:
        outcome = played(way).outcome("text")

        assert _is_exact(outcome)
        assert outcome.stdout == MEGABYTE.decode(errors="replace")
        assert outcome.stderr == ON_STDERR.decode(errors="replace")

    def test_it_is_the_same_in_ci_and_under_another_locale(self, way: str, tmp_path: Path) -> None:
        _prepare(tmp_path)
        variables = {"GITHUB_ACTIONS": "true", "CI": "true", "LC_ALL": "C", "PYTHONUTF8": "0"}

        outcome = play(tmp_path, way, WITH_A_CAPTURE, env=variables).outcome("text")

        assert _is_exact(outcome)
        assert outcome.stdout == MEGABYTE.decode(errors="replace")

    def test_a_timeout_holds_the_text_so_far(self, way: str, played: Played) -> None:
        assert played(way).outcome("times out").stdout == "so far"

    def test_it_goes_into_no_log(self, way: str, tmp_path: Path) -> None:
        # made by the command, so the marker is in its output but not in its text
        calls: dict[str, Call] = {
            "passes": ("printf 'mark%s' er", {}),
            "fails": ("printf 'mark%s' er; exit 3", {}),
        }

        program = play(tmp_path, way, calls, env={"WAYS_SETUP": "log"})

        assert [program.outcome(name).stdout for name in calls] == ["marker", "marker"]
        assert _is_in_the_log(program, "Title" if way in NO_LIST else "mark%s")
        assert not _is_in_the_log(program, "marker")


@ways(ALL)
class TestAFailure:
    def test_it_raises_unless_told_not_to(self, way: str, played: Played) -> None:
        assert played(way).outcome("fails").raised
        assert not played(way).outcome("code 3").raised

    def test_a_timeout_always_raises(self, way: str, played: Played) -> None:
        assert played(way).outcome("times out").raised[0] == "TimeoutExpired"

    def test_a_program_missing_in_a_string_is_code_127(self, way: str, played: Played) -> None:
        assert played(way).outcome("missing in a string").returncode == 127
        assert played(way).outcome("missing in a string, checked").returncode == 127

    def test_a_folder_that_is_missing_raises_as_subprocess_does(
        self, way: str, played: Played
    ) -> None:
        outcome = played(way).outcome("no folder")

        assert (outcome.raised[0], outcome.errno) == ("FileNotFoundError", errno.ENOENT)
        assert outcome.more_open_files == 0


@ways(ALL)
def test_a_failure_is_a_run_error(way: str, played: Played) -> None:
    outcome = played(way).outcome("fails")

    assert outcome.raised[0] == "RunError"
    assert "CalledProcessError" in outcome.raised
    text = CALLS["fails"][0]
    assert (outcome.cmd, outcome.returncode) == ("Title" if way in NO_LIST else text, 3)
    # the caller chose the title to stand for the text
    assert way not in NO_LIST or text not in outcome.held + outcome.message
    texts = ("out\n", "err\n") if way in CAPTURES else (None, None)
    assert (outcome.stdout, outcome.stderr) == texts
    assert played(way).outcome("missing in a string, checked").raised[0] == "RunError"


@ways(TAKE_LISTS)
class TestAListThatCannotStart:
    def test_a_missing_program_always_raises(self, way: str, played: Played) -> None:
        for name in ("missing in a list", "missing in a list, checked"):
            outcome = played(way).outcome(name)
            assert (outcome.raised[0], outcome.errno) == ("FileNotFoundError", errno.ENOENT)

    def test_a_file_that_is_not_executable_raises_as_subprocess_does(
        self, way: str, played: Played
    ) -> None:
        outcome = played(way).outcome("not executable")

        assert (outcome.raised[0], outcome.errno) == ("PermissionError", errno.EACCES)
        assert outcome.more_open_files == 0


@ways([name for name, way in WAYS.items() if way.place in ("program", "script")])
def test_every_ending_puts_the_signal_handlers_back(way: str, played: Played) -> None:
    names = [name for name in _calls(way) if not played(way).outcome(name).handlers_are_back]

    # a refused call ends before it could touch a handler, and proves nothing
    assert played(way).outcome("waits").returncode == 0
    assert names == []


LIKE_SUBPROCESS: dict[str, Call] = {
    "a tuple": (("sh", "-c", "exit 0"), {}),
    "an empty list": ([], {}),
    "an empty string": ("", {}),
    "a number in a list": (["echo", 1], {}),
    "a number": (1, {}),
    "a null byte": (["echo", "a\0b"], {}),
    "env with a Path": (["sh", "-c", 'test "$A" = /tmp'], {"env": {"A": Path("/tmp")}}),
    "env with a number": (["true"], {"env": {"A": 1}}),
    "cwd is a file": (["true"], {"cwd": "stdin"}),
    "a list of one": (["true"], {}),
    "a Path as the program": ([Path("/bin/echo")], {}),
    "a bare Path": (Path("/bin/echo"), {}),
    "bytes in a list": ([b"/bin/echo"], {}),
    "a timeout of a list": (["sleep", "9"], {"timeout": 0.2}),
    "a timeout of a string": ("exec sleep 9", {"timeout": 0.2}),
    "a timeout of 0": (["sleep", "9"], {"timeout": 0}),
    "a timeout below 0": (["sleep", "9"], {"timeout": -1}),
    "a timeout in text": (["true"], {"timeout": "5"}),
    "cwd is a number": (["true"], {"cwd": 3}),
    "stdin is a text": (["true"], {"stdin": "text"}),
    "stdin is no open file": (["true"], {"stdin": 9999}),
}
OF_ANOTHER_TYPE: dict[str, Call] = {
    "a number": (["cat"], {"input": 5}),
    "a list of texts": (["cat"], {"input": ["secret"]}),
}


COMPARED = ("plain", "captured", "interactive", "thread")


@pytest.fixture(scope="module")
def played_by_subprocess(tmp_path_factory: pytest.TempPathFactory) -> Program:
    here = tmp_path_factory.mktemp("subprocess")
    _prepare(here)
    return play(here, Way("subprocess"), _with_the_whole_env(LIKE_SUBPROCESS))


def _with_the_whole_env(calls: dict[str, Call]) -> dict[str, Call]:
    # PATH, since `env` of subprocess is the whole environment and that of run() adds to it
    path = {"PATH": "/bin:/usr/bin"}
    return {
        name: (cmd, {**options, "env": {**path, **options["env"]}} if "env" in options else options)
        for name, (cmd, options) in calls.items()
    }


@ways(COMPARED)
def test_what_no_promise_names_is_as_in_subprocess(
    way: str, tmp_path: Path, played_by_subprocess: Program
) -> None:
    _prepare(tmp_path)
    program = play(tmp_path, way, LIKE_SUBPROCESS)

    def ends(by: Program) -> dict[str, object]:
        told = {name: by.outcome(name) for name in LIKE_SUBPROCESS}
        return {
            name: (one.raised[:1], one.errno, one.returncode, one.raised and one.cmd)
            for name, one in told.items()
        }

    assert ends(program) == ends(played_by_subprocess)


@ways(TAKE_INPUT)
def test_input_of_another_type_is_refused_as_in_subprocess(way: str, tmp_path: Path) -> None:
    program = play(tmp_path, way, _as_text(OF_ANOTHER_TYPE) if way in NO_LIST else OF_ANOTHER_TYPE)

    for name in OF_ANOTHER_TYPE:
        assert program.outcome(name).raised[0] == "TypeError"
        assert "secret" not in program.outcome(name).message


def _as_text(calls: dict[str, Call]) -> dict[str, Call]:
    return {name: (" ".join(cmd), options) for name, (cmd, options) in calls.items()}


@ways([name for name in ALL if name not in ("shown", "interactive", "quiet", *FOLDED)])
@pytest.mark.parametrize("options", [{"echo_cmd": "deploy"}, {"redact": True}], ids=str)
def test_a_missing_folder_is_named_though_the_command_is_not(
    way: str, options: dict[str, object], tmp_path: Path
) -> None:
    calls: dict[str, Call] = {"no folder": ("hunter2", {"cwd": "no-such-folder", **options})}

    message = play(tmp_path, way, calls).outcome("no folder").message

    assert "'no-such-folder'" in message
    assert "hunter2" not in message
