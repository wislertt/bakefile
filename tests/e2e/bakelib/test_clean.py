import time
from pathlib import Path

import pytest

from tests.utils.startup_e2e import RunCell, StartupSandbox, build_project_level

CLEAN_BAKEFILE = """\
from bakelib import CleanUtils

bakebook = CleanUtils()
"""


def _wait_until_gone(path: Path, timeout: float = 30.0) -> bool:
    # on Windows a helper deletes the venv once bake has exited
    deadline = time.monotonic() + timeout
    while path.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    return not path.exists()


@pytest.mark.parametrize("args", [["clean"], ["clean", "--all"]])
def test_clean_removes_the_venv_bake_runs_from_and_non_ascii_names(
    own_sandbox: StartupSandbox, run_cell: RunCell, args: list[str]
) -> None:
    project = build_project_level(own_sandbox, "project", bakefile=CLEAN_BAKEFILE, extras=("lib",))
    own_sandbox.run(["git", "init", "--quiet"], cwd=project)
    (project / ".gitignore").write_text(".venv/\n*.log\n.env\nsecrets/\n", encoding="utf-8")
    (project / "café.log").write_text("", encoding="utf-8")
    (project / ".env").write_text("", encoding="utf-8")
    (project / "secrets").mkdir()
    (project / "secrets" / ".env").write_text("", encoding="utf-8")
    (project / "secrets" / "junk").write_text("", encoding="utf-8")

    run = run_cell(["bake", *args], cwd=project, sandbox=own_sandbox)

    assert run.result.returncode == 0, run.result.stderr
    assert "Traceback" not in run.result.stderr
    assert not (project / "café.log").exists()
    # .env is a default exclude, which only --all removes
    assert (project / ".env").exists() == ("--all" not in args)
    assert (project / "secrets" / ".env").exists() == ("--all" not in args)
    assert not (project / "secrets" / "junk").exists()
    assert _wait_until_gone(project / ".venv")
