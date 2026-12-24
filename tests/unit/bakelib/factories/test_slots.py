from pathlib import Path
from textwrap import dedent

import pytest

from bake.ui.look import MARKS
from tests.utils.cli import RunCli

NO_TRACKER = """\
from bakelib import BaseFactory


class MyBakebook(BaseFactory):
    bake_manage_content = True


bakebook = MyBakebook()
"""


def _bakefile(project: Path, body: str) -> Path:
    (project / "bakefile.py").write_text(dedent(body), encoding="utf-8")
    return project


class TestTicketTrackerSlotIsFilledExactlyOnce:
    def test_no_tracker_variant_fails_at_load_naming_the_slot(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        result = run_cli("bake", _bakefile(tmp_path, NO_TRACKER), ["tools"])

        assert result.exit_code != 0
        output = result.out + result.err
        failure = f"{MARKS.fail} BakebookError  the bakebook did not load\n  {MARKS.gutter} "
        assert f"{failure}MyBakebook: the ticket tracker slot is empty" in output
        assert "LocalMarkdownTrackerFactory" in output
        assert "Traceback" not in output

    def test_the_slot_error_shows_on_help_too(self, run_cli: RunCli, tmp_path: Path) -> None:
        result = run_cli("bake", _bakefile(tmp_path, NO_TRACKER), ["--help"])

        assert "the ticket tracker slot is empty" in result.out + result.err

    def test_two_tracker_variants_fail_at_load_naming_both(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from typing import ClassVar

            from bakelib import BaseFactory, BaseSpace, LocalMarkdownTrackerFactory


            class JiraTrackerFactory(BaseSpace):
                factory_slot: ClassVar[str] = "ticket tracker"


            class MyBakebook(LocalMarkdownTrackerFactory, JiraTrackerFactory, BaseFactory):
                bake_manage_content = True


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code != 0
        output = result.out + result.err
        assert "the ticket tracker slot is filled more than once" in output
        assert "LocalMarkdownTrackerFactory and JiraTrackerFactory" in output

    @pytest.mark.parametrize(
        "bases",
        [
            "PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory",
            "BaseFactory, LocalMarkdownTrackerFactory, PythonLibSpace",
        ],
    )
    def test_one_tracker_variant_loads_in_any_base_order(
        self, run_cli: RunCli, tmp_path: Path, bases: str
    ) -> None:
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'project'\n", encoding="utf-8")
        project = _bakefile(
            tmp_path,
            f"""\
            from bakelib import BaseFactory, LocalMarkdownTrackerFactory, PythonLibSpace


            class MyBakebook({bases}):
                bake_manage_content = True


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code == 0, result.out + result.err
        assert "uv" in result.out

    def test_a_subclass_of_a_variant_fills_the_slot_once(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from bakelib import BaseFactory, LocalMarkdownTrackerFactory


            class MyTrackerFactory(LocalMarkdownTrackerFactory):
                pass


            class MyBakebook(BaseFactory, MyTrackerFactory):
                bake_manage_content = True


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code == 0, result.out + result.err


class TestZervFlowFactoryIsNotASlotVariant:
    def test_it_loads_beside_one_tracker_variant(self, run_cli: RunCli, tmp_path: Path) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from bakelib import BaseFactory, LocalMarkdownTrackerFactory, ZervFlowFactory


            class MyBakebook(ZervFlowFactory, LocalMarkdownTrackerFactory, BaseFactory):
                bake_manage_content = True


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code == 0, result.out + result.err

    def test_it_does_not_fill_the_ticket_tracker_slot(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from bakelib import BaseFactory, ZervFlowFactory


            class MyBakebook(ZervFlowFactory, BaseFactory):
                bake_manage_content = True


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code != 0
        assert "MyBakebook: the ticket tracker slot is empty" in result.out + result.err
