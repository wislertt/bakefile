import json
import subprocess
import sys
import textwrap

from bake.ui.logger import strip_ansi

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
