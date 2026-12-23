import json
import textwrap
from pathlib import Path

import pytest

from bake.ui import run
from bake.ui.logger import strip_ansi
from bake.utils.settings import ENV__BAKE_RUN_SUMMARY_FILE

# every step only echoes or writes into the fixture folder: no built-in upgrade step is kept
BAKEFILE = """
import json
import os
from pathlib import Path

from bake import Steps, command
from bakelib import (
    UPDATE_PHASES,
    UPDATE_DEFAULT_TIER,
    UPDATE_TIERS,
    BaseSpace,
    UpdateStep,
    UpdateSteps,
)


class HandoverSpace(BaseSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return Steps(
            {
                "greet": UpdateStep(lambda: self.ctx.run("echo greet"), at="project"),
                "remark": UpdateStep(lambda: self._remark("update"), at="project"),
                "greet-after": UpdateStep(lambda: self.ctx.run("echo greet-after"), at="post"),
                "remark-after": UpdateStep(lambda: self._remark("post-update"), at="post"),
                "nested-bake": UpdateStep(lambda: self.ctx.run("bake seen"), at="post"),
            },
            phases=UPDATE_PHASES,
            tiers=UPDATE_TIERS,
            default_tier=UPDATE_DEFAULT_TIER,
        )

    def _remark(self, process: str) -> None:
        Path(f"{process}.pid").write_text(str(os.getpid()))
        self.ctx.summary.warning(f"remark of {process}")

    @command()
    def seen(self) -> None:
        Path("seen.json").write_text(json.dumps(os.environ.get("{summary_file_variable}")))


bakebook = HandoverSpace()
"""


@pytest.fixture
def project(tmp_path: Path, isolate_virtual_env: None) -> Path:
    _ = isolate_virtual_env
    (tmp_path / "bakefile.py").write_text(
        textwrap.dedent(BAKEFILE).replace("{summary_file_variable}", ENV__BAKE_RUN_SUMMARY_FILE)
    )
    return tmp_path


def test_update_prints_one_merged_tally_for_its_two_processes(project: Path) -> None:
    result = run(["bake", "update"], cwd=project, check=False, capture_output=True)

    assert result.returncode == 0, result.stderr
    lines = strip_ansi(result.stderr or "").rstrip().splitlines()
    tallies = [line for line in lines if " passed" in line]
    assert len(tallies) == 1
    # a warning added while a step runs marks that step warned
    assert tallies[0].startswith("! update  3 passed, 2 warned in ")
    assert [line[2:] for line in lines[-3:-1]] == ["remark of update", "remark of post-update"]
    assert lines[-1] == tallies[0]
    assert lines[-4] == ""
    assert [line for line in lines if "post-update" in line] == ["! remark of post-update"]
    assert (project / "update.pid").read_text() != (project / "post-update.pid").read_text()
    assert json.loads((project / "seen.json").read_text()) is None


# a step of each tier on both sides of the process boundary
TIERS_BAKEFILE = """
from functools import partial
from pathlib import Path

from bake import Steps
from bakelib import (
    UPDATE_DEFAULT_TIER,
    UPDATE_PHASES,
    UPDATE_TIERS,
    BaseSpace,
    UpdateStep,
    UpdateSteps,
)


class TiersSpace(BaseSpace):
    def _get_update_steps(self, **options: object) -> UpdateSteps:
        return Steps(
            {
                f"{at}-{tier}": UpdateStep(partial(self._ran, at, tier), tier=tier, at=at)
                for at in ("project", "post")
                for tier in ("project", "tools", "platform")
            },
            phases=UPDATE_PHASES,
            tiers=UPDATE_TIERS,
            default_tier=UPDATE_DEFAULT_TIER,
        ){own_default}

    def _ran(self, at: str, tier: str) -> None:
        with Path(f"{at}.ran").open("a") as ran:
            ran.write(f"{tier}\\n")


bakebook = TiersSpace()
"""
PLATFORM_DEFAULT = '.set_default_tier("platform")'


@pytest.mark.parametrize(
    ("own_default", "flags", "expected"),
    [
        ("", [], ["project", "tools"]),
        ("", ["-s"], ["project", "tools", "platform"]),
        ("", ["-f"], ["project"]),
        (PLATFORM_DEFAULT, [], ["project", "tools", "platform"]),
        (PLATFORM_DEFAULT, ["-f"], ["project", "tools"]),
        (PLATFORM_DEFAULT, ["-ff"], ["project"]),
    ],
    ids=["default", "-s", "-f", "platform default", "platform default -f", "platform default -ff"],
)
def test_both_processes_of_update_run_the_same_tiers(
    own_default: str, flags: list[str], expected: list[str], project: Path
) -> None:
    (project / "bakefile.py").write_text(TIERS_BAKEFILE.replace("{own_default}", own_default))

    result = run(["bake", "update", *flags], cwd=project, check=False, capture_output=True)

    assert result.returncode == 0, result.stderr
    assert (project / "project.ran").read_text().split() == expected
    assert (project / "post.ran").read_text().split() == expected
