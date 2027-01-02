from pathlib import Path

import pytest

from bake.utils.exceptions import BakebookError
from bakelib.spaces.github_actions import (
    ZERV_FLOW,
    ZERV_FLOW_BASE,
    ZervFlowGitHubActionsSpace,
)
from bakelib.spaces.misc import SonarQubeSpace
from bakelib.spaces.node import BunSpace
from bakelib.spaces.python import PythonSpace
from tests.utils.sync import files_of, in_project

LEG_WORKFLOW = ".github/workflows/test-leg.yml"


class PythonFlow(ZervFlowGitHubActionsSpace, PythonSpace):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW


class ScannedPython(SonarQubeSpace, PythonFlow): ...


class ScannedPythonAfterTheFlow(PythonFlow, SonarQubeSpace): ...


class ScannedBun(SonarQubeSpace, ZervFlowGitHubActionsSpace, BunSpace):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW


@pytest.mark.parametrize("space", [ScannedPython, ScannedPythonAfterTheFlow, ScannedBun])
def test_a_bakebook_that_lists_it_gets_the_scan_and_nothing_of_codecov(
    tmp_path: Path, space: type[SonarQubeSpace]
) -> None:
    with in_project(tmp_path):
        space().managed_content_sync()

    files = files_of(tmp_path)
    assert "- name: sonarqube-scan\n" in files[LEG_WORKFLOW]
    assert "id-token: write # SonarQube Cloud secretless analysis\n" in files[LEG_WORKFLOW]
    assert "codecov" not in files[LEG_WORKFLOW]
    assert ".codecov.yml" not in files


def test_with_no_generated_test_workflow_it_fails_at_load() -> None:
    class MyBakebook(SonarQubeSpace, PythonFlow):
        zerv_flow = ZERV_FLOW_BASE

    with pytest.raises(BakebookError, match=r"`SonarQubeSpace` adds its step to the test workflow"):
        MyBakebook()
