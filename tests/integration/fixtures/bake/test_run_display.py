import shlex
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX shells and terminals", allow_module_level=True)

from tests.utils.interrupt import wait_until
from tests.utils.ways import (
    ALL,
    BAKE,
    CAPTURE,
    CAPTURES,
    WAYS,
    Call,
    Program,
    Way,
    play,
    playing,
    ways,
)

LIVE = ("plain", "shown", "interactive", "thread")
HIDDEN = ("quiet", "captured", "thread-captured")
FOLDED = ("collapsed", "collapsed-capture")
START = "\N{HEAVY RIGHT-POINTING ANGLE QUOTATION MARK ORNAMENT}"
SCRIPTS = ("script", "script-captured")
KEPT = ("quiet", "captured", "thread-captured", "script-captured", "step-captured", "parallel")

# the command makes the word, so that it is in its output but not in its name
MARK = "printf 'mark%s\\n' er"
ODD_BYTES = b"\x1b[31mred\x1b[0m\r\n50%\r100%\n\xff\x00no end"
LINES = "i=0; while [ $i -lt 200 ]; do i=$((i+1)); echo line-$i; done"
ERROR = "printf '::er%s::from the output\\n' ror"

CALLS: dict[str, Call] = {
    "passes": (MARK, {}),
    "fails": (f"{MARK}; exit 3", {}),
    "fails unchecked": (f"{MARK}; exit 3", {"check": False}),
    "passes unsaid": (MARK, {"echo": False}),
    "fails unsaid": (f"{MARK}; exit 3", {"echo": False}),
    "fails unsaid, unchecked": (f"{MARK}; exit 3", {"echo": False, "check": False}),
    "200 lines": (f"{LINES}; exit 1", {}),
}
TIMEOUTS: dict[str, Call] = {
    "times out": (f"{MARK}; exec sleep 30", {"timeout": 1.5}),
    "times out unchecked": (f"{MARK}; exec sleep 30", {"timeout": 1.5, "check": False}),
}
LATE_TIMEOUT: dict[str, Call] = {
    "200 lines, then a timeout": (f"{LINES}; exec sleep 30", {"timeout": 1.5}),
}
MISSING: dict[str, Call] = {"missing": (["no-such-program"], {})}

Played = Callable[[str], Program]


# one program per way makes all the calls, so that the file stays fast
@pytest.fixture(scope="module")
def played(tmp_path_factory: pytest.TempPathFactory) -> Played:
    programs: dict[str, Program] = {}

    def play_once(way: str) -> Program:
        if way not in programs:
            calls = CALLS if way in SCRIPTS else CALLS | MISSING
            # each one takes its whole timeout, so only the ways that look at it make it
            calls |= TIMEOUTS if way in (*LIVE, *HIDDEN) else {}
            calls |= LATE_TIMEOUT if way in (*HIDDEN, "script-captured") else {}
            programs[way] = play(tmp_path_factory.mktemp(way), way, calls, terminal=True)
        return programs[way]

    return play_once


def _output(way: str, *lines: str) -> tuple[list[str], list[str]]:
    # above the result when it was live, else under it
    return (list(lines), []) if way in LIVE else ([], [f"  │ {line}" for line in lines])


@ways([*LIVE, *HIDDEN])
class TestTheTwoLines:
    def test_they_stand_around_the_output(self, way: str, played: Played) -> None:
        live = ["marker"] if way in LIVE else []

        assert played(way).seen("passes") == [f"{START} {MARK}", *live, f"✓ {MARK}  T"]

    def test_a_failure_ends_with_a_cross_and_the_code(self, way: str, played: Played) -> None:
        above, under = _output(way, "marker")
        cmd = f"{MARK}; exit 3"

        assert played(way).seen("fails") == [
            f"{START} {cmd}",
            *above,
            f"✗ {cmd}  exit 3  T",
            *under,
        ]

    def test_an_unchecked_failure_shows_no_hidden_output(self, way: str, played: Played) -> None:
        above, _ = _output(way, "marker")
        cmd = f"{MARK}; exit 3"

        got = played(way).seen("fails unchecked")

        assert got == [f"{START} {cmd}", *above, f"✗ {cmd}  exit 3  T"]

    @pytest.mark.parametrize("name", ["times out", "times out unchecked"])
    def test_a_timeout_ends_with_a_cross(self, way: str, name: str, played: Played) -> None:
        above, under = _output(way, "marker")
        cmd = f"{MARK}; exec sleep 30"

        got = played(way).seen(name)

        assert got == [f"{START} {cmd}", *above, f"✗ {cmd}  timed out  T", *under]

    def test_a_missing_program_ends_with_one_cross(self, way: str, played: Played) -> None:
        first, last = played(way).seen("missing")

        assert first == f"{START} no-such-program"
        assert last.startswith("✗ no-such-program  ")


