import subprocess
import textwrap
from pathlib import Path

import pytest

from bake.ui import run
from bake.ui.logger import strip_ansi
from bake.ui.look import ASCII_MARKS, UNICODE_MARKS

ROOT_BAKEFILE = """
from bakelib import ForeachCommand, MetaBakebook, SubBakebook

bakebook = MetaBakebook(
    sub_bakebooks=["services/*"],
    foreach_commands={"check-deploy-units": ForeachCommand()},
)
"""

SUB_BAKEFILE = """
from bakelib import BaseDeployableSpace
from bakelib.spaces.deploy_events import UnitDeployEventsSpace


class Service(UnitDeployEventsSpace, BaseDeployableSpace):
    bake_manage_content: bool = False
    service_name: str | None = {service_name!r}


bakebook = Service()
"""


@pytest.fixture
def monorepo(tmp_path: Path, isolate_virtual_env: None) -> Path:
    _ = isolate_virtual_env
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / "bakefile.py").write_text(textwrap.dedent(ROOT_BAKEFILE))
    for folder, service_name in [("services/api", None), ("services/web", "web")]:
        (tmp_path / folder).mkdir(parents=True)
        text = SUB_BAKEFILE.replace("{service_name!r}", repr(service_name))
        (tmp_path / folder / "bakefile.py").write_text(textwrap.dedent(text))
    return tmp_path


def test_foreach_check_deploy_units_fails_only_the_sub_bakebook_naming_its_own_unit(
    monorepo: Path,
) -> None:
    result = run(
        ["bake", "foreach", "-v", "check-deploy-units"],
        cwd=monorepo,
        check=False,
        capture_output=True,
    )
    output = strip_ansi(" ".join(((result.stdout or "") + (result.stderr or "")).split()))

    assert result.returncode == 1
    # a child whose stdout is not UTF-8 (a Windows pipe before Python 3.15) prints ASCII marks
    marks = UNICODE_MARKS if f"{UNICODE_MARKS.start} services/api" in output else ASCII_MARKS
    assert f"{marks.ok} services/api declared by the root bakebook" in output
    assert (
        "web not declared by the root bakebook, which check-regressed-in reads "
        "(it declares: services/web)"
    ) in output
