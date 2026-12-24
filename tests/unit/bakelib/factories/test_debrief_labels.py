import re
from collections.abc import Mapping
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import BaseFactory, LocalMarkdownTrackerFactory
from tests.utils.cli import exit_code
from tests.utils.markdown import section
from tests.utils.runs import passing_tools

DEBRIEF = "docs/agents/debrief.md"
FAKE_LABEL = "Custom note"
NOTE = f"- **{FAKE_LABEL}**: `docs/guide.md` is reached from nowhere.\n"


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


class LabelledBakebook(MyBakebook):
    def _get_debrief_labels(self) -> Mapping[str, str]:
        return {
            **super()._get_debrief_labels(),
            FAKE_LABEL: "a fact a repo routes itself",
        }


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _bake(project: Path, *args: str, bakebook: type[BaseFactory] = MyBakebook) -> Result:
    obj = context(chdir=project).obj
    return CliRunner().invoke(bakebook()._app, list(args), obj=obj)


def _lint(project: Path, bakebook: type[BaseFactory] = MyBakebook) -> int:
    ctx = context(chdir=project, dry_run=False)
    with ctx, passing_tools(ctx):
        return exit_code(bakebook().lint)


def _labels(project: Path) -> list[str]:
    debrief = (project / DEBRIEF).read_text(encoding="utf-8")
    return re.findall(r"^- \*\*([^*]+)\*\*: ", section(debrief, "Labels"), re.MULTILINE)


def _write_debrief(project: Path) -> None:
    debrief = project / ".tracker" / "archive" / "2026-12-07-note.md"
    debrief.parent.mkdir(parents=True, exist_ok=True)
    debrief.write_text(NOTE, encoding="utf-8")


class TestDebriefLabels:
    def test_a_bakebook_label_is_listed_in_the_debrief_doc(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=LabelledBakebook)

        assert result.exit_code == 0, result.output
        assert _labels(project)[-1] == FAKE_LABEL

    def test_a_shared_label_is_listed_once(self, project: Path) -> None:
        class OverridingBakebook(LabelledBakebook):
            def _get_debrief_labels(self) -> Mapping[str, str]:
                return {
                    **super()._get_debrief_labels(),
                    FAKE_LABEL: "the routes text a child overrides",
                }

        result = _bake(project, "mc", "sync", bakebook=OverridingBakebook)

        assert result.exit_code == 0, result.output
        labels_text = section((project / DEBRIEF).read_text(encoding="utf-8"), "Labels")
        lines = re.findall(rf"^- \*\*{FAKE_LABEL}\*\*: .*$", labels_text, re.MULTILINE)
        assert lines == [f"- **{FAKE_LABEL}**: the routes text a child overrides."]

    def test_a_bakebook_label_makes_a_debrief_line_pass_the_check(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync", bakebook=LabelledBakebook)
        _write_debrief(project)
        capsys.readouterr()

        assert _lint(project, LabelledBakebook) == 0, strip_ansi(capsys.readouterr().err)

    def test_without_the_seam_the_same_line_still_fails(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _write_debrief(project)
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"unknown label `{FAKE_LABEL}`" in strip_ansi(capsys.readouterr().err)

    def test_a_repo_that_renders_its_own_line_and_labels_it_passes(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class LineAndLabel(MyBakebook):
            def _get_debrief_location(self) -> str | None:
                base = super()._get_debrief_location() or ""
                return f"{base}- **{FAKE_LABEL}**: one per run, the line this repo mandates.\n"

            def _get_debrief_labels(self) -> Mapping[str, str]:
                return {
                    **super()._get_debrief_labels(),
                    FAKE_LABEL: "a line the repo renders",
                }

        _bake(project, "mc", "sync", bakebook=LineAndLabel)
        text = (project / DEBRIEF).read_text(encoding="utf-8")
        assert f"- **{FAKE_LABEL}**: one per run, the line this repo mandates." in text
        assert _labels(project)[-1] == FAKE_LABEL
        _write_debrief(project)
        capsys.readouterr()

        assert _lint(project, LineAndLabel) == 0, strip_ansi(capsys.readouterr().err)