@ways(FOLDED)
class TestAFold:
    def test_a_pass_leaves_only_the_result(self, way: str, played: Played) -> None:
        assert played(way).seen("passes") == [f"✓ {MARK}  T"]

    def test_a_failure_shows_all_the_output(self, way: str, played: Played) -> None:
        cmd = f"{MARK}; exit 3"
        lines = [line.strip(" │") for line in played(way).seen("200 lines")]

        assert played(way).seen("fails") == [f"✗ {cmd}  exit 3  T", "  │ marker"]
        assert [line for line in lines if line.startswith("line-")] == _numbered(1)

    def test_the_window_moves_while_the_command_runs(self, way: str, tmp_path: Path) -> None:
        program = play(tmp_path, way, {"slow": (f"{MARK}; sleep 0.5", {})})

        assert "marker" in program.printed("slow")
        assert program.seen("slow") == [f"✓ {MARK}; sleep 0.5  T"]


@ways(SCRIPTS)
def test_a_script_ends_with_the_same_result_line(way: str, played: Played) -> None:
    program = played(way)
    live = way == "script"

    passed, failed = program.seen("passes"), program.seen("fails")

    assert "Title" in passed
    assert passed[-1].startswith("✓ ")
    assert passed[-1].endswith("  T")
    assert ("marker" in passed) == live
    assert [line for line in failed if line.startswith("✗ ") and line.endswith("  exit 3  T")]
    assert ("marker" if live else "  │ marker") in failed


@ways([*LIVE, *HIDDEN, *FOLDED, *SCRIPTS])
def test_without_echo_only_a_failure_that_raises_is_said(way: str, played: Played) -> None:
    program = played(way)
    # without its lines a fold has no window: its output is live
    live = ["marker"] if way in LIVE or way in (*FOLDED, "script") else []

    assert program.outcome("passes unsaid").returncode == 0
    assert program.seen("passes unsaid") == live
    assert program.seen("fails unsaid, unchecked") == live
    crosses = [line for line in program.seen("fails unsaid") if line.startswith("✗ ")]
    assert len(crosses) == 1
    assert crosses[0].endswith("  exit 3  T")


@ways([*LIVE, *HIDDEN, *FOLDED, *SCRIPTS])
def test_a_failure_is_said_once_when_the_result_is_checked(way: str, played: Played) -> None:
    program = played(way)
    raised = program.seen("fails unsaid")

    said = program.seen("fails unsaid, unchecked, then checked")

    assert said[0].startswith("✗ ")
    assert said == raised[raised.index(said[0]) :]
    # its lines said so when it ended
    assert program.seen("fails unchecked, then checked") == []


def _numbered(first: int) -> list[str]:
    return [f"line-{number}" for number in range(first, 201)]


@ways([*HIDDEN, "script-captured"])
@pytest.mark.parametrize("name", ["200 lines", "200 lines, then a timeout"])
def test_a_hidden_failure_shows_the_last_50_lines(way: str, name: str, played: Played) -> None:
    program = played(way)

    shown = [line.strip(" │") for line in program.seen(name)]

    assert [line for line in shown if line.startswith("line-")] == _numbered(151)
    if way in CAPTURES:
        assert program.outcome(name).stdout.split() == _numbered(1)


