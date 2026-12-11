import json
from pathlib import Path

from tests.utils.startup_trace import installed_command, run_traced

BAKEFILE = """\
import json
import logging
import sys

from bake import Bakebook, console

bakebook = Bakebook()


@bakebook.command()
def quiet() -> None:
    logging.getLogger("app").info("below the level floor")
    console.echo(json.dumps("loguru" in sys.modules))
"""


def test_a_command_that_logs_nothing_never_imports_loguru(tmp_path: Path) -> None:
    (tmp_path / "bakefile.py").write_text(BAKEFILE)

    run = run_traced([str(installed_command("bake")), "quiet"], cwd=tmp_path)

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert json.loads(run.result.stdout) is False
