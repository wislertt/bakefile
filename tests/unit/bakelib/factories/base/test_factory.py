from pathlib import Path
from textwrap import dedent

from tests.utils.cli import RunCli


def _bakefile(project: Path, body: str) -> Path:
    (project / "bakefile.py").write_text(dedent(body))
    return project


class TestTrackerSlotIsFilledExactlyOnce:
    def test_no_tracker_variant_fails_at_load_naming_the_slot_and_bakebook(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from bakelib import BaseFactory


            class MyBakebook(BaseFactory):
                pass


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code != 0
        output = result.out + result.err
        assert "MyBakebook" in output
        assert "tracker" in output
        assert "LocalMarkdownTrackerFactory" in output

    def test_two_tracker_variants_fail_at_load_naming_both(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from typing import ClassVar

            from bakelib import BaseFactory, BaseSpace, LocalMarkdownTrackerFactory


            class JiraTrackerFactory(BaseSpace):
                factory_slot: ClassVar[str] = "tracker"


            class MyBakebook(LocalMarkdownTrackerFactory, JiraTrackerFactory, BaseFactory):
                pass


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code != 0
        output = result.out + result.err
        assert "tracker" in output
        assert "LocalMarkdownTrackerFactory" in output
        assert "JiraTrackerFactory" in output

    def test_one_tracker_variant_loads(self, run_cli: RunCli, tmp_path: Path) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from bakelib import BaseFactory, LocalMarkdownTrackerFactory, PythonLibSpace


            class MyBakebook(PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory):
                pass


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code == 0, result.out + result.err
        assert "pre-commit" in result.out

    def test_a_subclass_of_a_variant_still_fills_the_slot_once(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        project = _bakefile(
            tmp_path,
            """\
            from bakelib import BaseFactory, LocalMarkdownTrackerFactory


            class MyTrackerFactory(LocalMarkdownTrackerFactory):
                pass


            class MyBakebook(MyTrackerFactory, BaseFactory):
                pass


            bakebook = MyBakebook()
            """,
        )

        result = run_cli("bake", project, ["tools"])

        assert result.exit_code == 0, result.out + result.err
