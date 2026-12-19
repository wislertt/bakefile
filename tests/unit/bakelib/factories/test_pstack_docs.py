from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from tests.unit.bakelib.factories.utils import (
    HEADER,
    _bake,
    _editable,
    _lint,
)

COMMENTS_DOC = "docs/agents/pstack/comment-sicko.md"
PROSE_DOC = "docs/agents/pstack/unslop.md"
COMMENTS_KEEP = "- Legal or license headers.\n"
COMMENTS_SURPRISE = "- Doc comments that define a public API contract.\n"
PROSE_PLAIN = "- 11\\. One name per thing. Repeat it.\n"


class TestCommentsAndProseDocs:
    def test_sync_writes_both_files_with_the_shared_first_line_and_no_editable_block(
        self, project: Path
    ) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        for path, title, *expected in [
            (COMMENTS_DOC, "# Comment Sicko\n", COMMENTS_KEEP, COMMENTS_SURPRISE),
            (PROSE_DOC, "# Unslop\n", PROSE_PLAIN),
        ]:
            text = (project / path).read_text(encoding="utf-8")
            assert text.startswith(HEADER + title), path
            for line in expected:
                assert line in text, path
            assert "(editable)" not in text, path
            assert _editable(project, path) == {}, path

    def test_the_two_files_hold_the_rules_of_their_kind(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        comments = (project / COMMENTS_DOC).read_text(encoding="utf-8")
        prose = (project / PROSE_DOC).read_text(encoding="utf-8")

        assert "When I am not sure a keep clause applies, the comment dies." in comments
        assert "`MUST KILL`" in comments
        assert "`MUST KILL`" not in prose
        assert "- 28\\. One idea per sentence" in prose
        assert "- 13\\. No em dashes" in prose

    @pytest.mark.parametrize(
        ("path", "line"),
        [
            (COMMENTS_DOC, "- Issue or RFC links that explain a constraint code cannot express.\n"),
            (
                PROSE_DOC,
                "- 28\\. One idea per sentence. Split a sentence the reader has to reread.\n",
            ),
        ],
    )
    def test_a_hand_edit_to_a_fixed_line_fails_lint_as_drift(
        self, project: Path, capsys: pytest.CaptureFixture, path: str, line: str
    ) -> None:
        _bake(project, "mc", "sync")
        file = project / path
        file.write_text(
            file.read_text(encoding="utf-8").replace(line, f"{line}A line of mine.\n"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert f"✗ {path}" in err
        assert "content-drift  exit 2" in err