def test_a_plain_run_uses_the_programs_terminal_and_draws_nothing(tmp_path: Path) -> None:
    # `echo` ends the line: the `tty` of Ubuntu 26.04 does not
    cmd = 'exec 3>&1; sleep 0.5; echo "$(tty <&3)"'
    program = play(tmp_path, "plain", {"asks": (cmd, {})}, terminal=True)

    # nothing hides the cursor, goes up or rewrites a line
    raw = bytes(program.screen).split(b"<asks>")[1].split(b"</asks>")[0].replace(b"\r\n", b"\n")
    assert b"\r" not in raw
    assert b"\x1b[?25l" not in raw
    assert program.seen("asks") == [
        f"{START} {cmd}",
        program.terminal,
        f"✓ {cmd}  T",
    ]


@ways(["plain", "captured"])
def test_a_list_is_shown_so_that_it_can_be_pasted_back(way: str, tmp_path: Path) -> None:
    cmd = ["printf", "%s", "fix: a b", "$HOME", "it's", "*", ""]
    calls: dict[str, Call] = {"runs": (cmd, {}), "shows": (cmd, {"dry_run": True})}

    program = play(tmp_path, way, calls)

    for name in calls:
        assert shlex.split(program.seen(name)[0].removeprefix(f"{START} ")) == cmd


# stdout and stderr


@ways(ALL)
def test_what_run_prints_never_reaches_stdout(way: str, tmp_path: Path) -> None:
    (tmp_path / "bytes").write_bytes(ODD_BYTES)
    calls: dict[str, Call] = {
        "passes": ("cat bytes", {}),
        "fails": ("cat bytes; exit 3", {}),
        "times out": ("cat bytes; exec sleep 30", {"timeout": 1.5}),
        "previewed": ("cat bytes", {"dry_run": True}),
    }

    program = play(tmp_path, way, calls, terminal=False)

    assert program.outcome("passes").returncode == 0
    is_live = way not in (*KEPT, "parallel-captured", "captured")
    assert program.out() == (ODD_BYTES * 3 if is_live and _is_shown(way) else b"")


def _is_shown(way: str) -> bool:
    # a fold is live without a terminal
    return way not in CAPTURES or "stream" in WAYS[way].options or way == "collapsed-capture"


@pytest.mark.parametrize(("code", "is_kept"), [(0, False), (3, True)])
def test_a_fold_in_a_step_is_kept_only_when_it_fails(
    code: int, is_kept: bool, tmp_path: Path
) -> None:
    way = Way("step", {"collapse": True}, terminal=True)
    calls: dict[str, Call] = {"runs": (f"{MARK}; sleep 0.5; exit {code}", {})}

    program = play(tmp_path, way, calls, env={"WAYS_RAISE": "1"})

    assert b"marker" in program.screen
    assert ("marker" in "\n".join(program.seen())) == is_kept


@pytest.mark.parametrize(
    ("way", "file"),
    [
        ("shown", "WAYS_STDOUT"),
        ("shown", "WAYS_STDERR"),
        ("collapsed", "WAYS_STDERR"),
        ("collapsed", "WAYS_STDOUT"),
        ("collapsed-capture", "WAYS_STDOUT"),
        ("collapsed-capture", "WAYS_STDERR"),
    ],
)
def test_a_fold_is_live_when_one_of_the_two_is_no_terminal(
    way: str, file: str, tmp_path: Path
) -> None:
    env = {file: str(tmp_path / "file")}

    program = play(tmp_path, way, {"passes": (MARK, {})}, terminal=True, env=env)

    written = (tmp_path / "file").read_text(encoding="utf-8")
    seen = bytes(program.screen).decode()
    assert "marker" in (written if file == "WAYS_STDOUT" else seen)
    # no line is drawn again
    assert "\x1b[?25l" not in written + seen


@ways(["plain", "shown"])
def test_output_goes_to_the_real_stdout(way: str, tmp_path: Path) -> None:
    env = {"WAYS_SETUP": "replaced-stdout"}

    program = play(tmp_path, way, {"passes": (MARK, {})}, env=env)

    assert program.outcome("passes").replaced_stdout == ""
    assert program.out() == b"marker\n"


