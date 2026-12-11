import importlib
import json
import logging
import subprocess
import sys
import textwrap

import pytest

import bake.ui.logger
from bake.ui.logger import deferred, strip_ansi

# a fresh interpreter, where loguru is not imported yet when logging is set up
_PRELUDE = """
import json, logging, sys
from bake import Bakebook

class Book(Bakebook):
    bake_log: str = "info"
    bake_log_verbosity: int = VERBOSITY

def emit_stdlib():
    logging.getLogger("app.module").info("stdlib line")

Book().setup_logging()
"""


def _run(verbosity: int, body: str) -> subprocess.CompletedProcess[str]:
    code = _PRELUDE.replace("VERBOSITY", str(verbosity)) + textwrap.dedent(body)
    return subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )


def test_setup_leaves_loguru_unimported_while_nothing_is_logged() -> None:
    result = _run(0, "emit_stdlib()\nprint(json.dumps('loguru' in sys.modules))")

    assert json.loads(result.stdout) is False
    assert result.stderr == ""


def test_first_stdlib_record_logs_with_its_caller() -> None:
    result = _run(2, "emit_stdlib()")

    err = strip_ansi(result.stderr)
    assert "| INFO     | app.module:emit_stdlib:" in err
    assert "stdlib line" in err


def test_loguru_imported_after_setup_follows_the_config() -> None:
    body = """
    from loguru import logger
    logger.debug("hidden debug line")
    logger.info("shown info line")
    """
    result = _run(2, body)

    err = strip_ansi(result.stderr)
    assert "hidden debug line" not in err
    assert "| INFO     | __main__:<module>:" in err
    assert "shown info line" in err


def test_loguru_imported_after_setup_stays_silent_at_verbosity_zero() -> None:
    result = _run(0, "from loguru import logger\nlogger.warning('silent line')")

    assert result.stderr == ""


def test_bake_logger_export_follows_the_config() -> None:
    result = _run(2, "from bake import logger\nlogger.info('exported logger line')")

    assert "exported logger line" in strip_ansi(result.stderr)


_FRESH_MODULES = ("bake.ui.logger.setup", "bake.ui.logger.utils", "bake.ui.logger.gcp")


@pytest.fixture
def fresh_process(monkeypatch: pytest.MonkeyPatch) -> None:
    # this process imported loguru long ago; hide it and its users so they load again
    for name in list(sys.modules):
        if name == "loguru" or name.startswith("loguru.") or name in _FRESH_MODULES:
            monkeypatch.delitem(sys.modules, name)
    for name in ("setup", "utils", "gcp"):
        if hasattr(bake.ui.logger, name):
            monkeypatch.setattr(bake.ui.logger, name, getattr(bake.ui.logger, name))
    monkeypatch.setattr(sys, "meta_path", list(sys.meta_path))
    monkeypatch.setattr(deferred, "_pending", None)


def test_in_process_setup_waits_while_nothing_reaches_the_level(
    fresh_process: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = fresh_process
    deferred.bootstrap_logging(logging.WARNING, is_pretty_log=True)

    logging.getLogger("app.module").info("quiet line")

    assert "loguru" not in sys.modules
    assert capsys.readouterr().err == ""


def test_in_process_first_record_at_the_level_sets_up_and_logs_it(
    fresh_process: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = fresh_process
    deferred.bootstrap_logging(
        logging.INFO, level_per_module={"": logging.INFO}, is_pretty_log=True
    )

    logging.getLogger("app.module").info("first line")
    logging.getLogger("app.module").info("second line")

    err = strip_ansi(capsys.readouterr().err)
    assert "loguru" in sys.modules
    assert "| INFO     | app.module:" in err
    assert err.count("first line") == 1
    assert err.count("second line") == 1


def test_in_process_loguru_imported_by_a_task_follows_the_config(
    fresh_process: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = fresh_process
    deferred.bootstrap_logging(
        logging.INFO, level_per_module={"": logging.INFO}, is_pretty_log=True
    )

    task_logger = importlib.import_module("loguru").logger
    task_logger.debug("hidden debug line")
    task_logger.info("shown info line")

    err = strip_ansi(capsys.readouterr().err)
    assert "hidden debug line" not in err
    assert "shown info line" in err
    assert not any(isinstance(f, deferred._SetupOnLoguruImport) for f in sys.meta_path)


def test_in_process_lazy_setup_replaces_the_pending_bootstrap(
    fresh_process: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = fresh_process
    deferred.bootstrap_logging(logging.WARNING, is_pretty_log=True)
    deferred.lazy_setup_logging(
        logging.INFO, level_per_module={"": logging.INFO}, is_pretty_log=True
    )

    assert "loguru" not in sys.modules
    logging.getLogger("app.module").info("lazy line")

    assert "lazy line" in strip_ansi(capsys.readouterr().err)


def test_in_process_bootstrap_after_lazy_setup_does_nothing(
    fresh_process: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = fresh_process
    deferred.lazy_setup_logging(
        logging.INFO, level_per_module={"": logging.INFO}, is_pretty_log=True
    )
    deferred.bootstrap_logging(logging.CRITICAL + 1, is_pretty_log=True)

    logging.getLogger("app.module").info("lazy line")

    assert "lazy line" in strip_ansi(capsys.readouterr().err)


def test_in_process_setup_again_keeps_one_loguru_finder(fresh_process: None) -> None:
    _ = fresh_process
    deferred.bootstrap_logging(logging.WARNING)
    deferred.lazy_setup_logging(logging.WARNING)

    finders = [f for f in sys.meta_path if isinstance(f, deferred._SetupOnLoguruImport)]
    assert len(finders) == 1


def test_lazy_logging_names_resolve_to_loguru_and_gcp() -> None:
    import loguru

    from bake.ui.logger import gcp

    assert bake.ui.logger.logger is loguru.logger
    assert bake.ui.logger.GCPJsonSink is gcp.GCPJsonSink
    assert bake.ui.logger.GCPLogKey is gcp.GCPLogKey


def test_loguru_finder_steps_aside_when_loguru_cannot_be_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    finder = deferred._SetupOnLoguruImport()
    monkeypatch.setattr(sys, "meta_path", [finder, *sys.meta_path])
    monkeypatch.setattr(deferred.importlib.util, "find_spec", lambda _name: None)

    assert finder.find_spec("loguru") is None
    assert finder not in sys.meta_path
