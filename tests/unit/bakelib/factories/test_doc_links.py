import re
import subprocess
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib.spaces.base import LintSteps
from tests.unit.bakelib.factories.utils import MyBakebook, _bake, _lint, _write

AREA_README = "src/area/README.md"
ADR = "docs/adr/0001-one-way.md"


class NoDocLinksBakebook(MyBakebook):
    def _get_lint_steps(self, **options: object) -> LintSteps:
        return super()._get_lint_steps(**options).remove("doc-links")


def _git(project: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)


@pytest.fixture
def synced(project: Path, capsys: pytest.CaptureFixture) -> Path:
    _bake(project, "mc", "sync")
    _git(project, "init", "-q")
    capsys.readouterr()
    return project


def _lint_error(project: Path, capsys: pytest.CaptureFixture) -> str:
    _git(project, "add", "-A")
    code = _lint(project)
    err = strip_ansi(capsys.readouterr().err)
    return err if code else ""


class TestDocLinks:
    def test_a_dead_link_in_a_readme_fails_naming_the_line(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, AREA_README, "# Area\n\nWhy: [the ADR](../../docs/adr/0009-gone.md#why).\n")

        err = _lint_error(synced, capsys)

        assert (
            f"{AREA_README}:3: links to `../../docs/adr/0009-gone.md#why`, which does not exist; "
            "fix the link or drop it"
        ) in err
        assert re.search(r"doc-links +exit 2", err)

    @pytest.mark.parametrize(
        "text",
        [
            "![A diagram](gone.svg)\n",
            "[a](<gone page.md>)\n",
            "[a](gone%20page.md)\n",
            '[a](gone.md "Title")\n',
            "[a](gone_(old).md)\n",
            "[a][ref]\n\n[ref]: gone.md\n",
            "[a](/docs/gone.md)\n",
            "[a](gone/)\n",
            "`[code](x.md)` then [a](gone.md)\n",
            "[^top](gone.md)\n",
        ],
    )
    def test_every_form_of_a_dead_link_fails(
        self, synced: Path, capsys: pytest.CaptureFixture, text: str
    ) -> None:
        _write(synced, AREA_README, text)

        assert "which does not exist; fix the link or drop it" in _lint_error(synced, capsys)

    def test_a_dead_link_in_an_adr_or_the_root_readme_fails(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, ADR, "[the area](../../src/area/README.md)\n")
        _write(synced, "README.md", "[the decision](docs/adr/0002-gone.md)\n")

        err = _lint_error(synced, capsys)

        assert f"{ADR}:1: links to `../../src/area/README.md`, which does not exist" in err
        assert "README.md:1: links to `docs/adr/0002-gone.md`, which does not exist" in err

    def test_links_that_work_or_lead_out_of_the_repo_pass(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, "docs/.gitignore", "build/\n")
        _write(synced, "docs/my page.md", "# Page\n")
        _write(
            synced,
            AREA_README,
            "[file](../../docs/my%20page.md#any) [spaced](<../../docs/my page.md>)\n"
            "[folder](../../docs/) [root](/AGENTS.md?plain=1) [heading](#here)\n"
            "[site](https://example.com/gone.md) [mail](mailto:a@example.com)\n"
            "[host](//example.com/x) [issues](../../../../issues) [built](../../docs/build/)\n"
            "`[code](gone.md)` and ``[two ` ticks](gone.md)``\n\n"
            "1. A step:\n\n    ```md\n    [fenced](gone.md)\n    ```\n\n"
            "A note.[^1]\n\n[^1]: Not a link.\n",
        )

        assert _lint_error(synced, capsys) == ""

    @pytest.mark.parametrize(
        "text",
        [
            "[Note]: Run this first.\n",
            "<!-- [a](gone.md) -->\n",
            "<!--\n[a](gone.md)\n-->\n",
            "Run:\n\n    [a](gone.md)\n",
            "> ```md\n> [a](gone.md)\n> ```\n",
            "A `span over\ntwo [a](gone.md) lines` here\n",
            "```md\n[a](gone.md)\n",
            "\\[a](gone.md)\n",
            "A note.[^1]\n\n[^1]: Word\n",
        ],
        ids=[
            "sentence",
            "comment",
            "long-comment",
            "indented-code",
            "quoted-fence",
            "two-line-span",
            "open-fence",
            "escaped",
            "footnote",
        ],
    )
    def test_text_markdown_renders_as_no_link_passes(
        self, synced: Path, capsys: pytest.CaptureFixture, text: str
    ) -> None:
        _write(synced, AREA_README, text)

        assert _lint_error(synced, capsys) == ""

    def test_each_dead_link_names_its_own_line(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(
            synced,
            AREA_README,
            "# Area\n\nOne\n[a](one.md) and\n[![b](two.svg)](three.md).\n\n"
            "- item\n  - [c](four.md)\n\n"
            "| a | b |\n| - | - |\n| x | [d](<five six.md>) |\n",
        )

        err = _lint_error(synced, capsys)

        found = re.findall(rf"{AREA_README}:(\d+): links to `([^`]+)`", err)
        assert found == [
            ("4", "one.md"),
            ("5", "three.md"),
            ("5", "two.svg"),
            ("8", "four.md"),
            ("12", "five six.md"),
        ]

    def test_other_docs_are_left_alone(self, synced: Path, capsys: pytest.CaptureFixture) -> None:
        _write(synced, "docs/notes.md", "[a](gone.md)\n")

        assert _lint_error(synced, capsys) == ""

    def test_a_readme_deleted_from_disk_or_linked_from_elsewhere_is_skipped(
        self, synced: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _write(synced, "docs/area.md", "[a page next to this one](notes.md)\n")
        _write(synced, "docs/notes.md", "# Notes\n")
        _write(synced, "src/old/README.md", "[a](gone.md)\n")
        (synced / "src/area").mkdir()
        (synced / AREA_README).symlink_to("../../docs/area.md")
        _git(synced, "add", "-A")
        (synced / "src/old/README.md").unlink()

        code = _lint(synced)

        assert code == 0, capsys.readouterr().err

    def test_a_repo_can_drop_the_step(self, synced: Path, capsys: pytest.CaptureFixture) -> None:
        _write(synced, AREA_README, "[a](gone.md)\n")
        _git(synced, "add", "-A")

        code = _lint(synced, NoDocLinksBakebook)

        assert code == 0, capsys.readouterr().err
