import textwrap
from pathlib import Path

import pytest

from bake.ui import console
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.utils.constants import CMD_BAKE
from bake.utils.settings import bake_settings
from tests.utils.cli import RunCli


@pytest.fixture
def raising_bakebook_dir(tmp_path: Path) -> Path:
    (tmp_path / "bakefile.py").write_text(
        textwrap.dedent("""
            from bake import Bakebook, command


            class Raising(Bakebook):
                def __init__(self) -> None:
                    raise ValueError("boom")

                @command()
                def hello(self) -> None:
                    print("hello")


            bakebook = Raising()
        """)
    )
    return tmp_path


@pytest.fixture
def other_name_bakebook_dir(tmp_path: Path) -> Path:
    (tmp_path / "bakefile.py").write_text(
        textwrap.dedent("""
            from bake import Bakebook

            other = Bakebook()
        """)
    )
    return tmp_path


FAILS_TO_LOAD = 'raise ValueError("first\\n::error::second")\n'
COMMAND_RAISES = """
from bake import Bakebook

bakebook = Bakebook()


@bakebook.command()
def hello() -> None:
    raise ValueError("first\\n::error::second")
"""


@pytest.mark.parametrize("github_actions", [False, True])
@pytest.mark.parametrize(
    ("bakefile", "args"), [(FAILS_TO_LOAD, ["-v", "hello"]), (COMMAND_RAISES, ["hello"])]
)
def test_a_traceback_holds_no_live_command_in_github_actions(
    tmp_path: Path,
    run_cli: RunCli,
    monkeypatch: pytest.MonkeyPatch,
    bakefile: str,
    args: list[str],
    github_actions: bool,
) -> None:
    settings = bake_settings.model_copy(update={"github_actions": github_actions})
    monkeypatch.setattr(console, "bake_settings", settings)
    (tmp_path / "bakefile.py").write_text(bakefile)

    captured = run_cli(command=CMD_BAKE, dir_path=tmp_path, args=args)

    assert captured.exit_code == 1
    lines = strip_ansi(captured.err).splitlines()
    shown = lines.index("ValueError: first")
    guard = f"{MARKS.gutter} " if github_actions else ""
    assert lines[shown + 1] == f"{guard}::error::second"


class TestBakebookConstructorRaises:
    @pytest.mark.parametrize("args", [["--help"], ["hello"]])
    def test_shows_error_message_and_exits_non_zero(
        self, raising_bakebook_dir: Path, run_cli: RunCli, args: list[str]
    ) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=raising_bakebook_dir, args=args)

        assert captured.exit_code != 0
        assert "boom" in captured.err
        assert "not found" not in captured.err

    def test_shows_the_message_without_traceback_by_default(
        self, raising_bakebook_dir: Path, run_cli: RunCli
    ) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=raising_bakebook_dir, args=["hello"])

        failure = f"{MARKS.fail} ValueError  the bakebook did not load\n  {MARKS.gutter} boom\n"
        assert failure in captured.err
        assert "Traceback" not in captured.err

    def test_every_line_of_the_message_is_marked_as_outside_text(
        self, tmp_path: Path, run_cli: RunCli
    ) -> None:
        (tmp_path / "bakefile.py").write_text(
            'raise ValueError("first [bold]line[/bold]\\n::error::second")\n'
        )
        captured = run_cli(command=CMD_BAKE, dir_path=tmp_path, args=["hello"])

        assert captured.exit_code == 1
        assert captured.err.splitlines()[:3] == [
            f"{MARKS.fail} ValueError  the bakebook did not load",
            f"  {MARKS.gutter} first [bold]line[/bold]",
            f"  {MARKS.gutter} ::error::second",
        ]

    def test_shows_traceback_when_verbose(
        self, raising_bakebook_dir: Path, run_cli: RunCli
    ) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=raising_bakebook_dir, args=["-v", "hello"])

        assert captured.exit_code != 0
        assert "Traceback" in captured.err
        assert "boom" in captured.err

    def test_version_still_works(self, raising_bakebook_dir: Path, run_cli: RunCli) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=raising_bakebook_dir, args=["--version"])

        assert captured.exit_code == 0, captured.err
        assert "boom" not in captured.err


class TestBakebookNameMissing:
    @pytest.mark.parametrize(
        ("args", "message"),
        [
            (["--help"], "Bakebook `bakebook` not found in `bakefile.py`"),
            (["hello"], "No 'bakebook' found in"),
        ],
    )
    def test_says_not_found(
        self, other_name_bakebook_dir: Path, run_cli: RunCli, args: list[str], message: str
    ) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=other_name_bakebook_dir, args=args)

        assert message in captured.err
