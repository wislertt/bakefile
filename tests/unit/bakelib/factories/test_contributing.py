import re
from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bakelib import (
    BaseFactory,
    LocalMarkdownTrackerFactory,
)
from tests.unit.bakelib.factories.utils import (
    CONTRIBUTING,
    HEADER,
    STEERING,
    SilentTrackerBakebook,
    _above_and_repo_rows,
    _bake,
    _editable,
    _lint,
    _repo_rows,
)

CONTRIBUTING_FIXED = (
    "# Contributing\n\n"
    "## Read first\n\n"
    "- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.\n"
    "- Read `docs/agents/steering.md` before editing a Steering file or reviewing a diff "
    "to one.\n"
    "- Read `docs/agents/pstack/comment-sicko.md` and `docs/agents/pstack/unslop.md` before "
    "reviewing a diff.\n"
    "- Read `GLOSSARY-MAP.md` and the glossaries it lists before naming something new.\n"
    "- Read `docs/adr/` before changing a decision already made.\n\n"
    "## Setup and checks\n\n"
    "- Install [mise](https://mise.jdx.dev/installing-mise.html), then the `bake` CLI: "
    "`mise trust` and `mise install` when the repo's mise config lists bakefile, else "
    "`mise use -g uv 'pipx:bakefile[extras=locked]'`. The alternative is "
    '`uv tool install "bakefile[locked]"`. [Set up a fresh clone]'
    "(https://bakefile.wisl.dev/getting-started/installation#set-up-a-fresh-clone) "
    "has the details.\n"
    "- Set up the repo: `bake setup-dev`, which needs only mise. `-s` also updates the "
    "machine's own packages (macOS only for now), and `-f` runs only the project steps, "
    "once the tools are installed.\n"
    "- Quick automated checks (before you commit): `bake lint`.\n"
    "- Automated checks (before you open a pull request): `bake test`. "
    "Leave `bake lint --all-tiers` to the pull request's CI, and run it locally only "
    "to reproduce a CI failure or when CI does not run it.\n"
    "- Update tools and dependencies: `bake update`.\n"
    "- Every other command: `bake --help`.\n\n"
)
CONTRIBUTING_TICKETS = (
    "## Tickets\n\n"
    "Work is tracked as markdown files under `.tracker/`, committed to git. "
    "Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.\n\n"
)
CONTRIBUTING_MORE = "## More to read\n\n"
CONTRIBUTING_STUB = (
    "List here the docs only this repo has: its architecture, how to write tests, and the "
    "maintainer procedures in `docs/reference/`.\n"
)
HAND_WORKFLOW = "## Workflow\n\n- Run `make check` before a commit.\n"
HAND_CONTRIBUTING = f"# Contributing\n\n{HAND_WORKFLOW}"


class LeafChecks(BaseFactory):
    def _get_pre_pr_commands(self) -> dict[str, str]:
        line = "- Checks of every leaf (before you open a pull request): `bake foreach test`."
        return {**super()._get_pre_pr_commands(), "foreach": line}


class PrePrBakebook(LeafChecks, LocalMarkdownTrackerFactory):
    bake_manage_content = True

    def _get_pre_pr_commands(self) -> dict[str, str]:
        return {**super()._get_pre_pr_commands(), "e2e": "- End-to-end tests: `bake e2e`."}


