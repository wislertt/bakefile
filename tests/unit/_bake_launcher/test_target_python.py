import logging
import sys
from pathlib import Path

import pytest

from _bake_launcher.target_python import find_project_root, logger
from bake.ui.logger import capsys_to_logs, setup_logging
from bake.ui.logger.keys import LogKey


def test_launcher_log_names_the_calling_function(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").touch()
    setup_logging(level_per_module={"": logging.DEBUG})
    find_project_root(tmp_path / "bakefile.py")
    [log] = [log for log in capsys_to_logs(capsys) if log[LogKey.NAME] == "bake.launcher"]
    assert log[LogKey.MESSAGE] == f"Found project root at {tmp_path}"
    assert log[LogKey.FUNCTION_NAME] == "find_project_root"


def test_launcher_logs_nothing_before_logging_is_imported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pyproject.toml").touch()
    setup_logging(level_per_module={"": logging.DEBUG})
    monkeypatch.delitem(sys.modules, "logging")
    assert find_project_root(tmp_path / "bakefile.py") == tmp_path
    assert capsys.readouterr().err == ""


def test_launcher_logger_supports_every_level(capsys: pytest.CaptureFixture[str]) -> None:
    setup_logging(level_per_module={"": logging.DEBUG})
    logger.info("an info record")
    [log] = [log for log in capsys_to_logs(capsys) if log[LogKey.NAME] == "bake.launcher"]
    assert (log[LogKey.LEVEL], log[LogKey.MESSAGE]) == ("INFO", "an info record")