@ways(["shown", "collapsed-capture", "step-captured", "parallel-captured"])
def test_a_broken_screen_does_not_reach_the_result(way: str, tmp_path: Path) -> None:
    env = {"WAYS_SETUP": "broken-screen"}
    unsaid = {"check": False, "echo": False}
    calls: dict[str, Call] = {
        "200 lines": (f"{LINES}; exit 3", {"check": False}),
        "unsaid": (f"{LINES}; exit 3", unsaid),
    }

    program = play(tmp_path, way, calls, terminal=False, env=env)

    assert program.outcome("200 lines").returncode == 3
    assert program.outcome("200 lines").stdout.split() == _numbered(1)
    assert "BrokenPipe" not in program.outcome("unsaid").said_by_check
    assert "RunError" in program.outcome("unsaid").said_by_check


# `echo=False` with `collapse=True` too: it draws no window and shows the output as it comes
@ways([*LIVE, *FOLDED, "script", "step"])
@pytest.mark.parametrize("echo", [True, False], ids=["said", "unsaid"])
def test_output_is_seen_while_the_command_still_runs(way: str, echo: bool, tmp_path: Path) -> None:
    waits = f"{MARK}; while [ ! -e go ]; do sleep 0.05; done"

    with playing(tmp_path, way, {"waits": (waits, {"echo": echo})}, terminal=True) as program:
        is_seen = wait_until(lambda: b"marker" in program.screen, timeout=10)
        (tmp_path / "go").touch()
        program.end()

    assert is_seen
    assert program.outcome("waits").returncode == 0


# colour


FORCED = {"FORCE_COLOR", "CLICOLOR_FORCE"}
NAMES_VARIABLES = f"{sys.executable} -c 'import os; print(*sorted(os.environ))' > names"


@ways(["plain", "collapsed", "step"])
@pytest.mark.parametrize(
    ("env", "named", "expected"),
    [
        ({}, {}, FORCED),
        ({"NO_COLOR": "1"}, {}, set()),
        ({}, {"NO_COLOR": "1"}, set()),
    ],
    ids=["neither", "inherited", "named"],
)
def test_live_output_keeps_its_colour_unless_no_color_is_set(
    way: str, env: dict[str, str], named: dict[str, str], expected: set[str], tmp_path: Path
) -> None:
    play(tmp_path, way, {"asks": (NAMES_VARIABLES, {"env": named})}, terminal=True, env=env)

    assert _forced(tmp_path) == expected


@ways(["plain", "collapsed", "step"])
def test_no_colour_is_forced_when_stdout_is_elsewhere(way: str, tmp_path: Path) -> None:
    env = {"WAYS_STDOUT": "/dev/null"}

    play(tmp_path, way, {"asks": (NAMES_VARIABLES, {})}, terminal=True, env=env)

    assert _forced(tmp_path) == set()


def _forced(here: Path) -> set[str]:
    return FORCED & set((here / "names").read_text().split())


@ways(["plain", "captured", "shown"])
def test_a_capture_is_never_coloured_in_github_actions(way: str, tmp_path: Path) -> None:
    play(tmp_path, way, {"asks": (NAMES_VARIABLES, {})}, env={"GITHUB_ACTIONS": "true"})

    assert _forced(tmp_path) == (FORCED if way == "plain" else set())


@ways(CAPTURES)
def test_a_capture_is_no_terminal_to_the_command(way: str, tmp_path: Path) -> None:
    program = play(
        tmp_path, way, {"asks": ("test -t 1 || test -t 2", {"check": False})}, terminal=True
    )

    assert program.outcome("asks").returncode == 1


# bake inside bake, and GitHub Actions


@ways(ALL)
@pytest.mark.parametrize("is_nested", [False, True])
def test_of_bakes_own_variables_only_nested_is_passed_on(
    way: str, is_nested: bool, tmp_path: Path
) -> None:
    env = {"_BAKE_X": "1"} | ({"_BAKE_NESTED": "1"} if is_nested else {})
    calls: dict[str, Call] = {"asks": ("env | grep '^_BAKE_' > names; true", {})}

    play(tmp_path, way, calls, env=env)

    is_held = way in CAPTURES or way in ("quiet", "collapsed", "step", "parallel")
    got = (tmp_path / "names").read_text()
    assert got == ("_BAKE_NESTED=1\n" if is_nested or is_held else "")


