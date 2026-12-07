import textwrap
from pathlib import Path

import pytest

from bake.utils.constants import CMD_BAKE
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


class TestBakebookConstructorRaises:
    @pytest.mark.parametrize("args", [["--help"], ["hello"]])
    def test_shows_error_message_and_exits_non_zero(
        self, raising_bakebook_dir: Path, run_cli: RunCli, args: list[str]
    ) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=raising_bakebook_dir, args=args)

        assert captured.exit_code != 0
        assert "boom" in captured.err
        assert "not found" not in captured.err

    def test_shows_one_line_without_traceback_by_default(
        self, raising_bakebook_dir: Path, run_cli: RunCli
    ) -> None:
        captured = run_cli(command=CMD_BAKE, dir_path=raising_bakebook_dir, args=["hello"])

        assert "ValueError: boom" in captured.err
        assert "Traceback" not in captured.err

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
