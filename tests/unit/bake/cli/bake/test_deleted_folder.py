import sys
import textwrap
from pathlib import Path

import pytest

from bake.utils.constants import CMD_BAKE, DEFAULT_FILE_NAME
from tests.utils.cli import RunCli

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows refuses to delete a folder in use"
)

BAKEFILE = textwrap.dedent("""
    import shutil
    from pathlib import Path

    from bake import Bakebook, command


    class MyBakebook(Bakebook):
        @command()
        def passes(self) -> None:
            shutil.rmtree(Path.cwd())

        @command()
        def fails(self) -> None:
            shutil.rmtree(Path.cwd())
            self.ctx.run("exit 7")

        @command()
        def raises(self) -> None:
            shutil.rmtree(Path.cwd())
            raise ValueError("its own error")

        @command()
        def after(self) -> None:
            print("after ran")


    bakebook = MyBakebook()
""")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / DEFAULT_FILE_NAME).write_text(BAKEFILE)
    return project


@pytest.mark.parametrize(
    ("task", "exit_code", "shown"),
    [("passes", 0, ""), ("fails", 7, "exit 7"), ("raises", 1, "ValueError: its own error")],
)
def test_a_task_that_deletes_its_folder_keeps_its_own_result(
    project: Path,
    run_cli: RunCli,
    monkeypatch: pytest.MonkeyPatch,
    task: str,
    exit_code: int,
    shown: str,
) -> None:
    monkeypatch.chdir(project)

    captured = run_cli(command=CMD_BAKE, dir_path=None, args=[task])

    assert captured.exit_code == exit_code
    assert shown in captured.err
    assert f"{project} was deleted while the task ran" in captured.err
    assert "FileNotFoundError" not in captured.err


@pytest.mark.parametrize("in_place", [True, False])
def test_a_chain_stops_when_a_task_deletes_the_folder(
    project: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch, in_place: bool
) -> None:
    monkeypatch.chdir(project if in_place else project.parent)

    captured = run_cli(
        command=CMD_BAKE,
        dir_path=None if in_place else project,
        args=["-c", "passes", "after"],
    )

    assert captured.exit_code == 1
    assert "after ran" not in captured.out
    assert f"`bake after` did not run: {project} no longer exists" in captured.err
    assert "FileNotFoundError" not in captured.err