class TestContributing:
    def test_each_class_adds_its_pre_pr_commands_below_the_pre_pr_checks(
        self, project: Path
    ) -> None:
        result = _bake(project, "mc", "sync", bakebook=PrePrBakebook)

        assert result.exit_code == 0, result.output
        assert (
            "run it locally only to reproduce a CI failure or when CI does not run it.\n"
            "- Checks of every leaf (before you open a pull request): `bake foreach test`.\n"
            "- End-to-end tests: `bake e2e`.\n"
            "- Update tools and dependencies: `bake update`.\n"
        ) in (project / CONTRIBUTING).read_text(encoding="utf-8")

    def test_sync_writes_the_parts_in_order(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / CONTRIBUTING).read_text(encoding="utf-8") == (
            f"{HEADER}{CONTRIBUTING_FIXED}{CONTRIBUTING_TICKETS}{CONTRIBUTING_MORE}"
            f"{CONTRIBUTING_STUB}"
        )

    def test_an_edited_block_survives_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        path = project / CONTRIBUTING
        edited = "- Architecture: `docs/reference/architecture.md`.\n"
        path.write_text(
            path.read_text(encoding="utf-8").replace(CONTRIBUTING_STUB, edited), encoding="utf-8"
        )

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert path.read_text(encoding="utf-8").endswith(f"{CONTRIBUTING_MORE}{edited}")
        assert _editable(project, CONTRIBUTING) == {"repo": edited}

    def test_an_introduction_above_read_first_survives_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        path = project / CONTRIBUTING
        intro = "Solutions are welcome in any language.\n\nOpen an issue first.\n\n"
        introduced = path.read_text(encoding="utf-8").replace(
            "# Contributing\n\n", f"# Contributing\n\n{intro}"
        )
        path.write_text(introduced, encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert path.read_text(encoding="utf-8") == introduced
        assert _editable(project, CONTRIBUTING) == {"intro": intro}

    def test_a_tracker_variant_that_fills_no_seam_gets_no_tickets_part(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=SilentTrackerBakebook)

        assert result.exit_code == 0, result.output
        text = (project / CONTRIBUTING).read_text(encoding="utf-8")
        assert text == f"{HEADER}{CONTRIBUTING_FIXED}{CONTRIBUTING_MORE}{CONTRIBUTING_STUB}"
        assert "tracker" not in text

    def test_force_keeps_a_hand_contributing_md_in_repo_without_a_second_title(
        self, project: Path
    ) -> None:
        path = project / CONTRIBUTING
        path.write_text(HAND_CONTRIBUTING, encoding="utf-8")

        refused = _bake(project, "mc", "sync")
        forced = _bake(project, "mc", "sync", "--force")

        assert refused.exit_code != 0
        assert forced.exit_code == 0, forced.output
        assert path.read_text(encoding="utf-8") == (
            f"{HEADER}{CONTRIBUTING_FIXED}{CONTRIBUTING_TICKETS}{CONTRIBUTING_MORE}{HAND_WORKFLOW}"
        )
        assert _editable(project, CONTRIBUTING) == {"repo": HAND_WORKFLOW}

    def test_a_second_sync_after_takeover_changes_nothing(self, project: Path) -> None:
        (project / CONTRIBUTING).write_text(HAND_CONTRIBUTING, encoding="utf-8")
        _bake(project, "mc", "sync", "--force")
        before = (project / CONTRIBUTING).read_bytes()

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert "managed content up to date" in strip_ansi(result.output)
        assert (project / CONTRIBUTING).read_bytes() == before

    def test_the_steering_map_lists_it_as_a_pointed_bake_row(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        bake_rows, _ = _above_and_repo_rows((project / STEERING).read_text(encoding="utf-8"))
        assert re.search(r"^\| `CONTRIBUTING.md` +\| pointed \|", bake_rows, re.MULTILINE)

    def test_lint_passes_with_a_repo_row_for_the_same_file(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        _repo_rows(project, CONTRIBUTING)
        capsys.readouterr()

        code = _lint(project)

        assert code == 0, strip_ansi(capsys.readouterr().err)

    def test_lint_reports_a_hand_edit_to_a_fixed_part(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        _bake(project, "mc", "sync")
        path = project / CONTRIBUTING
        path.write_text(
            path.read_text(encoding="utf-8").replace("`bake setup-dev`", "`make setup`"),
            encoding="utf-8",
        )
        capsys.readouterr()

        code = _lint(project)

        assert code != 0
        assert f"✗ {CONTRIBUTING}" in strip_ansi(capsys.readouterr().err)
