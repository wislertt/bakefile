import textwrap
from pathlib import Path

import pytest

from bake.utils.constants import CMD_BAKE
from bake.utils.settings import bake_settings
from tests.utils.cli import RunCli

BAKEFILE = textwrap.dedent("""
    from pathlib import Path

    from bake import command
    from bakelib.spaces.python import PythonSpace


    class MyBakebook(PythonSpace):
        greeting: str = "default"

        @command()
        def where(self) -> None:
            print(f"loaded in {LOADED_IN}")
            print(f"called from {self.ctx.invocation_dir}")
            print(f"greeting {self.greeting}")


    LOADED_IN = Path.cwd()
    bakebook = MyBakebook()
""")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    (project / "sub").mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname = 'project'\n")
    (project / ".env").write_text("GREETING=project\n")
    for name in ("bakefile.py", "other.py"):
        (project / name).write_text(BAKEFILE)
    return project


@pytest.fixture
def elsewhere(tmp_path: Path) -> Path:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("GREETING=elsewhere\n")
    return elsewhere


@pytest.mark.parametrize(
    "start, args",
    [
        pytest.param("elsewhere", ["-g"], id="global"),
        pytest.param("elsewhere", ["-g", "-f", "other.py"], id="global-file-name"),
        pytest.param("elsewhere", [], id="global-fallback"),
        pytest.param("elsewhere", ["-C", "../project"], id="relative-chdir"),
        pytest.param("elsewhere", ["-C", "../project", "-f", "other.py"], id="chdir-file-name"),
        pytest.param("project/sub", [], id="walk-up"),
        pytest.param("project", [], id="same-folder"),
    ],
)
@pytest.mark.usefixtures("elsewhere")
def test_a_bakebook_loads_as_if_bake_started_in_its_folder(
    project: Path,
    start: str,
    args: list[str],
    run_cli: RunCli,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start_dir = project.parent / start
    monkeypatch.setattr(bake_settings, "bake_config_dir", project)
    monkeypatch.chdir(start_dir)

    captured = run_cli(command=CMD_BAKE, dir_path=None, args=[*args, "where"])

    assert captured.exit_code == 0, captured.err
    assert captured.out.splitlines() == [
        f"loaded in {project.resolve()}",
        f"called from {start_dir.resolve()}",
        "greeting project",
    ]
    assert Path.cwd() == start_dir.resolve()