def test_a_nested_bake_writes_no_control_line_into_a_capture(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "bakefile.py").write_text(
        "from bake import Bakebook, command\n"
        "class Book(Bakebook):\n"
        "    @command()\n"
        "    def broken(self) -> None:\n"
        "        with self.ctx.step('Build'):\n"
        "            self.ctx.run('exit 3')\n"
        "bakebook = Book()\n"
    )
    calls: dict[str, Call] = {"nested": (f"{BAKE} -C {nested} broken", {"check": False})}
    env = {"GITHUB_ACTIONS": "true"}

    def control_lines(way: Way, name: str) -> list[str]:
        outcome = play(tmp_path / name, way, calls, env=env).outcome("nested")
        text = outcome.stdout + outcome.stderr
        assert outcome.returncode == 3
        assert "exit 3" in text
        return [line for line in text.splitlines() if line.lstrip().startswith("::")]

    assert control_lines(Way("subprocess", {**CAPTURE, "text": True}), "without run") != []
    assert control_lines(Way(options=CAPTURE), "with run") == []


def test_github_gets_a_line_break_after_a_shown_capture_but_the_text_does_not(
    tmp_path: Path,
) -> None:
    calls: dict[str, Call] = {"passes": ("printf abc", {})}
    actions = {"GITHUB_ACTIONS": "true"}
    both = str(tmp_path / "both")
    tmp_path.joinpath("apart").mkdir()

    apart = play(tmp_path / "apart", "shown", calls, env=actions)
    play(tmp_path, "shown", calls, env={**actions, "WAYS_STDOUT": both, "WAYS_STDERR": both})

    assert apart.outcome("passes").stdout == "abc"
    assert apart.out() == b"abc"
    assert "\nabc\n" in Path(both).read_text(encoding="utf-8")


