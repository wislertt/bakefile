import re
from pathlib import Path

import pytest

from bake.ui.look import MARKS
from bake.utils.exceptions import BakebookError
from bakelib import BaseFactory, BaseSpace, LocalMarkdownTrackerFactory
from bakelib.factories.steering import SteeringRow
from tests.utils.cli import RunCli

OLD_SEAM = """\
from bakelib import BaseFactory, LocalMarkdownTrackerFactory


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True

    def _get_tracker_steering_rows(self):
        return []


bakebook = MyBakebook()
"""


def _error(owner: str) -> str:
    return (
        f"{owner}: `_get_tracker_steering_rows()` was renamed and is no longer called; "
        "rename it to `_get_steering_rows()`"
    )


def test_a_bakebook_with_the_old_steering_rows_seam_fails_at_load(
    run_cli: RunCli, tmp_path: Path
) -> None:
    (tmp_path / "bakefile.py").write_text(OLD_SEAM, encoding="utf-8")

    result = run_cli("bake", tmp_path, ["tools"])

    assert result.exit_code != 0
    output = " ".join((result.out + result.err).split())
    failure = f"{MARKS.fail} BakebookError the bakebook did not load"
    assert f"{failure} {MARKS.gutter} {_error('MyBakebook')}" in output
    assert "Traceback" not in output


def test_a_variant_with_the_old_seam_fails_where_it_is_defined() -> None:
    with pytest.raises(BakebookError, match=re.escape("OldTracker: `_get_tracker_")):

        class OldTracker(LocalMarkdownTrackerFactory):
            def _get_tracker_steering_rows(self) -> list[SteeringRow]:
                return []


def test_a_mixin_with_the_old_seam_is_named_when_a_factory_lists_it() -> None:
    class OldMixin(BaseSpace):
        def _get_tracker_steering_rows(self) -> list[SteeringRow]:
            return []

    with pytest.raises(BakebookError, match=re.escape("OldMixin: `_get_tracker_")):

        class Composed(OldMixin, LocalMarkdownTrackerFactory, BaseFactory):
            pass
