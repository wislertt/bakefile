from pathlib import Path

import pytest

from tests.utils.cli import CMD_BAKE, RunCli

BAKEFILE = """\
from bake import Bakebook, command


class Book(Bakebook):
    def lazy_init(self) -> None:
        super().lazy_init()
        print("lazy_init ran")

    @command()
    def hello(self) -> None:
        print("hello ran")

    @command()
    def outer(self) -> None:
        print("outer ran")
        self.hello()


bakebook = Book()
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "bakefile.py").write_text(BAKEFILE)
    return tmp_path


def test_command_runs_lazy_init_once_before_its_body(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["hello"])

    assert captured.exit_code == 0
    assert captured.out.splitlines() == ["lazy_init ran", "hello ran"]


def test_command_calling_another_command_runs_lazy_init_once(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["outer"])

    assert captured.exit_code == 0
    assert captured.out.splitlines() == ["lazy_init ran", "outer ran", "hello ran"]


def test_chained_commands_run_lazy_init_once(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["--chain", "hello", "outer"])

    assert captured.exit_code == 0
    assert captured.out.count("lazy_init ran") == 1
    assert captured.out.count("hello ran") == 2


@pytest.mark.parametrize(
    "args",
    [pytest.param([], id="listing"), ["--help"], ["hello", "--help"]],
)
def test_help_and_listing_do_not_run_lazy_init(
    project: Path, run_cli: RunCli, args: list[str]
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=args)

    assert "hello" in captured.out
    assert "lazy_init ran" not in captured.out


def test_tab_completion_does_not_run_lazy_init(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("_BAKE_COMPLETE", "complete_bash")
    monkeypatch.setenv("COMP_WORDS", "bake hel")
    monkeypatch.setenv("COMP_CWORD", "1")

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=[])

    assert "hello" in captured.out
    assert "lazy_init ran" not in captured.out


def test_standalone_command_runs_lazy_init_before_its_body(project: Path, run_cli: RunCli) -> None:
    with (project / "bakefile.py").open("a") as bakefile:
        bakefile.write(
            '\n\n@bakebook.command()\ndef standalone() -> None:\n    print("standalone ran")\n'
        )

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["standalone"])

    assert captured.exit_code == 0
    assert captured.out.splitlines() == ["lazy_init ran", "standalone ran"]
