import json
from pathlib import Path

import pytest

from tests.utils.cli import CMD_BAKE, CMD_BAKEFILE, RunCli

BAKEFILE = """\
import logging

from bake import Bakebook, GCPJsonSink, command
from bake.utils.settings import bake_settings

logging.getLogger("app").warning("loading line")


class Book(Bakebook):
    bake_log: str = "error"
    bake_log_pretty: bool = False

    def setup_logging(self) -> None:
        print("setup_logging ran")
        bake_settings.setup_bake_logging(
            bake_log=self.bake_log,
            verbosity=self.bake_log_verbosity,
            bake_log_pretty=self.bake_log_pretty,
            thread_local_context=self.get_bake_log_thread_local_context(),
            json_sink_class=GCPJsonSink,
        )

    @command()
    def hello(self) -> None:
        logging.getLogger("app").error("command line")
        logging.getLogger("app").warning("command warning")

    @command()
    def again(self) -> None:
        self.setup_logging()
        logging.getLogger("app").error("after same set-up")

    @command()
    def differ(self) -> None:
        self.bake_log_pretty = True
        self.setup_logging()


bakebook = Book()
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "bakefile.py").write_text(BAKEFILE)
    return tmp_path


def _logs(err: str) -> list[dict[str, str]]:
    return [json.loads(line) for line in err.splitlines() if line.startswith("{")]


def _messages(err: str) -> list[str]:
    return [log["message"] for log in _logs(err)]


def test_setup_logging_override_is_used_for_a_commands_logs(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-v", "hello"])

    assert captured.exit_code == 0
    [log] = [log for log in _logs(captured.err) if log["message"] == "command line"]
    assert log["severity"] == "ERROR"


def test_bakebook_bake_log_applies_without_the_option(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-v", "hello"])

    assert "command warning" not in _messages(captured.err)


def test_bake_log_option_wins_over_the_bakebooks_field(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(
        command=CMD_BAKE, dir_path=project, args=["--bake-log", "warning", "-v", "hello"]
    )

    assert "command warning" in _messages(captured.err)


def test_verbosity_option_wins_over_the_bakebooks_field(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["hello"])

    assert captured.exit_code == 0
    assert _logs(captured.err) == []


def test_second_lazy_setup_with_the_same_settings_does_nothing(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-v", "again"])

    assert captured.exit_code == 0
    assert _messages(captured.err).count("after same set-up") == 1


def test_second_lazy_setup_with_different_settings_raises_naming_both(
    project: Path, run_cli: RunCli
) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-v", "differ"])

    assert captured.exit_code == 1
    err = " ".join(captured.err.split())
    assert (
        "LoggingSetupError: Logging is already set up with is_pretty_log=False; "
        "a second set-up asked for is_pretty_log=True"
    ) in err


def test_error_while_loading_a_broken_bakefile_is_logged(project: Path, run_cli: RunCli) -> None:
    with (project / "bakefile.py").open("a") as bakefile:
        bakefile.write('\nraise RuntimeError("broken bakefile")\n')

    captured = run_cli(command=CMD_BAKE, dir_path=project, args=["-v", "hello"])

    assert captured.exit_code == 1
    assert "| WARNING  | app:<module>:" in captured.err
    assert "loading line" in captured.err


def test_bakefile_command_logs_through_the_bootstrap(project: Path, run_cli: RunCli) -> None:
    captured = run_cli(
        command=CMD_BAKEFILE, dir_path=project, args=["-v", "export", "--format", "sh"]
    )

    assert captured.exit_code == 0
    assert "setup_logging ran" not in captured.out
    assert "| WARNING  | app:<module>:" in captured.err


def test_missing_bakefile_logs_through_the_bootstrap(tmp_path: Path, run_cli: RunCli) -> None:
    captured = run_cli(command=CMD_BAKE, dir_path=tmp_path, args=["-vvv", "hello"])

    assert captured.exit_code == 1
    assert "| DEBUG    | bake.bakebook.get:resolve_bakefile_path:" in captured.err
