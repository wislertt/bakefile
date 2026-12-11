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


WARNING_BAKEFILE = """\
import sys

from bake import Bakebook, InitStep, Steps, Warn, command


class Book(Bakebook):
    def get_lazy_init_steps(self) -> Steps[InitStep]:
        steps = super().get_lazy_init_steps()
        return steps.add(
            {"quota": InitStep(lambda: Warn("quota is at 90%", hint="raise the quota"))}
        )

    @command()
    def long(self) -> None:
        for i in range(200):
            print(f"line {i}", file=sys.stderr, flush=True)


bakebook = Book()
"""


def test_lazy_init_warning_prints_in_the_run_summary_after_command_output(
    tmp_path: Path, run_cli: RunCli
) -> None:
    (tmp_path / "bakefile.py").write_text(WARNING_BAKEFILE)

    captured = run_cli(command=CMD_BAKE, dir_path=tmp_path, args=["long"])

    assert captured.exit_code == 0
    err = [line for line in captured.err.splitlines() if line]
    assert err[-3:] == [
        "line 199",
        "! Lazy-init step 'quota': quota is at 90%",
        "  raise the quota",
    ]
    assert sum("quota is at 90%" in line for line in err) == 1