@ways(KEPT)
def test_kept_output_is_no_control_line(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {"fails": (f"{ERROR}; exit 3", {})}

    program = play(tmp_path, way, calls, terminal=False, env={"GITHUB_ACTIONS": "true"})

    lines = [line for line in program.seen() if "from the output" in line]
    assert lines
    assert [line for line in lines if line.lstrip().startswith("::error")] == []


@ways([name for name in ALL if name not in SCRIPTS])
def test_the_text_of_a_command_is_no_control_line(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {"fails": ("exit 3\n::error::from the name", {})}

    program = play(tmp_path, way, calls, terminal=False, env={"GITHUB_ACTIONS": "true"})

    assert program.outcome("fails").returncode == 3
    assert "exit 3" in "\n".join(program.seen())
    assert [line for line in program.seen() if line.lstrip().startswith("::error::from")] == []


# secrets


NAMED = tuple(name for name in ALL if name != "interactive")
SECRET: dict[str, Call] = {
    "passes": ("echo hunter2; echo hunter2 >&2", {}),
    "fails": ("echo hunter2; echo hunter2 >&2; exit 3", {}),
    "fails unchecked": ("echo hunter2; exit 3", {"check": False}),
    "times out": ("echo hunter2; exec sleep 30", {"timeout": 0.4}),
    "no folder": ("echo hunter2", {"cwd": "no-such-folder"}),
    "previewed": ("echo hunter2", {"dry_run": True}),
    "cannot be encoded": ("echo hunter2 \ud800", {}),
    "input cannot be encoded": ("cat", {"input": "hunter2 \ud800"}),
}
SECRET_LISTS: dict[str, Call] = {
    "missing": (["hunter2"], {}),
    "a list": (["sh", "-c", "echo hunter2; exit 3"], {}),
}
# redact cannot go with live output, so these ways become quiet ones
REDACTED = tuple(name for name in ALL if name not in ("shown", "interactive", "quiet", *FOLDED))


@pytest.fixture(scope="module")
def played_in_secret(tmp_path_factory: pytest.TempPathFactory) -> Played:
    programs: dict[str, Program] = {}

    def play_once(way: str) -> Program:
        if way not in programs:
            calls = SECRET if way in SCRIPTS else SECRET | SECRET_LISTS
            hidden = {
                name: (cmd, {**given, "redact": True}) for name, (cmd, given) in calls.items()
            }
            here = tmp_path_factory.mktemp(way)
            env = {"WAYS_SETUP": "log"}
            programs[way] = play(here, way, hidden, terminal=False, env=env)
        return programs[way]

    return play_once


class TestASecret:
    @ways(REDACTED)
    def test_it_is_shown_nowhere(self, way: str, played_in_secret: Played) -> None:
        program = played_in_secret(way)
        calls = SECRET if way in SCRIPTS else SECRET | SECRET_LISTS

        assert program.outcome("fails unchecked").returncode == 3
        assert program.outcome("fails").raised
        assert [name for name in calls if "hunter2" in program.leaves(name)] == []
        assert "hunter2" not in program.outcome("fails unchecked").shown_result

    @ways(REDACTED)
    def test_the_result_holds_the_text_and_the_shown_name(
        self, way: str, played_in_secret: Played
    ) -> None:
        outcome = played_in_secret(way).outcome("fails unchecked")

        assert outcome.args == ("Title" if way in SCRIPTS else "<redacted>")
        assert "hunter2" not in outcome.shown_result + outcome.said_by_check
        assert outcome.said_by_check
        assert outcome.stdout == ("hunter2\n" if way in CAPTURES else None)

    @ways(REDACTED)
    def test_a_failure_says_the_output_was_hidden_and_how_to_read_it(
        self, way: str, played_in_secret: Played
    ) -> None:
        outcome = played_in_secret(way).outcome("fails")

        assert (outcome.stdout, outcome.stderr) == (None, None)
        assert "hidden" in outcome.message
        assert "capture_output=True and check=False" in outcome.message
        assert "hunter2" not in outcome.held


@ways(["plain", "captured", "thread"])
@pytest.mark.parametrize("name", ["passes", "previewed"])
def test_a_redacted_command_is_named_so(way: str, name: str, played_in_secret: Played) -> None:
    lines = played_in_secret(way).seen(name)

    assert lines[0] == f"{START} <redacted>"
    assert lines[1:] == ([] if name == "previewed" else ["✓ <redacted>  T"])


@ways(["plain", "captured"])
def test_a_shorter_name_stands_for_a_redacted_command(way: str, tmp_path: Path) -> None:
    options = {"redact": True, "echo_cmd": "deploy"}

    program = play(tmp_path, way, {"passes": ("echo hunter2", options)}, terminal=False)

    assert program.seen("passes") == [f"{START} deploy", "✓ deploy  T"]


@ways(NAMED)
def test_a_shorter_name_stands_for_the_command_everywhere(way: str, tmp_path: Path) -> None:
    calls: dict[str, Call] = {
        "passes": ("true hunter2", {}),
        "fails": ("exit 3; hunter2", {}),
        "times out": ("sleep 30; : hunter2", {"timeout": 0.4}),
        "no folder": ("hunter2", {"cwd": "no-such-folder"}),
        "previewed": ("hunter2", {"dry_run": True}),
        "cannot be encoded": ("hunter2 \ud800", {}),
        "input cannot be encoded": ("cat", {"input": "hunter2 \ud800"}),
    }
    if way not in SCRIPTS:
        calls["missing"] = (["hunter2"], {})
    named = {name: (cmd, {**given, "echo_cmd": "deploy"}) for name, (cmd, given) in calls.items()}

    program = play(tmp_path, way, named, terminal=False, env={"WAYS_SETUP": "log"})

    leaked = {
        name: [line for line in program.leaves(name).splitlines() if "hunter2" in line]
        for name in calls
    }
    assert {name: lines for name, lines in leaked.items() if lines} == {}
    assert "deploy" in "\n".join(program.seen())
    assert "deploy" in (tmp_path / "log").read_text(encoding="utf-8")
    assert program.outcome("fails").cmd == "deploy"
    assert program.outcome("times out").cmd == "deploy"
