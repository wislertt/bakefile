from pathlib import Path

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import DesignPrinciplesFactory
from tests.unit.bakelib.factories.utils import (
    CODING_STANDARDS,
    CONTRIBUTING,
    SHARED,
    STEERING,
    MyBakebook,
    WithBakefileTopic,
    _bake,
    _editable,
    _lint,
)
from tests.utils.stepped import documented_lint_steps, plan_rows


class WithDesignPrinciples(DesignPrinciplesFactory, MyBakebook):
    pass


class TestLint:
    def test_lint_reports_a_hand_edit_to_a_managed_part(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        agents = project / "AGENTS.md"
        agents.write_text(
            agents.read_text(encoding="utf-8").replace("multi-context.", "single-context."),
            encoding="utf-8",
        )

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert "✗ AGENTS.md" in err
        assert "content-drift  exit 2" in err

    def test_lint_reports_a_hand_edit_to_the_shared_glossary(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync", bakebook=WithBakefileTopic)
        shared = project / SHARED
        shared.write_text(
            shared.read_text(encoding="utf-8").replace("A class that holds", "A thing that holds"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project, WithBakefileTopic)

        assert code != 0
        assert f"✗ {SHARED}" in strip_ansi(capsys.readouterr().err)

    def test_factory_lint_steps_are_listed_in_the_spaces_doc_tables(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        capsys.readouterr()
        with context(chdir=project):
            WithDesignPrinciples().lint(plan=True)

        rows = plan_rows(capsys.readouterr().out)
        documented = documented_lint_steps()
        for name in (
            "claude-md-link",
            "steering",
            "doc-links",
            "tracker-layout",
            "design-principles",
        ):
            phase, tier, _ = rows[name]
            assert documented[name] == (phase, {tier}), name


STEERING_MARKDOWN = [
    (CODING_STANDARDS, "body", "a bad and good pair where one helps.\n", "## Comments"),
    (CONTRIBUTING, "repo", "the maintainer procedures in `docs/reference/`.\n", "## More to read"),
    ("GLOSSARY-MAP.md", "repo", "this repo's own terms\n", "## Contexts"),
    (STEERING, "repo", "| Navigation, Stale steering |\n", "## Steering map"),
]


class TestNoLabelComments:
    def test_synced_steering_markdown_has_no_editable_comment(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        for path, _, _, _ in STEERING_MARKDOWN:
            assert "(editable)" not in (project / path).read_text(encoding="utf-8"), path

    @pytest.mark.parametrize(
        ("path", "block", "last_line"), [case[:3] for case in STEERING_MARKDOWN]
    )
    def test_an_edit_inside_the_block_survives_a_resync(
        self, project: Path, path: str, block: str, last_line: str
    ) -> None:
        _bake(project, "mc", "sync")
        file = project / path
        before, found, after = file.read_text(encoding="utf-8").rpartition(last_line)
        assert found
        edited = f"{before}{last_line}mine\n{after}"
        file.write_text(edited, encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert file.read_text(encoding="utf-8") == edited
        assert _editable(project, path)[block].endswith(f"{last_line}mine\n")

    @pytest.mark.parametrize(("path", "fixed"), [(case[0], case[3]) for case in STEERING_MARKDOWN])
    def test_an_edit_outside_the_block_fails_lint_as_drift(
        self, project: Path, capsys: pytest.CaptureFixture, path: str, fixed: str
    ) -> None:
        _bake(project, "mc", "sync")
        file = project / path
        assert f"{fixed}\n" in file.read_text(encoding="utf-8")
        file.write_text(
            file.read_text(encoding="utf-8").replace(f"{fixed}\n", f"{fixed} of mine\n"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        err = strip_ansi(capsys.readouterr().err)
        assert f"✗ {path}" in err
        assert "content-drift  exit 2" in err
