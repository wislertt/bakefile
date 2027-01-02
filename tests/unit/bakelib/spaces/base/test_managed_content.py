import hashlib
import json
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any
from unittest.mock import ANY, MagicMock, patch

import pytest
import typer
from typer.testing import CliRunner
from typing_extensions import override

from bake import Context, console
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bake.ui.look import ASCII_MARKS, MARKS
from bakelib.managed_content import ManagedContentError, ManagedFile, view
from bakelib.managed_content.engine import _distribution
from bakelib.refreshable_cache.fnox import FNOX_LOCAL_FILE, _ensure_gitignored
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base.steps import CiStep
from bakelib.spaces.git_hooks import PreCommitSpace
from bakelib.spaces.github_actions import (
    ZERV_FLOW_PYTHON_LIB,
    GitHubActionsSpace,
    SecurityGitHubActionsSpace,
    ZervFlowGitHubActionsSpace,
    ZervFlowJobs,
)
from bakelib.spaces.misc import CodecovSpace, RenovateSpace, SonarQubeSpace
from bakelib.spaces.python.lib import PythonLibSpace
from bakelib.spaces.python.space import PythonSpace
from bakelib.spaces.rust.space import RustSpace
from bakelib.utils import Fetch
from bakelib.utils.gitignore import TemplateNotFoundError, Upstream, read_section
from tests.unit.bakelib.spaces.base import managed_fixtures
from tests.utils.cli import exit_code
from tests.utils.misc import write_pyproject
from tests.utils.post_update import PostUpdateProcess
from tests.utils.quick_cases import mark_slow_except
from tests.utils.runs import passing_tools

HEADER = "managed by bakefile; run `bake mc view <path>` to see what you may edit"
DETACH_HINT = (
    "to keep it as is, call `.detach()` on its entry in `_get_managed_files()` in bakefile.py"
)
OXFMT_CONFIG = Path(__file__).parents[5] / "oxfmt.config.ts"
OXFMT_EXPECTED = (
    Path(__file__).parents[2]
    / "managed_content/expected/bakelib/spaces/base/managed/oxfmt-config.ts.expected"
)


FIXTURES = managed_fixtures.__name__


class ManagedSpace(BaseSpace):
    bake_manage_content = True


class OxfmtSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {"oxfmt.config.ts": super()._get_managed_files()["oxfmt.config.ts"]}


class TwoFileSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {**super()._get_managed_files(), "notes.md": ManagedFile(FIXTURES, "notes.md")}


class FixtureSpace(ManagedSpace):
    template: str = "v1.ts"

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {"config.ts": ManagedFile(FIXTURES, self.template)}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def ctx(project: Path) -> Context:
    return context(chdir=project, dry_run=False)


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


class TestSyncFresh:
    def test_writes_oxfmt_config_with_header_and_locks_it(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        written = (project / "oxfmt.config.ts").read_text()
        assert written == OXFMT_EXPECTED.read_text()
        lock = tomllib.loads((project / "bake.lock").read_text())
        assert lock["version"] == 1
        assert lock["revision"] == 2
        assert lock["managed-content"]["oxfmt.config.ts"] == {
            "template": "bakelib.spaces.base:oxfmt-config.ts",
            "hash": _sha(written),
            "follows": {"repo": ANY},
        }


class TestSyncUpToDate:
    def test_second_sync_changes_nothing(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            before = {p: p.stat().st_mtime_ns for p in project.iterdir()}
            capsys.readouterr()
            ManagedSpace().managed_content_sync()

        assert {p: p.stat().st_mtime_ns for p in project.iterdir()} == before
        assert "managed content up to date" in strip_ansi(capsys.readouterr().err)

    @pytest.mark.parametrize(
        "variant",
        [
            pytest.param(lambda t: t.replace("\n", "\r\n"), id="crlf"),
            pytest.param(lambda t: "\ufeff" + t, id="bom"),
            pytest.param(lambda t: t.removesuffix("\n"), id="no-final-newline"),
        ],
    )
    def test_line_ending_variants_are_not_drift_and_not_rewritten(
        self, ctx: Context, project: Path, variant
    ) -> None:
        config = project / "oxfmt.config.ts"
        with ctx:
            ManagedSpace().managed_content_sync()
            config.write_bytes(variant(config.read_text()).encode())
            before = config.read_bytes()
            ManagedSpace().managed_content_sync()
            with ctx.override_dry_run(True):
                ManagedSpace().lint()

        assert config.read_bytes() == before


class TestSwitchOff:
    def test_setup_dev_and_lint_run_no_managed_content_step(
        self, mock_ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            BaseSpace().setup_dev(fast=2)
            BaseSpace().lint()

        assert list(project.iterdir()) == []
        err = strip_ansi(capsys.readouterr().err)
        assert "managed" not in err
        assert "bake.lock" not in err
        assert OXFMT_CMD in err

    @pytest.mark.parametrize("space", [BaseSpace, GitHubActionsSpace])
    def test_lint_setup_dev_and_update_leave_managed_files_and_lock_as_they_are(
        self, ctx: Context, project: Path, space: type[BaseSpace]
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
        # any managed-content step would write the file back or relock
        (project / "oxfmt.config.ts").unlink()
        lock = project / "bake.lock"
        lock.write_text(lock.read_text().replace("oxfmt.config.ts", "gone.ts"))
        before = _snapshot(project)

        with ctx:
            _lint_exit_code(space(), ctx)
            with patch.object(ctx, "run"):
                space().setup_dev(fast=2)
            with patch.object(ctx, "run", side_effect=PostUpdateProcess().run):
                space().update(fast=2)
                space().post_update()

        assert _snapshot(project) == before

    @pytest.mark.parametrize("space", [BaseSpace, GitHubActionsSpace])
    def test_help_hides_the_managed_content_group(self, space: type[BaseSpace]) -> None:
        result = CliRunner().invoke(space()._app, ["--help"])

        assert result.exit_code == 0, result.output
        help_text = strip_ansi(result.output)
        assert "managed-content" not in help_text
        assert "mc" not in help_text.split()

    @pytest.mark.parametrize("group", ["managed-content", "mc"])
    @pytest.mark.parametrize("command", ["sync", "lock"])
    def test_mc_commands_exit_with_how_to_turn_it_on(
        self, project: Path, group: str, command: str
    ) -> None:
        obj = context(chdir=project).obj
        result = CliRunner().invoke(BaseSpace()._app, [group, command], obj=obj)

        assert result.exit_code == 2
        output = " ".join(strip_ansi(result.output).split())
        assert "managed content is off" in output
        assert "bake_manage_content = True" in output
        assert list(project.iterdir()) == []

    def test_environment_variable_cannot_turn_it_on(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("BAKE_MANAGE_CONTENT", "true")

        with mock_ctx:
            BaseSpace().lint()

        assert "managed" not in strip_ansi(capsys.readouterr().err)


class TestSwitchOn:
    def test_help_lists_the_managed_content_group(self) -> None:
        result = CliRunner().invoke(ManagedSpace()._app, ["--help"])

        assert result.exit_code == 0, result.output
        assert "managed-content" in strip_ansi(result.output)

    # pytest resets the warning filters bakelib sets at import
    @pytest.mark.filterwarnings("ignore:Field name .bake_manage_content.")
    def test_v0_0_94_annotated_switch_still_turns_it_on(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class AnnotatedSpace(BaseSpace):
            bake_manage_content: bool = True  # ty: ignore[incompatible-attribute-override]

        with mock_ctx:
            exit_code(AnnotatedSpace().lint)

        assert "managed-content-drift" in strip_ansi(capsys.readouterr().err)


def _sync_exit_code(space: BaseSpace, **kwargs: bool) -> int:
    return exit_code(lambda: space.managed_content_sync(**kwargs))


def _lint_exit_code(space: BaseSpace, ctx: Context) -> int:
    with passing_tools(ctx):
        return exit_code(space.lint)


def _snapshot(project: Path) -> dict[str, bytes]:
    return {str(p.relative_to(project)): p.read_bytes() for p in project.rglob("*") if p.is_file()}


class TestSyncErrors:
    def test_edit_in_fixed_text_exits_2_naming_the_line_and_writes_nothing(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "oxfmt.config.ts"
        with ctx:
            ManagedSpace().managed_content_sync()
            config.write_text(config.read_text().replace("semi: false", "semi: true"))
            before = _snapshot(project)
            capsys.readouterr()
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        assert _snapshot(project) == before
        err = strip_ansi(capsys.readouterr().err)
        assert "expected '    semi: false,', but line 3 is '    semi: true,'" in err
        assert DETACH_HINT in err
        assert "nothing written" in err

    def test_force_overwrites_an_edit_in_fixed_text(self, ctx: Context, project: Path) -> None:
        config = project / "oxfmt.config.ts"
        with ctx:
            ManagedSpace().managed_content_sync()
            expected = config.read_text()
            config.write_text(expected.replace("semi: false", "semi: true"))
            ManagedSpace().managed_content_sync(force=True)

        assert config.read_text() == expected

    def test_headerless_file_exits_2_and_force_replaces_it(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "oxfmt.config.ts"
        config.write_text("export default {}\n")
        with ctx:
            code = _sync_exit_code(ManagedSpace())
            assert config.read_text() == "export default {}\n"
            assert not (project / "bake.lock").exists()
            ManagedSpace().managed_content_sync(force=True)

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert "without the managed header" in err
        assert DETACH_HINT in err
        assert config.read_text().startswith(f"// {HEADER}\n")

    def test_locked_file_with_header_missing_is_an_error(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "oxfmt.config.ts"
        with ctx:
            ManagedSpace().managed_content_sync()
            config.write_text(config.read_text().split("\n", 1)[1])
            before = _snapshot(project)
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        assert _snapshot(project) == before
        err = strip_ansi(capsys.readouterr().err)
        assert "header missing on a file bake.lock manages" in err
        assert DETACH_HINT not in err

    @pytest.mark.parametrize(
        ("edit", "message"),
        [
            pytest.param(
                lambda t: t.rsplit("\n", 2)[0] + "\n",
                "expected '}', but the file ends at line 3",
                id="file-shorter",
            ),
            pytest.param(
                lambda t: t + "// extra\n",
                "expected the end of the file, but line 5 is '// extra'",
                id="file-longer",
            ),
        ],
    )
    def test_edit_message_names_where_the_file_length_differs(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, edit, message: str
    ) -> None:
        config = project / "config.ts"
        with ctx:
            FixtureSpace().managed_content_sync()
            config.write_text(edit(config.read_text()))
            capsys.readouterr()
            code = _sync_exit_code(FixtureSpace())

        assert code == 2
        assert message in strip_ansi(capsys.readouterr().err)

    def test_edit_message_splits_lines_only_at_newlines(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            FixtureSpace().managed_content_sync()
            config.write_text(config.read_text().replace("{\n", "{\x0c\n"))
            capsys.readouterr()
            code = _sync_exit_code(FixtureSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        # the console drops the form feed, so the line shows without it
        assert "expected 'export default {', but line 2 is 'export default {'" in err

    def test_unlocked_file_with_an_edit_in_fixed_text_exits_2_without_the_upgrade_hint(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "oxfmt.config.ts").write_text(
            OXFMT_CONFIG.read_text().replace("semi: false", "semi: true")
        )
        with ctx:
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert "expected '    semi: false,', but line 3 is '    semi: true,'" in err
        assert "bake mc sync --force" in err
        assert DETACH_HINT in err
        assert "changed since" not in err
        assert not (project / "bake.lock").exists()

    def test_file_that_is_not_utf8_is_an_error(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "oxfmt.config.ts").write_bytes(b"\xff\xfe not text")
        with ctx:
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        assert "oxfmt.config.ts: not UTF-8 text" in strip_ansi(capsys.readouterr().err)
        assert not (project / "bake.lock").exists()

    def test_one_error_writes_no_file(self, ctx: Context, project: Path) -> None:
        (project / "notes.md").write_bytes(b"# hand notes\n")
        with ctx:
            code = _sync_exit_code(TwoFileSpace())

        assert code == 2
        assert _snapshot(project) == {"notes.md": b"# hand notes\n"}

    def test_dry_run_writes_nothing(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync(dry_run=True)

        assert list(project.iterdir()) == []
        rows = strip_ansi(capsys.readouterr().err).splitlines()
        assert f"{MARKS.start} oxfmt.config.ts   would write" in rows
        assert f"{MARKS.start} .worktreeinclude  would write" in rows

    @pytest.mark.usefixtures("project")
    def test_written_and_deleted_files_print_one_row_each(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            TwoFileSpace().managed_content_sync()
            written = strip_ansi(capsys.readouterr().err).splitlines()
            ManagedSpace().managed_content_sync()
            deleted = strip_ansi(capsys.readouterr().err).splitlines()

        assert f"{MARKS.ok} notes.md          written" in written
        assert deleted == [f"{MARKS.ok} notes.md  deleted, no Space produces it"]


class TestSyncLockOnly:
    def test_file_already_matching_is_locked_without_rewriting(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "oxfmt.config.ts"
        config.write_text(OXFMT_CONFIG.read_text())
        before = config.stat().st_mtime_ns
        with ctx:
            OxfmtSpace().managed_content_sync()

        assert config.stat().st_mtime_ns == before
        assert "oxfmt.config.ts" in (project / "bake.lock").read_text()
        err = strip_ansi(capsys.readouterr().err)
        assert f"{MARKS.ok} bake.lock  written" in err
        assert "managed content up to date" in err


class TestDroppedFile:
    def test_file_no_space_produces_is_deleted_and_hand_file_later_left_alone(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            TwoFileSpace().managed_content_sync()
            assert (project / "notes.md").exists()
            ManagedSpace().managed_content_sync()
            assert not (project / "notes.md").exists()
            assert "notes.md" not in (project / "bake.lock").read_text()

            (project / "notes.md").write_text("# my own notes\n")
            ManagedSpace().managed_content_sync()

        assert (project / "notes.md").read_text() == "# my own notes\n"

    def test_file_changed_since_locked_is_kept_with_a_note_and_unlocked(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        notes = project / "notes.md"
        with ctx:
            TwoFileSpace().managed_content_sync()
            notes.write_text(notes.read_text() + "my hand edit\n")
            edited = notes.read_bytes()
            capsys.readouterr()
            ManagedSpace().managed_content_sync()
            first = strip_ansi(capsys.readouterr().err)
            ManagedSpace().managed_content_sync()
            second = strip_ansi(capsys.readouterr().err)

        assert notes.read_bytes() == edited
        assert "notes.md" not in (project / "bake.lock").read_text()
        assert (
            "notes.md: kept, changed since bake wrote it and no Space produces it any more; "
            "it is now a hand file"
        ) in first
        assert "deleted" not in first
        assert "notes.md" not in second

    @pytest.mark.parametrize("dry_run", [False, True])
    def test_deleting_a_file_prints_the_block_edit_the_lock_held(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, dry_run: bool
    ) -> None:
        class JobSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                job = ManagedFile.from_text(
                    "timeout: {% editable timeout %}15{% endeditable %}\n"
                    "runs-on: {% editable runs_on %}linux{% endeditable %}\n"
                )
                return {**super()._get_managed_files(), "job.yml": job}

        job = project / "job.yml"
        with ctx:
            JobSpace().managed_content_sync()
            job.write_text(job.read_text().replace("15", "88"))
            JobSpace().managed_content_lock()
            capsys.readouterr()
            ManagedSpace().managed_content_sync(dry_run=dry_run)

        err = strip_ansi(capsys.readouterr().err)
        assert job.exists() == dry_run
        assert (
            "job.yml: editable block 'timeout' goes with the file, its content is dropped; "
            "move it if you need it:\n    88\n"
        ) in err
        assert "runs_on" not in err

    def test_file_deleted_by_hand_only_loses_its_lock_entry(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            TwoFileSpace().managed_content_sync()
            (project / "notes.md").unlink()
            capsys.readouterr()
            ManagedSpace().managed_content_sync()

        assert not (project / "notes.md").exists()
        assert "notes.md" not in (project / "bake.lock").read_text()
        assert "notes.md" not in strip_ansi(capsys.readouterr().err)

    def test_file_no_longer_utf8_is_kept_as_changed(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        notes = project / "notes.md"
        with ctx:
            TwoFileSpace().managed_content_sync()
            notes.write_bytes(b"\xff\xfe not utf-8\n")
            capsys.readouterr()
            ManagedSpace().managed_content_sync()

        assert notes.read_bytes() == b"\xff\xfe not utf-8\n"
        assert "notes.md" not in (project / "bake.lock").read_text()
        assert "notes.md: kept, changed since bake wrote it" in strip_ansi(capsys.readouterr().err)

    def test_force_keeps_a_changed_file_too(self, ctx: Context, project: Path) -> None:
        notes = project / "notes.md"
        with ctx:
            TwoFileSpace().managed_content_sync()
            notes.write_text(notes.read_text() + "my hand edit\n")
            edited = notes.read_bytes()
            ManagedSpace().managed_content_sync(force=True)

        assert notes.read_bytes() == edited
        assert "notes.md" not in (project / "bake.lock").read_text()

    def test_dry_run_lists_only_files_it_would_delete(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        notes = project / "notes.md"
        with ctx:
            TwoFileSpace().managed_content_sync()
            notes.write_text(notes.read_text() + "my hand edit\n")
            lock_before = (project / "bake.lock").read_text()
            capsys.readouterr()
            ManagedSpace().managed_content_sync(dry_run=True)

        err = strip_ansi(capsys.readouterr().err)
        assert "would delete" not in err
        assert "notes.md: kept" in err
        assert (project / "bake.lock").read_text() == lock_before

    def test_dry_run_reports_the_delete_and_keeps_the_file(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            TwoFileSpace().managed_content_sync()
            capsys.readouterr()
            ManagedSpace().managed_content_sync(dry_run=True)

        assert (project / "notes.md").exists()
        assert f"{MARKS.start} notes.md  would delete" in strip_ansi(capsys.readouterr().err)

    def test_lint_reports_it_as_drift(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            TwoFileSpace().managed_content_sync()
            capsys.readouterr()
            with passing_tools(ctx), pytest.raises(typer.Exit) as exc_info:
                ManagedSpace().lint()

        assert exc_info.value.exit_code == 1
        assert (project / "notes.md").exists()
        assert "notes.md: drift, no Space produces it any more" in strip_ansi(
            capsys.readouterr().err
        )


class DetachableSpace(FixtureSpace):
    detached: bool = False

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        if self.detached:
            files["config.ts"] = files["config.ts"].detach()
        return files


DETACHED_NOTE = "config.ts: detached, bake no longer manages it; its bake.lock entry is dropped"


def _edit_fixed_text(config: Path) -> bytes:
    config.write_text(config.read_text().replace("value: 1", "value: 3"))
    return config.read_bytes()


class TestDetachedFile:
    def test_sync_keeps_a_fixed_text_edit_and_drops_the_lock_entry_with_a_note_once(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            DetachableSpace().managed_content_sync()
            edited = _edit_fixed_text(config)
            capsys.readouterr()
            DetachableSpace(detached=True).managed_content_sync()
            first = strip_ansi(capsys.readouterr().err)
            DetachableSpace(detached=True).managed_content_sync()
            second = strip_ansi(capsys.readouterr().err)

        assert config.read_bytes() == edited
        assert "config.ts" not in (project / "bake.lock").read_text()
        assert DETACHED_NOTE in first
        assert "deleted" not in first
        assert "config.ts" not in second

    def test_lint_reports_no_drift_and_drops_the_lock_entry_with_a_note_once(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            DetachableSpace().managed_content_sync()
            edited = _edit_fixed_text(config)
            capsys.readouterr()
            first_code = _lint_exit_code(DetachableSpace(detached=True), ctx)
            first = strip_ansi(capsys.readouterr().err)
            second_code = _lint_exit_code(DetachableSpace(detached=True), ctx)
            second = strip_ansi(capsys.readouterr().err)

        assert (first_code, second_code) == (0, 0)
        assert config.read_bytes() == edited
        assert "config.ts" not in (project / "bake.lock").read_text()
        assert DETACHED_NOTE in first
        assert "config.ts" not in second

    def test_setup_dev_keeps_a_fixed_text_edit(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            DetachableSpace().managed_content_sync()
            edited = _edit_fixed_text(config)
            capsys.readouterr()
            with patch.object(ctx, "run"):
                DetachableSpace(detached=True).setup_dev(fast=2)

        assert config.read_bytes() == edited
        assert "config.ts" not in (project / "bake.lock").read_text()
        assert DETACHED_NOTE in strip_ansi(capsys.readouterr().err)

    def test_update_keeps_a_fixed_text_edit(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            DetachableSpace().managed_content_sync()
            edited = _edit_fixed_text(config)
            capsys.readouterr()
            with patch.object(ctx, "run", side_effect=PostUpdateProcess().run):
                DetachableSpace(detached=True).update(fast=2)
            # stands in for the `bake post-update` subprocess update runs last
            DetachableSpace(detached=True).post_update()

        assert config.read_bytes() == edited
        assert "config.ts" not in (project / "bake.lock").read_text()
        assert strip_ansi(capsys.readouterr().err).count(DETACHED_NOTE) == 1

    def test_path_with_no_file_gets_nothing_written(self, ctx: Context, project: Path) -> None:
        with ctx:
            DetachableSpace(detached=True).managed_content_sync()
            code = _lint_exit_code(DetachableSpace(detached=True), ctx)

        assert code == 0
        assert not (project / "config.ts").exists()

    def test_missing_template_does_not_block(self, ctx: Context, project: Path) -> None:
        config = project / "config.ts"
        with ctx:
            DetachableSpace().managed_content_sync()
            edited = _edit_fixed_text(config)
            missing = DetachableSpace(template="missing.ts", detached=True)
            sync_code = _sync_exit_code(missing)
            force_code = _sync_exit_code(missing, force=True)
            lint_code = _lint_exit_code(missing, ctx)

        assert (sync_code, force_code, lint_code) == (0, 0, 0)
        assert config.read_bytes() == edited

    def test_reattached_file_that_still_matches_keeps_its_blocks_and_is_locked(
        self, ctx: Context, project: Path
    ) -> None:
        ci = project / "ci.yml"
        with ctx:
            DetachableBlocksSpace().managed_content_sync()
            bumped = ci.read_text().replace("version: 1.0", "version: 1.1")
            ci.write_text(bumped)
            DetachableBlocksSpace(detached=True).managed_content_sync()
            assert "ci.yml" not in (project / "bake.lock").read_text()
            DetachableBlocksSpace().managed_content_sync()

        assert ci.read_text() == bumped
        assert _lock_entry(project, "ci.yml")["editable"] == {"version": "1.1"}

    def test_reattached_file_with_a_fixed_text_edit_exits_2_and_force_writes_the_template(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            DetachableSpace().managed_content_sync()
            expected = config.read_text()
            DetachableSpace(detached=True).managed_content_sync()
            edited = _edit_fixed_text(config)
            capsys.readouterr()
            code = _sync_exit_code(DetachableSpace())
            assert config.read_bytes() == edited
            DetachableSpace().managed_content_sync(force=True)

        assert code == 2
        assert "bake mc sync --force" in strip_ansi(capsys.readouterr().err)
        assert config.read_text() == expected
        assert "config.ts" in (project / "bake.lock").read_text()


class TestUpgrade:
    def test_template_change_with_current_lock_rewrites_the_file(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            FixtureSpace(template="v1.ts").managed_content_sync()
            FixtureSpace(template="v2.ts").managed_content_sync()

        assert (
            project / "config.ts"
        ).read_text() == f"// {HEADER}\nexport default {{\n    value: 2,\n}}\n"
        assert 'template = "' in (project / "bake.lock").read_text()
        assert ":v2.ts" in (project / "bake.lock").read_text()

    def test_template_change_with_unlocked_edit_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            FixtureSpace(template="v1.ts").managed_content_sync()
            config.write_text(config.read_text().replace("value: 1", "value: 3"))
            code = _sync_exit_code(FixtureSpace(template="v2.ts"))

        assert code == 2
        assert "expected '    value: 2,', but line 3 is '    value: 3,'" in strip_ansi(
            capsys.readouterr().err
        )


class TestLock:
    def test_unparsable_lock_exits_2_with_mc_lock_hint(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "bake.lock").write_text("<<<<<<< HEAD\n")
        with ctx:
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        assert "bake mc lock" in strip_ansi(capsys.readouterr().err)
        assert not (project / "oxfmt.config.ts").exists()

    def test_mc_lock_rebuilds_an_unparsable_lock_from_the_files(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            good = (project / "bake.lock").read_text()
            (project / "bake.lock").write_text("<<<<<<< HEAD\n")
            ManagedSpace().managed_content_lock()

        assert (project / "bake.lock").read_text() == good

    def test_mc_lock_records_a_file_that_reads_without_writing_it(
        self, ctx: Context, project: Path
    ) -> None:
        config = project / "oxfmt.config.ts"
        config.write_text(OXFMT_CONFIG.read_text())
        with ctx:
            ManagedSpace().managed_content_lock()

        lock = tomllib.loads((project / "bake.lock").read_text())
        assert lock["managed-content"]["oxfmt.config.ts"]["hash"] == _sha(config.read_text())

    @pytest.mark.parametrize(
        ("lock", "message"),
        [
            pytest.param("version = 2\n", "unsupported version 2", id="version"),
            pytest.param(
                "version = 1\nmanaged-content = 1\n", "`managed-content` is not a table", id="table"
            ),
            pytest.param(
                'version = 1\n[managed-content."a.ts"]\ntemplate = "bakefile:a.ts"\n',
                "entry 'a.ts' needs string `template` and `hash`",
                id="entry",
            ),
            pytest.param(
                'version = 1\n[managed-content."a.ts"]\ntemplate = "bakefile:a.ts"\n'
                'hash = "sha256:0"\neditable.a = 1\n',
                "entry 'a.ts' needs string `editable` values",
                id="editable",
            ),
        ],
    )
    def test_malformed_lock_exits_2_with_mc_lock_hint(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, lock: str, message: str
    ) -> None:
        (project / "bake.lock").write_text(lock)
        with ctx:
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert message in err
        assert "bake mc lock" in err
        assert not (project / "oxfmt.config.ts").exists()

    def test_lint_does_not_rebuild_an_unparsable_lock(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "bake.lock").write_text("<<<<<<< HEAD\n")
        with ctx, passing_tools(ctx), pytest.raises(typer.Exit) as exc_info:
            ManagedSpace().lint()

        assert exc_info.value.exit_code == 1
        err = strip_ansi(capsys.readouterr().err)
        assert "managed-content-drift  exit 2" in err
        assert "bake mc lock" in err
        assert (project / "bake.lock").read_text() == "<<<<<<< HEAD\n"


OXFMT_CMD = 'oxfmt --no-error-on-unmatched-pattern "**/'


class TestLint:
    @pytest.mark.usefixtures("project")
    def test_drift_exits_1_and_is_checked_before_oxfmt_runs(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            ManagedSpace().lint()

        assert exc_info.value.exit_code == 1
        err = strip_ansi(capsys.readouterr().err)
        assert "bake mc sync" in err
        assert err.index("oxfmt.config.ts: drift") < err.index(OXFMT_CMD)

    def test_clean_checks_drift_then_runs_oxfmt(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            capsys.readouterr()
            with ctx.override_dry_run(True):
                ManagedSpace().lint()

        err = strip_ansi(capsys.readouterr().err)
        assert err.index("managed content up to date") < err.index(OXFMT_CMD)

    def test_error_fails_the_drift_step_with_exit_2(
        self, mock_ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "oxfmt.config.ts").write_text("export default {}\n")
        with mock_ctx, pytest.raises(typer.Exit) as exc_info:
            ManagedSpace().lint()

        assert exc_info.value.exit_code == 1
        assert "managed-content-drift  exit 2" in strip_ansi(capsys.readouterr().err)

    def test_relocks_a_stale_lock(self, ctx: Context, project: Path) -> None:
        (project / "oxfmt.config.ts").write_text(OXFMT_CONFIG.read_text())
        with ctx, passing_tools(ctx):
            OxfmtSpace().lint()

        assert "oxfmt.config.ts" in (project / "bake.lock").read_text()


class TestSetupDev:
    def test_syncs_before_the_clean(
        self, mock_ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            ManagedSpace().setup_dev(fast=2)

        err = strip_ansi(capsys.readouterr().err)
        assert err.index("oxfmt.config.ts   would write") < err.index("git ls-files --others")
        assert list(project.iterdir()) == []

    def test_writes_managed_files(self, ctx: Context, project: Path) -> None:
        with ctx, patch.object(ctx, "run"):
            ManagedSpace().setup_dev(fast=2)

        assert (project / "oxfmt.config.ts").read_text().startswith(f"// {HEADER}\n")
        assert (project / "bake.lock").exists()


class TestHookComposition:
    def test_most_derived_space_wins_a_path(self, ctx: Context, project: Path) -> None:
        class OverrideSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {
                    **super()._get_managed_files(),
                    "oxfmt.config.ts": ManagedFile(FIXTURES, "v1.ts"),
                }

        with ctx:
            OverrideSpace().managed_content_sync()

        assert (project / "oxfmt.config.ts").read_text() == (
            f"// {HEADER}\nexport default {{\n    value: 1,\n}}\n"
        )

    def test_diamond_collects_every_branch_once(self, ctx: Context, project: Path) -> None:
        class LeftSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {**super()._get_managed_files(), "left.ts": ManagedFile(FIXTURES, "v1.ts")}

        class RightSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {**super()._get_managed_files(), "right.ts": ManagedFile(FIXTURES, "v2.ts")}

        class DiamondSpace(LeftSpace, RightSpace):
            pass

        with ctx:
            DiamondSpace().managed_content_sync()

        lock = tomllib.loads((project / "bake.lock").read_text())
        assert sorted(lock["managed-content"]) == [
            ".gitignore",
            ".worktreeinclude",
            "left.ts",
            "oxfmt.config.ts",
            "right.ts",
        ]


def _single_file_space(path: str, template: str) -> BaseSpace:
    class SingleFileSpace(ManagedSpace):
        def _get_managed_files(self) -> dict[str, ManagedFile]:
            return {path: ManagedFile(FIXTURES, template)}

    return SingleFileSpace()


class TestTemplates:
    @pytest.mark.parametrize(
        ("path", "template", "header"),
        [
            (".gitignore", "ignore", f"# {HEADER}"),
            (".dockerignore", "ignore", f"# {HEADER}"),
            (".worktreeinclude", "ignore", f"# {HEADER}"),
            ("docs/adr/.gitkeep", "ignore", f"# {HEADER}"),
            ("config.yml", "fixed.yml", f"# {HEADER}"),
            ("config.ts", "v1.ts", f"// {HEADER}"),
            ("docs/notes.md", "notes.md", f"<!-- {HEADER} -->"),
        ],
    )
    def test_header_uses_the_file_types_comment_syntax(
        self, ctx: Context, project: Path, path: str, template: str, header: str
    ) -> None:
        with ctx:
            _single_file_space(path, template).managed_content_sync()
            written = (project / path).read_text()
            _single_file_space(path, template).managed_content_sync()

        assert written.split("\n", 1)[0] == header
        assert (project / path).read_text() == written

    @pytest.mark.parametrize(
        ("path", "template", "message"),
        [
            ("config.json", "plain.json", "plain .json has no comments"),
            ("notes.txt", "notes.md", "unsupported file type"),
            ("missing.ts", "missing.ts", "not found"),
        ],
    )
    def test_template_load_error_exits_2_and_writes_nothing(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        path: str,
        template: str,
        message: str,
    ) -> None:
        with ctx:
            code = _sync_exit_code(_single_file_space(path, template))

        assert code == 2
        assert message in strip_ansi(capsys.readouterr().err)
        assert list(project.iterdir()) == []

    def test_managed_file_without_a_package_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class NoPackageSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"config.ts": ManagedFile(None, "v1.ts")}

        with ctx:
            code = _sync_exit_code(NoPackageSpace())

        assert code == 2
        assert (
            "template v1.ts: give ManagedFile a package, or use ManagedFile.from_text"
            in strip_ansi(capsys.readouterr().err)
        )
        assert list(project.iterdir()) == []

    def test_managed_file_from_a_package_that_cannot_be_imported_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class MissingPackageSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"config.ts": ManagedFile("mc_no_such_pkg", "v1.ts")}

        with ctx:
            code = _sync_exit_code(MissingPackageSpace())

        assert code == 2
        assert "template mc_no_such_pkg:v1.ts: package 'mc_no_such_pkg' cannot be imported" in (
            strip_ansi(capsys.readouterr().err)
        )
        assert list(project.iterdir()) == []


def _make_package(root: Path, name: str) -> None:
    (root / name).mkdir(parents=True)
    (root / name / "__init__.py").write_text("")


def _make_dist_info(site: Path, dist: str, direct_url: dict) -> None:
    info = site / f"{dist.replace('-', '_')}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: 1.0\n")
    (info / "direct_url.json").write_text(json.dumps(direct_url))


class TestTemplateKey:
    def test_key_is_the_package_and_name_as_written(self) -> None:
        assert ManagedFile("bakelib.space", "x.ts").key == "bakelib.space:x.ts"

    def test_text_with_package_and_name_keys_like_a_file(self) -> None:
        assert ManagedFile.from_text("a\n", package="pkg.sub", name="x.ts").key == "pkg.sub:x.ts"

    def test_text_without_package_and_name_keys_as_the_repo(self) -> None:
        managed_file = ManagedFile.from_text("a\n")
        assert (managed_file.key, managed_file.key_for("x.ts")) == ("repo", "repo:x.ts")

    def test_text_with_only_package_or_name_raises(self) -> None:
        with pytest.raises(ManagedContentError, match="give both package and name, or neither"):
            ManagedFile.from_text("a\n", package="pkg")


class TestUpgradeHintDistribution:
    def test_installed_package_uses_its_distribution_name(self) -> None:
        assert _distribution("typer") == "typer"

    def test_editable_package_uses_the_distribution_installed_from_its_source(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source = tmp_path / "src"
        _make_package(source, "mc_editable_pkg")
        site = tmp_path / "site"
        _make_dist_info(
            site, "editable-dist", {"url": source.as_uri(), "dir_info": {"editable": True}}
        )
        monkeypatch.syspath_prepend(str(site))
        monkeypatch.syspath_prepend(str(source))
        monkeypatch.delitem(sys.modules, "mc_editable_pkg", raising=False)

        assert _distribution("mc_editable_pkg.sub") == "editable-dist"

    def test_non_editable_install_from_its_source_is_not_matched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source = tmp_path / "src"
        _make_package(source, "mc_local_pkg")
        _make_dist_info(tmp_path / "site", "local-dist", {"url": source.as_uri(), "dir_info": {}})
        monkeypatch.syspath_prepend(str(tmp_path / "site"))
        monkeypatch.syspath_prepend(str(source))
        monkeypatch.delitem(sys.modules, "mc_local_pkg", raising=False)

        assert _distribution("mc_local_pkg") == "mc_local_pkg"

    def test_package_from_no_distribution_uses_its_top_level_name(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _make_package(tmp_path, "mc_orphan_pkg")
        monkeypatch.syspath_prepend(str(tmp_path))
        monkeypatch.delitem(sys.modules, "mc_orphan_pkg", raising=False)

        assert _distribution("mc_orphan_pkg") == "mc_orphan_pkg"

    def test_package_that_cannot_be_imported_uses_its_top_level_name(self) -> None:
        assert _distribution("mc_missing_pkg.sub") == "mc_missing_pkg"


class TestCommandGroup:
    @pytest.mark.parametrize("group", ["managed-content", "mc"])
    def test_sync_reachable_from_group_and_alias(self, project: Path, group: str) -> None:
        space = ManagedSpace()
        obj = context(chdir=project).obj
        result = CliRunner().invoke(space._app, [group, "sync"], obj=obj)

        assert result.exit_code == 0, result.output
        assert (project / "oxfmt.config.ts").exists()

    def test_alias_is_hidden_from_help(self) -> None:
        result = CliRunner().invoke(ManagedSpace()._app, ["--help"])

        assert "managed-content" in result.output
        assert " mc " not in result.output

    def test_sync_help_lists_refresh(self) -> None:
        result = CliRunner().invoke(ManagedSpace()._app, ["mc", "sync", "--help"])

        assert "--refresh" in strip_ansi(result.output)

    @pytest.mark.parametrize("path", ["../outside.ts", "/tmp/outside.ts", "C:/outside.ts"])
    def test_lock_path_outside_the_project_is_an_error(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, path: str
    ) -> None:
        (project / "bake.lock").write_text(
            f'version = 1\nrevision = 1\n\n[managed-content."{path}"]\n'
            'template = "bakefile:x.ts"\nhash = "sha256:0"\n'
        )
        with ctx:
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        assert "outside the project" in strip_ansi(capsys.readouterr().err)
        assert not (project / "oxfmt.config.ts").exists()


class BlocksSpace(BaseSpace):
    bake_manage_content = True

    template: str = "blocks_v1.yml"

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {"ci.yml": ManagedFile(FIXTURES, self.template)}


class DetachableBlocksSpace(BlocksSpace):
    detached: bool = False

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        if self.detached:
            files["ci.yml"] = files["ci.yml"].detach()
        return files


BLOCKS_V1 = f"""# {HEADER}
name: fixture
# (editable) version
version: 1.0
# (editable) jobs
jobs:
    - build
# (editable) extra
end: true
"""


def _lock_entry(project: Path, path: str) -> dict:
    return tomllib.loads((project / "bake.lock").read_text())["managed-content"][path]


class TestEditableBlocks:
    def test_fresh_sync_writes_defaults_and_locks_no_editable_blocks(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()

        assert (project / "ci.yml").read_text() == BLOCKS_V1
        assert "editable" not in _lock_entry(project, "ci.yml")

    def test_edit_inside_blocks_leaves_the_file_and_locks_the_blocks(
        self, ctx: Context, project: Path
    ) -> None:
        ci = project / "ci.yml"
        with ctx:
            BlocksSpace().managed_content_sync()
            edited = (
                BLOCKS_V1.replace("version: 1.0", "version: 1.5")
                .replace("    - build\n", "    - build\n    - deploy\n")
                .replace("# (editable) extra\n", "# (editable) extra\nmore: 1\n")
            )
            ci.write_text(edited)
            BlocksSpace().managed_content_sync()

        assert ci.read_text() == edited
        assert _lock_entry(project, "ci.yml")["editable"] == {
            "version": "1.5",
            "jobs": "jobs:\n    - build\n    - deploy\n",
            "extra": "more: 1\n",
        }

    def test_force_on_a_locked_file_missing_its_header_keeps_the_locked_blocks(
        self, ctx: Context, project: Path
    ) -> None:
        ci = project / "ci.yml"
        edited = BLOCKS_V1.replace("version: 1.0", "version: 1.5")
        with ctx:
            BlocksSpace().managed_content_sync()
            ci.write_text(edited)
            BlocksSpace().managed_content_lock()
            ci.write_text(edited.split("\n", 1)[1])
            BlocksSpace().managed_content_sync(force=True)

        assert ci.read_text() == edited

    def test_locked_block_without_a_final_newline_is_written_on_its_own_lines(
        self, ctx: Context, project: Path
    ) -> None:
        ci = project / "ci.yml"
        edited = BLOCKS_V1.replace("    - build\n", "    - build\n    - deploy\n")
        lock = project / "bake.lock"
        with ctx:
            BlocksSpace().managed_content_sync()
            ci.write_text(edited)
            BlocksSpace().managed_content_lock()
            # a hand-edited lock can drop the newline a multi-line block always ends with
            lock.write_text(lock.read_text().replace('- deploy\\n"', '- deploy"'))
            ci.unlink()
            BlocksSpace().managed_content_sync()

        assert ci.read_text() == edited


LEGEND_MARKS = (
    ": the lines between ┌ and └, and the text inside [ ]. "
    "Bake owns every other line and refuses a change to it.\n"
)
BLOCKS_V1_VIEW = f"""3 parts are yours to edit, each named in < >{LEGEND_MARKS}
1   # {HEADER}
2   name: fixture
3   # (editable) version
4 │ version: [1.0]   ← <version>
5   # (editable) jobs
  ┌ <jobs>
6 │ jobs:
7 │     - build
  └
8   # (editable) extra
  ┌ <extra> (empty, add lines here)
  └
9   end: true
"""


def _view_exit_code(space: BaseSpace, path: str | None = None) -> int:
    return exit_code(lambda: space.managed_content_view(path))


class TestViewCommand:
    def test_draws_the_file_on_disk_with_each_block_marked(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            capsys.readouterr()
            BlocksSpace().managed_content_view("ci.yml")

        captured = capsys.readouterr()
        assert captured.out == BLOCKS_V1_VIEW
        assert captured.err == ""

    def test_console_without_unicode_draws_the_view_with_ascii_marks(
        self, ctx: Context, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(view, "MARKS", ASCII_MARKS)
        with ctx:
            BlocksSpace().managed_content_sync()
            capsys.readouterr()
            BlocksSpace().managed_content_view("ci.yml")

        assert capsys.readouterr().out == (
            "3 parts are yours to edit, each named in < >: the lines between / and \\, "
            "and the text inside [ ]. Bake owns every other line and refuses a change to it.\n"
            "\n"
            f"1   # {HEADER}\n"
            "2   name: fixture\n"
            "3   # (editable) version\n"
            "4 | version: [1.0]   <- <version>\n"
            "5   # (editable) jobs\n"
            "  / <jobs>\n"
            "6 | jobs:\n"
            "7 |     - build\n"
            "  \\\n"
            "8   # (editable) extra\n"
            "  / <extra> (empty, add lines here)\n"
            "  \\\n"
            "9   end: true\n"
        )

    def test_edited_file_is_drawn_with_the_line_numbers_it_has_on_disk(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            (project / "ci.yml").write_text(
                BLOCKS_V1.replace("    - build\n", "    - build\n    - deploy\n").replace(
                    "# (editable) extra\n", "# (editable) extra\nmore: 1\n"
                )
            )
            before = _snapshot(project)
            capsys.readouterr()
            BlocksSpace().managed_content_view("./ci.yml")

        captured = capsys.readouterr()
        assert captured.out == (
            f"3 parts are yours to edit, each named in < >{LEGEND_MARKS}\n"
            f" 1   # {HEADER}\n"
            " 2   name: fixture\n"
            " 3   # (editable) version\n"
            " 4 │ version: [1.0]   ← <version>\n"
            " 5   # (editable) jobs\n"
            "   ┌ <jobs>\n"
            " 6 │ jobs:\n"
            " 7 │     - build\n"
            " 8 │     - deploy\n"
            "   └\n"
            " 9   # (editable) extra\n"
            "   ┌ <extra>\n"
            "10 │ more: 1\n"
            "   └\n"
            "11   end: true\n"
        )
        assert captured.err == ""
        assert _snapshot(project) == before

    def test_two_inline_blocks_on_one_line_are_each_in_brackets_and_both_named(
        self, ctx: Context, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        template = make_template(
            "image: {% editable name %}node{% endeditable %}:"
            "{% editable tag %}22{% endeditable %} # pinned\n"
        )
        space = _template_space("ci.yml", template)
        with ctx:
            space.managed_content_sync()
            capsys.readouterr()
            space.managed_content_view("ci.yml")

        assert capsys.readouterr().out.splitlines()[2:] == [
            f"1   # {HEADER}",
            "2 │ image: [node]:[22] # pinned   ← <name>, <tag>",
        ]

    def test_one_empty_block_at_the_end_of_the_file_is_framed_after_the_last_line(
        self, ctx: Context, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        space = _template_space(
            "ci.yml", make_template("top\n{% editable body %}\n{% endeditable %}\n")
        )
        with ctx:
            space.managed_content_sync()
            capsys.readouterr()
            space.managed_content_view("ci.yml")

        assert capsys.readouterr().out == (
            f"1 part is yours to edit, named in < >{LEGEND_MARKS}\n"
            f"1   # {HEADER}\n"
            "2   top\n"
            "  ┌ <body> (empty, add lines here)\n"
            "  └\n"
        )

    def test_blank_line_is_drawn_with_no_trailing_space(
        self, ctx: Context, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        space = _template_space(
            "ci.yml", make_template("top\n\n{% editable body %}\na\n\nb\n{% endeditable %}\nend\n")
        )
        with ctx:
            space.managed_content_sync()
            capsys.readouterr()
            space.managed_content_view("ci.yml")

        assert capsys.readouterr().out.splitlines()[2:] == [
            f"1   # {HEADER}",
            "2   top",
            "3",
            "  ┌ <body>",
            "4 │ a",
            "5 │",
            "6 │ b",
            "  └",
            "7   end",
        ]

    def test_file_with_an_edit_outside_a_block_is_drawn_as_bake_last_wrote_it(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        edited = BLOCKS_V1.replace("    - build\n", "    - build\n    - deploy\n")
        with ctx:
            BlocksSpace().managed_content_sync()
            ci.write_text(edited)
            BlocksSpace().managed_content_lock()
            ci.write_text(edited.replace("name: fixture", "name: mine\nmore: 1"))
            before = _snapshot(project)
            capsys.readouterr()
            code = _view_exit_code(BlocksSpace(), "ci.yml")

        assert code == 0
        captured = capsys.readouterr()
        assert captured.out == (
            f"3 parts are yours to edit, each named in < >{LEGEND_MARKS}\n"
            f" 1   # {HEADER}\n"
            " 2   name: fixture\n"
            " 3   # (editable) version\n"
            " 4 │ version: [1.0]   ← <version>\n"
            " 5   # (editable) jobs\n"
            "   ┌ <jobs>\n"
            " 6 │ jobs:\n"
            " 7 │     - build\n"
            " 8 │     - deploy\n"
            "   └\n"
            " 9   # (editable) extra\n"
            "   ┌ <extra> (empty, add lines here)\n"
            "   └\n"
            "10   end: true\n"
        )
        assert (
            "ci.yml: has changes outside its editable blocks: expected 'name: fixture', "
            "but line 2 is 'name: mine'. This is the file as bake last wrote it."
        ) in strip_ansi(captured.err)
        assert _snapshot(project) == before

    def test_file_with_drift_that_was_never_locked_is_drawn_with_the_template_defaults(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "ci.yml").write_text(BLOCKS_V1.replace("end: true", "end: false"))
        with ctx:
            BlocksSpace().managed_content_view("ci.yml")

        captured = capsys.readouterr()
        assert captured.out == BLOCKS_V1_VIEW
        assert (
            "ci.yml: has changes outside its editable blocks: expected 'end: true', "
            "but line 9 is 'end: false'. This is the file as bake would write it."
        ) in strip_ansi(captured.err)
        assert not (project / "bake.lock").exists()

    def test_block_edit_sync_would_keep_is_drawn_in_the_new_template(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        source = "top: 1\n{% editable own %}\n{% endeditable %}\nend: true\n"
        old = _template_space("ci.yml", make_template(source))
        new = _template_space("ci.yml", make_template(f"added: 1\n{source}", "t2.yml"))
        ci = project / "ci.yml"
        with ctx:
            old.managed_content_sync()
            ci.write_text(ci.read_text().replace("top: 1\n", "top: 1\nmine: 1\n"))
            old.managed_content_sync()
            ci.write_text(ci.read_text().replace("mine: 1", "mine: 2"))
            capsys.readouterr()
            new.managed_content_view("ci.yml")

        captured = capsys.readouterr()
        assert "added: 1" in captured.out
        assert "mine: 2" in captured.out
        err = strip_ansi(captured.err)
        assert "its template changed since bake.lock was written" in err
        assert "outside its editable blocks" not in err

    def test_file_that_does_not_exist_yet_is_drawn_with_the_template_defaults(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_view("ci.yml")

        captured = capsys.readouterr()
        assert captured.out == BLOCKS_V1_VIEW
        assert (
            "ci.yml: does not exist yet. This is the file as bake would write it."
        ) in strip_ansi(captured.err)
        assert list(project.iterdir()) == []

    def test_file_that_does_not_exist_yet_is_drawn_with_the_blocks_in_the_lock(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        with ctx:
            BlocksSpace().managed_content_sync()
            ci.write_text(BLOCKS_V1.replace("version: 1.0", "version: 1.5"))
            BlocksSpace().managed_content_lock()
            ci.unlink()
            capsys.readouterr()
            BlocksSpace().managed_content_view("ci.yml")

        captured = capsys.readouterr()
        assert captured.out == BLOCKS_V1_VIEW.replace("[1.0]", "[1.5]")
        assert (
            "ci.yml: does not exist yet. This is the file as bake would write it."
        ) in strip_ansi(captured.err)
        assert not ci.exists()

    def test_path_bake_does_not_manage_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "other.yml").write_text("a: 1\n")
        with ctx:
            code = _view_exit_code(BlocksSpace(), "other.yml")

        assert code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert (
            "other.yml: not a managed file; `bake mc view` lists the managed files"
            in strip_ansi(captured.err)
        )

    def test_path_outside_the_project_exits_2(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            code = _view_exit_code(BlocksSpace(), "../ci.yml")

        assert code == 2
        assert "../ci.yml: not a managed file" in strip_ansi(capsys.readouterr().err)

    def test_detached_file_exits_2(self, ctx: Context, capsys: pytest.CaptureFixture) -> None:
        with ctx:
            code = _view_exit_code(DetachableBlocksSpace(detached=True), "ci.yml")

        assert code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "ci.yml: detached, bake no longer manages it" in strip_ansi(captured.err)

    def test_file_with_no_block_says_so_and_exits_0(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            FixtureSpace().managed_content_sync()
            capsys.readouterr()
            code = _view_exit_code(FixtureSpace(), "config.ts")

        assert code == 0
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "config.ts: no editable block; bake owns every line" in strip_ansi(captured.err)

    def test_without_a_path_lists_every_managed_file_under_a_header(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class ManyFilesSpace(DetachableBlocksSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {
                    **super()._get_managed_files(),
                    "config.ts": ManagedFile(FIXTURES, "v1.ts"),
                    "one.yml": ManagedFile.from_text("{% editable x %}\n{% endeditable %}\n"),
                    "gone.yml": ManagedFile(FIXTURES, "missing.yml").detach(),
                }

        with ctx:
            ManyFilesSpace().managed_content_view()

        assert capsys.readouterr().out.splitlines() == [
            "4 managed files. Bake owns every line outside their editable blocks. "
            "`bake mc view <path>` draws a file with its blocks marked.",
            "",
            "FILE      EDITABLE BLOCKS",
            "ci.yml    3",
            "one.yml   1",
            "gone.yml  detached",
            "",
            "no editable block (1): config.ts",
        ]
        assert list(project.iterdir()) == []

    def test_without_a_path_and_no_managed_file_says_so(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        class NoFilesSpace(BlocksSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {}

        with ctx:
            NoFilesSpace().managed_content_view()

        assert capsys.readouterr().out.splitlines() == ["No managed files."]

    def test_view_reachable_from_the_cli(self, project: Path) -> None:
        obj = context(chdir=project).obj
        result = CliRunner().invoke(BlocksSpace()._app, ["mc", "view", "ci.yml"], obj=obj)

        assert result.exit_code == 0, result.output
        assert "┌ <jobs>" in result.output


TEMPLATE_PACKAGE = "mc_template_fixtures"


@pytest.fixture
def make_template(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path_factory.mktemp("templates")
    (root / TEMPLATE_PACKAGE / "managed").mkdir(parents=True)
    (root / TEMPLATE_PACKAGE / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.delitem(sys.modules, TEMPLATE_PACKAGE, raising=False)

    def make(text: str, name: str = "t.yml") -> str:
        (root / TEMPLATE_PACKAGE / "managed" / name).write_text(text)
        return name

    return make


def _template_space(path: str, name: str) -> BaseSpace:
    class TemplateSpace(ManagedSpace):
        def _get_managed_files(self) -> dict[str, ManagedFile]:
            return {path: ManagedFile(TEMPLATE_PACKAGE, name)}

    return TemplateSpace()


FIVE_BLOCKS = (
    "".join(f"fixed{n}: true\n{{% editable b{n} %}}\n{{% endeditable %}}\n" for n in range(1, 6))
    + "end: true\n"
)
EDIT_OUTSIDE_A_BLOCK = (
    "ci.yml: expected 'end: true', but line 9 is 'end: false'; "
    "the file changed since bake.lock was written.\n"
    "You may edit, by line of the file as bake last wrote it:\n"
    "    line 4, after `version:` (version)\n"
    "    lines 6-7 (jobs)\n"
    "    new lines after line 8 (extra, empty)\n"
    "`bake mc view ci.yml` draws the file with every editable block marked.\n"
    "To change another line, override it in bakefile.py; or run `bake mc sync --force`"
)


class TestEditOutsideABlock:
    def test_sync_error_names_the_line_the_blocks_and_the_blocks_command(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            (project / "ci.yml").write_text(BLOCKS_V1.replace("end: true", "end: false"))
            capsys.readouterr()
            code = _sync_exit_code(BlocksSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert EDIT_OUTSIDE_A_BLOCK in err
        assert DETACH_HINT in err
        assert "reinstall the previous" not in err

    def test_lint_error_names_the_line_the_blocks_and_the_blocks_command(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            (project / "ci.yml").write_text(BLOCKS_V1.replace("end: true", "end: false"))
            capsys.readouterr()
            _lint_exit_code(BlocksSpace(), ctx)

        err = strip_ansi(capsys.readouterr().err)
        assert "managed-content-drift  exit 2" in err
        assert EDIT_OUTSIDE_A_BLOCK in err
        assert DETACH_HINT in err
        assert "reinstall the previous" not in err

    def test_error_names_only_the_three_blocks_nearest_the_line(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        ci = project / "ci.yml"
        space = _template_space("ci.yml", make_template(FIVE_BLOCKS))
        with ctx:
            space.managed_content_sync()
            ci.write_text(ci.read_text().replace("fixed5: true", "fixed5: false"))
            capsys.readouterr()
            code = _sync_exit_code(space)

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "but line 6 is 'fixed5: false'; the file changed since bake.lock was written.\n"
            "The 3 of its 5 editable blocks nearest that line, "
            "by line of the file as bake last wrote it:\n"
            "    new lines after line 4 (b3, empty)\n"
            "    new lines after line 5 (b4, empty)\n"
            "    new lines after line 6 (b5, empty)\n"
            "`bake mc view ci.yml` draws the file with every editable block marked.\n"
        ) in err

    def test_block_that_holds_the_line_is_the_nearest_one(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        ci = project / "ci.yml"
        space = _template_space("ci.yml", make_template(FIVE_BLOCKS))
        with ctx:
            space.managed_content_sync()
            ci.write_text(ci.read_text().replace("fixed2: true", "mine: 1\nfixed2: true"))
            space.managed_content_lock()
            ci.write_text(ci.read_text().replace("fixed2: true", "fixed2: false"))
            capsys.readouterr()
            code = _sync_exit_code(space)

        assert code == 2
        assert (
            "but line 3 is 'mine: 1'; the file changed since bake.lock was written.\n"
            "The 3 of its 5 editable blocks nearest that line, "
            "by line of the file as bake last wrote it:\n"
            "    line 3 (b1)\n"
            "    new lines after line 4 (b2, empty)\n"
            "    new lines after line 5 (b3, empty)\n"
        ) in strip_ansi(capsys.readouterr().err)

    def test_inline_block_that_starts_its_line_names_only_the_line(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        template = make_template("{% editable key %}a{% endeditable %}: 1\n")
        (project / "ci.yml").write_text(f"# {HEADER}\na: 2\n")
        with ctx:
            code = _sync_exit_code(_template_space("ci.yml", template))

        assert code == 2
        assert "it:\n    line 2 (key)\n" in strip_ansi(capsys.readouterr().err)

    def test_file_with_no_block_says_so(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        config = project / "config.ts"
        with ctx:
            FixtureSpace().managed_content_sync()
            config.write_text(config.read_text().replace("value: 1", "value: 3"))
            capsys.readouterr()
            code = _sync_exit_code(FixtureSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert "was written.\nThe file has no editable block.\nTo change another line" in err
        assert "bake mc view" not in err

    def test_upgrade_hint_is_the_last_line_when_the_template_changed_since_the_lock(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        package = _distribution(FIXTURES)
        with ctx:
            BlocksSpace(template="blocks_v1.yml").managed_content_sync()
            ci.write_text(BLOCKS_V1.replace("1.0", "1.5"))
            capsys.readouterr()
            code = _sync_exit_code(BlocksSpace(template="blocks_v2.yml"))

        assert code == 2
        lines = strip_ansi(capsys.readouterr().err).splitlines()
        assert "You may edit, by line of the file as bake would write it:" in lines
        assert lines[-2] == (
            f"If {package} was upgraded since, reinstall the previous {package} and run "
            "`bake mc lock` first."
        )
        assert lines[-1].endswith("nothing written")

    def test_file_never_locked_is_listed_as_bake_would_write_it_without_the_upgrade_hint(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "ci.yml").write_text(BLOCKS_V1.replace("end: true", "end: false"))
        with ctx:
            code = _sync_exit_code(BlocksSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "ci.yml: expected 'end: true', but line 9 is 'end: false'.\n"
            "You may edit, by line of the file as bake would write it:\n"
        ) in err
        assert "upgraded since" not in err


def _with_previous_first_line(text: str) -> str:
    first, rest = text.split("\n", 1)
    previous = first.replace(HEADER, 'managed by bakefile; edit only the parts marked "editable"')
    return f"{previous}\n{rest}"


BLOCKS_V1_EDITED = (
    BLOCKS_V1.replace("version: 1.0", "version: 1.5")
    .replace("    - build\n", "    - build\n    - deploy\n")
    .replace("# (editable) extra\n", "# (editable) extra\nmore: 1\n")
)


class TestPreviousFirstLine:
    def test_edited_file_in_the_lock_is_refused_as_one_without_the_first_line(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            (project / "ci.yml").write_text(_with_previous_first_line(BLOCKS_V1_EDITED))
            before = _snapshot(project)
            code = _sync_exit_code(BlocksSpace())

        assert code == 2
        assert _snapshot(project) == before
        assert "header missing on a file bake.lock manages" in strip_ansi(capsys.readouterr().err)

    def test_file_with_no_lock_entry_is_refused_as_one_without_the_first_line(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (project / "ci.yml").write_text(_with_previous_first_line(BLOCKS_V1_EDITED))
        before = _snapshot(project)
        with ctx:
            code = _sync_exit_code(BlocksSpace())

        assert code == 2
        assert _snapshot(project) == before
        assert "exists without the managed header" in strip_ansi(capsys.readouterr().err)


WITH_COMMENTS = """name: fixture
# (editable) permissions
{% editable permissions %}
permissions: read
{% endeditable %}
runs-on: {% editable runs_on %}ubuntu{% endeditable %} # (editable)
steps:
    - name: checkout
      # (editable) pin
      uses: actions/checkout@{% editable pin %}abc # v1{% endeditable %}
    # (editable) more steps below
{% editable steps %}
{% endeditable %}
"""
WITHOUT_LABELS = (
    WITH_COMMENTS.replace("# (editable) permissions\n", "")
    .replace(" # (editable)\n", "\n")
    .replace("      # (editable) pin\n", "")
)
WITHOUT_LABELS_WRITTEN = f"""# {HEADER}
name: fixture
permissions: read
runs-on: ubuntu
steps:
    - name: checkout
      uses: actions/checkout@abc # v1
    # (editable) more steps below
"""
LABEL_EDITS = {
    "permissions": "permissions: write\n",
    "runs_on": "macos",
    "pin": "def # v2",
    "steps": "    - run: mine\n",
}
WITHOUT_LABELS_EDITED = f"""# {HEADER}
name: fixture
permissions: write
runs-on: macos
steps:
    - name: checkout
      uses: actions/checkout@def # v2
    # (editable) more steps below
    - run: mine
"""
WITH_COMMENTS_EDITED = f"""# {HEADER}
name: fixture
# (editable) permissions
permissions: write
runs-on: macos # (editable)
steps:
    - name: checkout
      # (editable) pin
      uses: actions/checkout@def # v2
    # (editable) more steps below
    - run: mine
"""
MARKDOWN_WITH_COMMENT = """# Title

<!-- (editable) this repo's own text -->

{% editable body %}
Default text.
{% endeditable %}

## Fixed
"""
MARKDOWN_COMMENT = "<!-- (editable) this repo's own text -->\n\n"
MARKDOWN_WITHOUT_COMMENT = MARKDOWN_WITH_COMMENT.replace(MARKDOWN_COMMENT, "")
MARKDOWN_TOP = f"<!-- {HEADER} -->\n\n# Title\n\n"
MARKDOWN_EDIT = "Mine.\n\nIn two paragraphs.\n"
WITHOUT_LABELS_EDITED_ENTRY = {
    "template": f"{TEMPLATE_PACKAGE}:t2.yml",
    "hash": _sha(WITHOUT_LABELS_EDITED),
    "editable": LABEL_EDITS,
}


class TestDroppedComments:
    @pytest.fixture
    def spaces(self, make_template) -> tuple[BaseSpace, BaseSpace]:
        return (
            _template_space("ci.yml", make_template(WITH_COMMENTS)),
            _template_space("ci.yml", make_template(WITHOUT_LABELS, "t2.yml")),
        )

    @pytest.fixture
    def markdown_spaces(self, make_template) -> tuple[BaseSpace, BaseSpace]:
        return (
            _template_space("notes.md", make_template(MARKDOWN_WITH_COMMENT, "t.md")),
            _template_space("notes.md", make_template(MARKDOWN_WITHOUT_COMMENT, "t2.md")),
        )

    def test_template_without_label_comments_writes_none(
        self, ctx: Context, project: Path, spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        with ctx:
            spaces[1].managed_content_sync()

        assert (project / "ci.yml").read_text() == WITHOUT_LABELS_WRITTEN

    def test_unchanged_file_loses_the_dropped_comments(
        self, ctx: Context, project: Path, spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = spaces
        with ctx:
            old.managed_content_sync()
            new.managed_content_sync()

        assert (project / "ci.yml").read_text() == WITHOUT_LABELS_WRITTEN

    def test_file_edited_and_locked_by_the_previous_bakelib_keeps_every_block(
        self, ctx: Context, project: Path, spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = spaces
        with ctx:
            old.managed_content_sync()
            (project / "ci.yml").write_text(WITH_COMMENTS_EDITED)
            old.managed_content_lock()
            new.managed_content_sync()
            upgraded = _snapshot(project)
            new.managed_content_sync()

        assert (project / "ci.yml").read_text() == WITHOUT_LABELS_EDITED
        assert _lock_entry(project, "ci.yml") == WITHOUT_LABELS_EDITED_ENTRY
        assert _snapshot(project) == upgraded

    def test_file_edited_and_not_locked_stops_at_the_comment_above_an_inline_block(
        self,
        ctx: Context,
        project: Path,
        spaces: tuple[BaseSpace, BaseSpace],
        capsys: pytest.CaptureFixture,
    ) -> None:
        old, new = spaces
        package = _distribution(TEMPLATE_PACKAGE)
        with ctx:
            old.managed_content_sync()
            (project / "ci.yml").write_text(WITH_COMMENTS_EDITED)
            before = _snapshot(project)
            capsys.readouterr()
            code = _sync_exit_code(new)

        assert code == 2
        assert _snapshot(project) == before
        lines = strip_ansi(capsys.readouterr().err).splitlines()
        assert lines[0].endswith(
            "ci.yml: expected '      uses: actions/checkout@abc # v1', "
            "but line 8 is '      # (editable) pin'; the file changed since bake.lock was written."
        )
        assert lines[-2] == (
            f"If {package} was upgraded since, reinstall the previous {package} and run "
            "`bake mc lock` first."
        )

    def test_file_with_no_lock_entry_stops_at_the_comment_above_an_inline_block(
        self,
        ctx: Context,
        project: Path,
        spaces: tuple[BaseSpace, BaseSpace],
        capsys: pytest.CaptureFixture,
    ) -> None:
        (project / "ci.yml").write_text(WITH_COMMENTS_EDITED)
        before = _snapshot(project)
        with ctx:
            code = _sync_exit_code(spaces[1])

        assert code == 2
        assert _snapshot(project) == before
        err = strip_ansi(capsys.readouterr().err)
        assert (
            "ci.yml: expected '      uses: actions/checkout@abc # v1', "
            "but line 8 is '      # (editable) pin'.\n"
        ) in err
        assert "upgraded since" not in err

    def test_lock_by_this_bakelib_does_not_read_an_edited_file_with_the_dropped_comments(
        self, ctx: Context, project: Path, spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = spaces
        with ctx:
            old.managed_content_sync()
            (project / "ci.yml").write_text(WITH_COMMENTS_EDITED)
            before = _snapshot(project)
            new.managed_content_lock()
            code = _sync_exit_code(new)

        assert code == 2
        assert _snapshot(project) == before

    def test_edited_file_upgrades_once_its_dropped_comments_are_deleted_by_hand(
        self, ctx: Context, project: Path, spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = spaces
        with ctx:
            old.managed_content_sync()
            (project / "ci.yml").write_text(WITHOUT_LABELS_EDITED)
            new.managed_content_sync()

        assert (project / "ci.yml").read_text() == WITHOUT_LABELS_EDITED
        assert _lock_entry(project, "ci.yml") == WITHOUT_LABELS_EDITED_ENTRY

    def test_file_edited_and_not_locked_keeps_a_trailing_comment_inside_its_inline_block(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        inline = "runs-on: {% editable runs_on %}ubuntu{% endeditable %}\nend: true\n"
        old = _template_space("ci.yml", make_template(inline.replace("%}\n", "%} # (editable)\n")))
        new = _template_space("ci.yml", make_template(inline, "t2.yml"))
        ci = project / "ci.yml"
        with ctx:
            old.managed_content_sync()
            ci.write_text(ci.read_text().replace("ubuntu", "macos"))
            new.managed_content_sync()

        assert ci.read_text() == f"# {HEADER}\nruns-on: macos # (editable)\nend: true\n"
        assert _lock_entry(project, "ci.yml")["editable"] == {"runs_on": "macos # (editable)"}

    def test_blocks_command_draws_an_edited_file_not_locked_as_bake_would_write_it(
        self,
        ctx: Context,
        project: Path,
        spaces: tuple[BaseSpace, BaseSpace],
        capsys: pytest.CaptureFixture,
    ) -> None:
        old, new = spaces
        with ctx:
            old.managed_content_sync()
            (project / "ci.yml").write_text(WITH_COMMENTS_EDITED)
            capsys.readouterr()
            new.managed_content_view("ci.yml")

        captured = capsys.readouterr()
        assert captured.out.splitlines() == [
            f"4 parts are yours to edit, each named in < >{LEGEND_MARKS}".rstrip("\n"),
            "",
            f"1   # {HEADER}",
            "2   name: fixture",
            "  ┌ <permissions>",
            "3 │ permissions: read",
            "  └",
            "4 │ runs-on: [ubuntu]   ← <runs_on>",
            "5   steps:",
            "6       - name: checkout",
            "7 │       uses: actions/checkout@[abc # v1]   ← <pin>",
            "8       # (editable) more steps below",
            "  ┌ <steps> (empty, add lines here)",
            "  └",
        ]
        assert "This is the file as bake would write it." in strip_ansi(captured.err)

    def test_unchanged_markdown_file_loses_the_comment(
        self, ctx: Context, project: Path, markdown_spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = markdown_spaces
        with ctx:
            old.managed_content_sync()
            new.managed_content_sync()

        assert (project / "notes.md").read_text() == MARKDOWN_TOP + "Default text.\n\n## Fixed\n"
        assert "editable" not in _lock_entry(project, "notes.md")

    def test_markdown_file_edited_and_locked_keeps_its_block_and_loses_the_comment(
        self, ctx: Context, project: Path, markdown_spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = markdown_spaces
        notes = project / "notes.md"
        with ctx:
            old.managed_content_sync()
            notes.write_text(notes.read_text().replace("Default text.\n", MARKDOWN_EDIT))
            old.managed_content_lock()
            new.managed_content_sync()

        assert notes.read_text() == f"{MARKDOWN_TOP}{MARKDOWN_EDIT}\n## Fixed\n"
        assert _lock_entry(project, "notes.md")["editable"] == {"body": MARKDOWN_EDIT}

    def test_markdown_file_edited_and_not_locked_keeps_the_comment_inside_its_block(
        self, ctx: Context, project: Path, markdown_spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        old, new = markdown_spaces
        notes = project / "notes.md"
        with ctx:
            old.managed_content_sync()
            notes.write_text(notes.read_text().replace("Default text.\n", MARKDOWN_EDIT))
            edited = notes.read_text()
            new.managed_content_sync()

        assert notes.read_text() == edited
        assert _lock_entry(project, "notes.md")["editable"] == {
            "body": f"{MARKDOWN_COMMENT}{MARKDOWN_EDIT}"
        }

    def test_markdown_file_with_no_lock_entry_keeps_the_comment_inside_its_block(
        self, ctx: Context, project: Path, markdown_spaces: tuple[BaseSpace, BaseSpace]
    ) -> None:
        notes = project / "notes.md"
        edited = f"{MARKDOWN_TOP}{MARKDOWN_COMMENT}{MARKDOWN_EDIT}\n## Fixed\n"
        notes.write_text(edited)
        with ctx:
            markdown_spaces[1].managed_content_sync()

        assert notes.read_text() == edited
        assert _lock_entry(project, "notes.md")["editable"] == {
            "body": f"{MARKDOWN_COMMENT}{MARKDOWN_EDIT}"
        }


class TestTemplateGrammarErrors:
    @pytest.mark.parametrize(
        ("path", "template", "message"),
        [
            pytest.param(
                "t.yml",
                "a: {%editable x %}1{% endeditable %}\n",
                "malformed tag near '{%editable x",
                id="near-miss-spacing",
            ),
            pytest.param(
                "t.yml",
                "a: {% editible x %}1{% endeditable %}\n",
                "malformed tag",
                id="near-miss-word",
            ),
            pytest.param(
                "t.yml",
                "a: {% editable x %}1\n",
                "needs `{% endeditable %}`",
                id="unclosed",
            ),
            pytest.param(
                "t.yml",
                "a: {% editable x %}1{% endeditable y %}\n",
                "needs `{% endeditable %}`",
                id="wrong-close-name",
            ),
            pytest.param(
                "t.yml",
                "a: {% editable x %}1{% endeditible %}\n",
                "malformed tag near '{% endeditible",
                id="near-miss-close",
            ),
            pytest.param(
                "t.yml",
                "a: 1\n{% endeditable %}\n",
                "malformed tag",
                id="stray-close",
            ),
            pytest.param(
                "t.yml",
                "a:\n{% editable x %}\n  1{% endeditable %}\n",
                "both tags on their own lines",
                id="half-block",
            ),
            pytest.param(
                "t.yml",
                "a: {% editable x %}1{% endeditable %}{% editable y %}2{% endeditable %}\n",
                "editable block 'y' needs fixed text between it "
                "and the editable block 'x' before it: combine the two into one "
                "editable block, or add a fixed line between them",
                id="adjacent",
            ),
            pytest.param(
                "t.yml",
                "a:\n{% editable x %}\n  1\n{% endeditable %}\n\n"
                "{% editable y %}\n  2\n{% endeditable %}\n",
                "editable block 'y' needs fixed text that is not blank between it "
                "and the editable block 'x' before it: combine the two into one "
                "editable block, or add a fixed line between them",
                id="blank-line-between-blocks",
            ),
            pytest.param(
                "t.yml",
                "a: {% editable x %}1{% endeditable %} {% editable y %}2{% endeditable %}\n",
                "editable block 'y' needs fixed text that is not blank between it "
                "and the editable block 'x' before it: combine the two into one "
                "editable block, or add a fixed line between them",
                id="space-between-inline-blocks",
            ),
            pytest.param(
                "t.yml",
                "a: {% editable x %}1{% endeditable %}\nb: {% editable x %}2{% endeditable %}\n",
                "editable block 'x' appears twice",
                id="duplicate",
            ),
            pytest.param(
                ".gitignore",
                "{% editable x adopt %}\n{% endeditable %}\n",
                "malformed tag near '{% editable x adopt %}",
                id="adopt-option",
            ),
            pytest.param(
                "t.yml",
                "a: {{ bakefile.name }}\n",
                "bakefile value 'name' is not among the values the Bakebook gives",
                id="value-not-given",
            ),
        ],
    )
    def test_load_error_exits_2_and_writes_nothing(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        make_template,
        path: str,
        template: str,
        message: str,
    ) -> None:
        name = make_template(template, name="t" + Path(path).suffix)
        with ctx:
            code = _sync_exit_code(_template_space(path, name))

        assert code == 2
        assert message in strip_ansi(capsys.readouterr().err)
        assert list(project.iterdir()) == []

    def test_inline_blocks_on_one_line_load_with_a_character_between(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        name = make_template(
            "a: {% editable x %}1{% endeditable %}:{% editable y %}2{% endeditable %}\n"
        )
        with ctx:
            _template_space("ci.yml", name).managed_content_sync()

        assert (project / "ci.yml").read_text() == f"# {HEADER}\na: 1:2\n"

    def test_github_expressions_are_fixed_text(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        name = make_template("run: ${{ github.sha }}\n")
        with ctx:
            _template_space("ci.yml", name).managed_content_sync()

        assert (project / "ci.yml").read_text() == f"# {HEADER}\nrun: ${{{{ github.sha }}}}\n"


BLOCKS_V2 = f"""# {HEADER}
name: fixture-v2
# (editable) version
version: 2.0
# (editable) jobs
jobs:
    - build
    - test
end: true
"""


class TestEditableUpgrade:
    def test_untouched_blocks_take_the_new_default(self, ctx: Context, project: Path) -> None:
        with ctx:
            BlocksSpace(template="blocks_v1.yml").managed_content_sync()
            BlocksSpace(template="blocks_v2.yml").managed_content_sync()

        assert (project / "ci.yml").read_text() == BLOCKS_V2

    def test_emptied_block_stays_empty_and_edit_is_kept(self, ctx: Context, project: Path) -> None:
        ci = project / "ci.yml"
        with ctx:
            BlocksSpace(template="blocks_v1.yml").managed_content_sync()
            ci.write_text(
                BLOCKS_V1.replace("jobs:\n    - build\n", "").replace("1.0", "1.0-pinned")
            )
            BlocksSpace(template="blocks_v1.yml").managed_content_lock()
            BlocksSpace(template="blocks_v2.yml").managed_content_sync()

        assert ci.read_text() == BLOCKS_V2.replace("jobs:\n    - build\n    - test\n", "").replace(
            "2.0", "1.0-pinned"
        )
        assert _lock_entry(project, "ci.yml")["editable"] == {"jobs": "", "version": "1.0-pinned"}

    def test_block_gone_from_the_template_is_dropped_with_a_note(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        with ctx:
            BlocksSpace(template="blocks_v1.yml").managed_content_sync()
            ci.write_text(BLOCKS_V1.replace("end: true", "more: 1\nend: true"))
            BlocksSpace(template="blocks_v1.yml").managed_content_lock()
            capsys.readouterr()
            BlocksSpace(template="blocks_v2.yml").managed_content_sync()

        assert ci.read_text() == BLOCKS_V2
        assert "editable" not in _lock_entry(project, "ci.yml")
        assert (
            "ci.yml: editable block 'extra' is no longer in the template, its content is "
            "dropped; move it if you need it:\n    more: 1\n"
        ) in strip_ansi(capsys.readouterr().err)

    def test_dropped_block_is_reported_once(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        with ctx:
            BlocksSpace(template="blocks_v1.yml").managed_content_sync()
            ci.write_text(BLOCKS_V1.replace("end: true", "more: 1\nend: true"))
            BlocksSpace(template="blocks_v1.yml").managed_content_lock()
            BlocksSpace(template="blocks_v2.yml").managed_content_sync()
            before = _snapshot(project)
            capsys.readouterr()
            BlocksSpace(template="blocks_v2.yml").managed_content_sync()

        assert _snapshot(project) == before
        assert strip_ansi(capsys.readouterr().err) == "✓ managed content up to date\n"

    def test_emptied_block_gone_from_the_template_is_not_reported(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        ci = project / "ci.yml"
        v1 = make_template("a: 1\n{% editable x %}\nb: 2\n{% endeditable %}\n", name="v1.yml")
        v2 = make_template("a: 1\n", name="v2.yml")
        with ctx:
            _template_space("ci.yml", v1).managed_content_sync()
            ci.write_text(f"# {HEADER}\na: 1\n")
            _template_space("ci.yml", v1).managed_content_lock()
            assert _lock_entry(project, "ci.yml")["editable"] == {"x": ""}
            capsys.readouterr()
            _template_space("ci.yml", v2).managed_content_sync()

        assert ci.read_text() == f"# {HEADER}\na: 1\n"
        assert "editable block" not in strip_ansi(capsys.readouterr().err)

    def test_multi_line_block_that_becomes_inline_starts_from_its_default_with_a_note(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        ci = project / "ci.yml"
        block = make_template("a:\n{% editable x %}\n  - 1\n{% endeditable %}\n", name="v1.yml")
        inline = make_template("a: {% editable x %}[1]{% endeditable %}\n", name="v2.yml")
        with ctx:
            _template_space("ci.yml", block).managed_content_sync()
            ci.write_text(f"# {HEADER}\na:\n  - 1\n  - 2\n")
            _template_space("ci.yml", block).managed_content_lock()
            capsys.readouterr()
            _template_space("ci.yml", inline).managed_content_sync()

        assert ci.read_text() == f"# {HEADER}\na: [1]\n"
        assert "editable" not in _lock_entry(project, "ci.yml")
        assert (
            "ci.yml: editable block 'x' is now inline, its content is dropped; "
            "move it if you need it:\n      - 1\n      - 2\n"
        ) in strip_ansi(capsys.readouterr().err)

    def test_one_line_block_that_becomes_inline_keeps_its_content(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        ci = project / "ci.yml"
        block = make_template("a:\n{% editable x %}\n1\n{% endeditable %}\n", name="v1.yml")
        inline = make_template("a: {% editable x %}1{% endeditable %}\n", name="v2.yml")
        with ctx:
            _template_space("ci.yml", block).managed_content_sync()
            ci.write_text(f"# {HEADER}\na:\n2\n")
            _template_space("ci.yml", block).managed_content_lock()
            _template_space("ci.yml", inline).managed_content_sync()

        assert ci.read_text() == f"# {HEADER}\na: 2\n"
        assert _lock_entry(project, "ci.yml")["editable"] == {"x": "2"}

    def test_hand_upgrade_with_unlocked_edit_exits_2_and_force_drops_it(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        package = _distribution(FIXTURES)
        with ctx:
            BlocksSpace(template="blocks_v1.yml").managed_content_sync()
            ci.write_text(BLOCKS_V1.replace("1.0", "1.5"))
            before = _snapshot(project)
            capsys.readouterr()
            code = _sync_exit_code(BlocksSpace(template="blocks_v2.yml"))
            after_error = _snapshot(project)
            BlocksSpace(template="blocks_v2.yml").managed_content_sync(force=True)

        assert code == 2
        assert after_error == before
        err = strip_ansi(capsys.readouterr().err)
        assert "expected 'name: fixture-v2', but line 2 is 'name: fixture'" in err
        assert f"reinstall the previous {package} and run `bake mc lock`" in err
        assert "bake mc sync --force" in err
        assert ci.read_text() == BLOCKS_V2

    def test_repo_template_hand_upgrade_hint_names_bakefile_py(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        def space(text: str) -> ManagedSpace:
            class RepoSpace(ManagedSpace):
                def _get_managed_files(self) -> dict[str, ManagedFile]:
                    return {"notes.yml": ManagedFile.from_text(text)}

            return RepoSpace()

        notes = project / "notes.yml"
        with ctx:
            space("a: 1\n").managed_content_sync()
            notes.write_text(notes.read_text().replace("a: 1", "a: 2"))
            capsys.readouterr()
            code = _sync_exit_code(space("b: 1\n"))

        assert code == 2
        assert _lock_entry(project, "notes.yml")["template"] == "repo:notes.yml"
        err = strip_ansi(capsys.readouterr().err)
        assert "If its template in bakefile.py changed since, restore the previous one" in err

    def test_repo_template_block_edit_kept_and_locked_then_steady(
        self, ctx: Context, project: Path
    ) -> None:
        class RepoSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                text = "a: 1\n{% editable local %}\nb: 1\n{% endeditable %}\n"
                return {"notes.yml": ManagedFile.from_text(text)}

        notes = project / "notes.yml"
        with ctx:
            RepoSpace().managed_content_sync()
            notes.write_text(notes.read_text().replace("b: 1", "b: 2"))
            RepoSpace().managed_content_sync()
            after_edit = _snapshot(project)
            RepoSpace().managed_content_sync()

        assert notes.read_text() == f"# {HEADER}\na: 1\nb: 2\n"
        entry = _lock_entry(project, "notes.yml")
        assert entry["template"] == "repo:notes.yml"
        assert entry["editable"] == {"local": "b: 2\n"}
        assert _snapshot(project) == after_edit

    def test_mismatch_skips_editable_content_to_name_the_fixed_line(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        with ctx:
            BlocksSpace().managed_content_sync()
            ci.write_text(
                BLOCKS_V1.replace("    - build\n", "    - build\n    - more\n").replace(
                    "end: true", "end: false"
                )
            )
            capsys.readouterr()
            code = _sync_exit_code(BlocksSpace())

        assert code == 2
        assert "expected 'end: true', but line 10 is 'end: false'" in strip_ansi(
            capsys.readouterr().err
        )


class TestRenovateBump:
    def _bump(self, project: Path) -> str:
        bumped = BLOCKS_V1.replace("version: 1.0", "version: 1.1")
        (project / "ci.yml").write_text(bumped)
        return bumped

    def test_setup_dev_keeps_the_bump_and_updates_the_lock(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            bumped = self._bump(project)
            with patch.object(ctx, "run"):
                BlocksSpace().setup_dev(fast=2)

        assert (project / "ci.yml").read_text() == bumped
        assert _lock_entry(project, "ci.yml")["editable"] == {"version": "1.1"}

    def test_lint_keeps_the_bump_and_updates_the_lock(self, ctx: Context, project: Path) -> None:
        with ctx:
            BlocksSpace().managed_content_sync()
            bumped = self._bump(project)
            with passing_tools(ctx):
                BlocksSpace().lint()

        assert (project / "ci.yml").read_text() == bumped
        assert _lock_entry(project, "ci.yml")["editable"] == {"version": "1.1"}


SPACE_LINES = (
    "# Lines from bakefile.py; to change them, override _get_gitignore_lines()\n"
    "**/.ssh/*_id_*\n**/.ssh/id_*\n**/.ssh/known_hosts\n*.local.md\n*.local.toml\n"
    ".claude/settings.local.json\n.claude/worktrees/\n.env*\n.playwright-mcp/\n.scratch\n.worktrees/\n"
)
REPO_BLOCK = "# Your own entries go below\n"
HAND_GITIGNORE = (
    "# Created by https://www.toptal.com/developers/gitignore/api/python\n"
    "__pycache__/\n\n### repo ###\n/out\n"
)
TEMPLATES_START = "# Created from github/gitignore@"
TEMPLATES_LINE = "# Templates: "


class TestHeaderlessFile:
    def test_hand_gitignore_exits_2_and_force_writes_an_empty_repo_block(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        gitignore = project / ".gitignore"
        gitignore.write_bytes(HAND_GITIGNORE.encode())
        with ctx:
            code = _sync_exit_code(ManagedSpace())
            after_error = _snapshot(project)
            err = " ".join(strip_ansi(capsys.readouterr().err).split())
            ManagedSpace().managed_content_sync(force=True)

        assert code == 2
        assert after_error == {".gitignore": HAND_GITIGNORE.encode()}
        assert ".gitignore: exists without the managed header" in err
        assert "call `.detach()` on its entry" in err
        text = gitignore.read_text()
        assert text.startswith(f"# {HEADER}\n\n{TEMPLATES_START}")
        assert text.endswith(f"\n\n{SPACE_LINES}\n{REPO_BLOCK}")
        assert "editable" not in _lock_entry(project, ".gitignore")

    def test_line_another_tool_appends_lands_in_the_trailing_block(
        self, ctx: Context, project: Path
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            appended = gitignore.read_text() + "tool-cache/\n"
            gitignore.write_text(appended)
            ManagedSpace().managed_content_sync()

        assert gitignore.read_text() == appended
        assert _lock_entry(project, ".gitignore")["editable"] == {"repo": "tool-cache/\n"}

    def test_headerless_file_exits_2_and_force_writes_defaults(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        ci.write_bytes(b"name: mine\n")
        with ctx:
            code = _sync_exit_code(BlocksSpace())
            after_error = _snapshot(project)
            BlocksSpace().managed_content_sync(force=True)

        assert code == 2
        assert after_error == {"ci.yml": b"name: mine\n"}
        assert "ci.yml: exists without the managed header" in strip_ansi(capsys.readouterr().err)
        assert ci.read_text() == BLOCKS_V1


class TestTakeover:
    def test_headerless_file_equal_to_the_defaults_is_taken_over_with_a_note(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        ci.write_text(BLOCKS_V1.removeprefix(f"# {HEADER}\n"))
        with ctx:
            code = _sync_exit_code(BlocksSpace())

        assert code == 0
        assert ci.read_text() == BLOCKS_V1
        assert "ci.yml: taken over, it already equals what bake writes" in strip_ansi(
            capsys.readouterr().err
        )
        assert "editable" not in _lock_entry(project, "ci.yml")

    def test_headerless_markdown_equal_to_the_defaults_leaves_its_editable_block_empty(
        self, ctx: Context, project: Path
    ) -> None:
        class NotesSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"NOTES.md": ManagedFile(FIXTURES, "notes_block.md")}

        notes = project / "NOTES.md"
        with ctx:
            NotesSpace().managed_content_sync()
            written = notes.read_text()
            (project / "bake.lock").unlink()
            notes.write_text(written.removeprefix(f"<!-- {HEADER} -->\n\n"))
            NotesSpace().managed_content_sync()

        assert notes.read_text() == written
        assert "editable" not in _lock_entry(project, "NOTES.md")

    def test_headerless_file_matching_outside_its_blocks_keeps_the_blocks_without_force(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        edited = BLOCKS_V1.replace("version: 1.0", "version: 1.5").replace(
            "# (editable) extra\n", "# (editable) extra\nmore: 1\n"
        )
        ci.write_text(edited.removeprefix(f"# {HEADER}\n"))
        with ctx:
            code = _sync_exit_code(BlocksSpace())

        assert code == 0
        assert ci.read_text() == edited
        assert "ci.yml: taken over, its editable blocks kept" in strip_ansi(capsys.readouterr().err)
        assert _lock_entry(project, "ci.yml")["editable"] == {
            "version": "1.5",
            "extra": "more: 1\n",
        }

    def test_headerless_file_without_its_marker_lines_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        class NotesSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"NOTES.md": ManagedFile(FIXTURES, "notes_marked.md")}

        notes = project / "NOTES.md"
        notes.write_text("Mine.\n\n## Standard\n\nFixed text.\n")
        with ctx:
            code = _sync_exit_code(NotesSpace())

        assert code == 2
        assert notes.read_text() == "Mine.\n\n## Standard\n\nFixed text.\n"
        assert "NOTES.md: exists without the managed header" in strip_ansi(capsys.readouterr().err)

    def test_headerless_file_whose_blocks_only_marker_lines_separate_is_not_taken_over(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        ci.write_text("name: fixture\nversion: 1.5\njobs:\n    - test\nmore: 1\nend: true\n")
        with ctx:
            code = _sync_exit_code(BlocksSpace())

        assert code == 2
        assert "ci.yml: exists without the managed header" in strip_ansi(capsys.readouterr().err)

    def test_headerless_markdown_keeps_its_edited_block(self, ctx: Context, project: Path) -> None:
        class NotesSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"NOTES.md": ManagedFile(FIXTURES, "notes_block.md")}

        notes = project / "NOTES.md"
        with ctx:
            NotesSpace().managed_content_sync()
            written = notes.read_text()
            (project / "bake.lock").unlink()
            edited = written.replace(f"<!-- {HEADER} -->\n\n", f"<!-- {HEADER} -->\n\nMine.\n")
            notes.write_text(edited.removeprefix(f"<!-- {HEADER} -->\n\n"))
            NotesSpace().managed_content_sync()

        assert notes.read_text() == edited
        assert _lock_entry(project, "NOTES.md")["editable"] == {"notes": "Mine.\n"}

    def test_headerless_file_differing_outside_its_blocks_errors_and_force_writes_defaults(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        ci = project / "ci.yml"
        hand = (
            BLOCKS_V1.removeprefix(f"# {HEADER}\n")
            .replace("version: 1.0", "version: 1.5")
            .replace("end: true", "end: false")
        )
        ci.write_bytes(hand.encode())
        with ctx:
            code = _sync_exit_code(BlocksSpace())
            after_error = _snapshot(project)
            BlocksSpace().managed_content_sync(force=True)

        assert code == 2
        assert after_error == {"ci.yml": hand.encode()}
        assert "ci.yml: exists without the managed header" in strip_ansi(capsys.readouterr().err)
        assert ci.read_text() == BLOCKS_V1
        assert "editable" not in _lock_entry(project, "ci.yml")


class TestFnoxGitignore:
    def test_fnox_append_is_a_no_op_on_the_managed_gitignore(
        self, ctx: Context, project: Path
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            before = gitignore.read_text()
            _ensure_gitignored(project / FNOX_LOCAL_FILE)

        assert gitignore.read_text() == before


class TestRenovateConfig:
    def test_renovate_space_writes_renovate_config_keeping_repo_rules(
        self, ctx: Context, project: Path
    ) -> None:
        class ManagedRenovateSpace(RenovateSpace):
            bake_manage_content = True

        renovate = project / ".github" / "renovate.json5"
        with ctx:
            ManagedRenovateSpace().managed_content_sync()
            written = renovate.read_text()
            edited = written.replace(
                'minimumReleaseAge: "1 day",\n',
                'minimumReleaseAge: "1 day",\n    automerge: true,\n',
            ).replace('"config:recommended"]', '"config:recommended", ":semanticCommits"]')
            renovate.write_text(edited)
            ManagedRenovateSpace().managed_content_sync()

        assert written == (
            f"// {HEADER}\n{{\n"
            '    extends: ["config:recommended"],\n'
            '    $schema: "https://docs.renovatebot.com/renovate-schema.json",\n'
            '    minimumReleaseAge: "1 day",\n}\n'
        )
        assert renovate.read_text() == edited
        assert _lock_entry(project, ".github/renovate.json5")["editable"] == {
            "extends": '    extends: ["config:recommended", ":semanticCommits"],\n',
            "repo": "    automerge: true,\n",
        }
        assert _lock_entry(project, ".github/renovate.json5")["editable"] == {
            "extends": '    extends: ["config:recommended", ":semanticCommits"],\n',
            "repo": "    automerge: true,\n",
        }


RELEASERC = Path(__file__).parents[5] / ".releaserc.mjs"
SEMANTIC_PR_WORKFLOW = (
    Path(__file__).parents[5] / ".github" / "workflows" / "semantic-pull-request.yml"
)
SEMANTIC_PR_PATH = ".github/workflows/semantic-pull-request.yml"


class ManagedZervSpace(ZervFlowGitHubActionsSpace):
    bake_manage_content = True


class TestZervFlowGitHubActionsSpace:
    def test_writes_releaserc_as_a_whole_fixed_file(self, ctx: Context, project: Path) -> None:
        with ctx:
            ManagedZervSpace().managed_content_sync()

        assert (project / ".releaserc.mjs").read_text() == RELEASERC.read_text()

    def test_writes_semantic_pull_request_workflow_with_editable_steps(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedZervSpace().managed_content_sync()

        assert (project / SEMANTIC_PR_PATH).read_text() == SEMANTIC_PR_WORKFLOW.read_text()


CI_PATH = ".github/workflows/ci.yml"
CD_PATH = ".github/workflows/cd.yml"
HAND_WRITTEN_JOB = "    monorepo-projects:\n        uses: ./.github/workflows/affected.yml\n"
VERSIONING_BANNER = f"    # Versioning\n    # {'=' * 52}\n"
ADDITIONAL_JOBS = "    # additional jobs\n"
ZERV_PIN_BLOCKS = {
    CI_PATH: {
        "pin_check_pre_release_wislertt_zerv",
        "pin_zerv_versioning_wislertt_zerv",
        "pin_tag_pre_release_wislertt_zerv",
    },
    CD_PATH: {
        "pin_semantic_release_wislertt_zerv",
        "pin_zerv_versioning_wislertt_zerv",
        "pin_create_version_prefix_tags_wislertt_zerv",
    },
}


class TestCiCdWorkflows:
    @pytest.mark.parametrize("path", [CI_PATH, CD_PATH])
    def test_writes_zerv_jobs_under_the_versioning_banner(
        self, ctx: Context, project: Path, path: str
    ) -> None:
        with ctx:
            ManagedZervSpace().managed_content_sync()

        written = (project / path).read_text()
        assert "    # Versioning\n" in written
        assert (
            "        uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@"
        ) in written
        assert re.search(rf"{VERSIONING_BANNER}    [\w-]+:\n", written)
        assert written.endswith(f"\n\n{ADDITIONAL_JOBS}")
        assert written.count(ADDITIONAL_JOBS) == 1
        assert "editable" not in _lock_entry(project, path)

    @pytest.mark.parametrize("path", [CI_PATH, CD_PATH])
    def test_a_hand_written_job_in_the_versioning_block_is_kept(
        self, ctx: Context, project: Path, path: str
    ) -> None:
        workflow = project / path
        with ctx:
            ManagedZervSpace().managed_content_sync()
            edited = workflow.read_text() + HAND_WRITTEN_JOB
            workflow.write_text(edited)
            ManagedZervSpace().managed_content_sync()

        assert edited.endswith(f"\n\n{ADDITIONAL_JOBS}{HAND_WRITTEN_JOB}")
        assert workflow.read_text() == edited
        assert _lock_entry(project, path)["editable"] == {"versioning": HAND_WRITTEN_JOB}

    @pytest.mark.parametrize("path", [CI_PATH, CD_PATH])
    def test_pin_bump_in_the_zerv_jobs_survives_sync(
        self, ctx: Context, project: Path, path: str
    ) -> None:
        workflow = project / path
        with ctx:
            ManagedZervSpace().managed_content_sync()
            bumped = PINNED_SHA.sub("@" + "a" * 40, workflow.read_text())
            workflow.write_text(bumped)
            ManagedZervSpace().managed_content_sync()

        assert workflow.read_text() == bumped
        assert set(_lock_entry(project, path)["editable"]) == ZERV_PIN_BLOCKS[path]


class ManagedSecuritySpace(SecurityGitHubActionsSpace):
    bake_manage_content = True


class ManagedGitHubActionsSpace(GitHubActionsSpace):
    bake_manage_content = True


class ManagedRenovateOnlySpace(RenovateSpace):
    bake_manage_content = True


BASE_FILES = {".gitignore", ".worktreeinclude", "oxfmt.config.ts"}


class TestGitHubActionsSplit:
    @pytest.mark.parametrize(
        ("space", "files"),
        [
            pytest.param(ManagedGitHubActionsSpace, set(), id="github-actions"),
            pytest.param(ManagedRenovateOnlySpace, {".github/renovate.json5"}, id="renovate"),
            pytest.param(ManagedSecuritySpace, {".github/workflows/security.yml"}, id="security"),
            pytest.param(
                ManagedZervSpace,
                {
                    ".releaserc.mjs",
                    ".github/workflows/semantic-pull-request.yml",
                    ".github/workflows/ci.yml",
                    ".github/workflows/cd.yml",
                },
                id="zerv-flow",
            ),
        ],
    )
    def test_each_space_manages_only_its_own_files(
        self, ctx: Context, project: Path, space: type[BaseSpace], files: set[str]
    ) -> None:
        with ctx:
            space().managed_content_sync()

        lock = tomllib.loads((project / "bake.lock").read_text())
        assert set(lock["managed-content"]) == BASE_FILES | files


class ManagedPythonSpace(PythonSpace):
    bake_manage_content = True


class ManagedPythonLibSpace(PythonLibSpace):
    bake_manage_content = True


class ManagedRustSpace(RustSpace):
    bake_manage_content = True


class RustAfterManagedSpace(RustSpace):
    bake_manage_content = True


SECURITY_PATH = ".github/workflows/security.yml"
LINT_PATH = ".github/workflows/lint.yml"
BUILD_PATH = ".github/workflows/build.yml"
TEST_PATH = ".github/workflows/test.yml"
TEST_LEG_PATH = ".github/workflows/test-leg.yml"


class RepoWorkflowsSpace(ZervFlowGitHubActionsSpace, SonarQubeSpace, CodecovSpace, PythonLibSpace):
    bake_manage_content = True

    zerv_flow = ZERV_FLOW_PYTHON_LIB


class NoReportWorkflowsSpace(RepoWorkflowsSpace):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        steps = super()._get_ci_steps()
        return {name: step for name, step in steps.items() if "report" not in step.workflows}


class HookToolWorkflowsSpace(RepoWorkflowsSpace, PreCommitSpace): ...


FLOW_WORKFLOW_PATHS = {TEST_PATH, LINT_PATH, BUILD_PATH}


PINNED_SHA = re.compile(r"@[0-9a-f]{40}\b")
WORKFLOWS = [
    pytest.param(ManagedSecuritySpace, SECURITY_PATH, id="security"),
    pytest.param(RepoWorkflowsSpace, LINT_PATH, id="lint"),
    pytest.param(HookToolWorkflowsSpace, LINT_PATH, id="lint-with-hook-tool"),
    pytest.param(RepoWorkflowsSpace, BUILD_PATH, id="build"),
    pytest.param(RepoWorkflowsSpace, TEST_LEG_PATH, id="test-leg"),
]
PINNED_WORKFLOWS = [
    *WORKFLOWS,
    pytest.param(ManagedZervSpace, SEMANTIC_PR_PATH, id="semantic-pull-request"),
]
# the last fixed line of the trivy step, which its steps block follows
TRIVY_STEP_END = "              name: run-trivy-scan\n"
STEPS_WORKFLOWS = [
    pytest.param(RepoWorkflowsSpace, LINT_PATH, "lint_steps", None, id="lint"),
    pytest.param(RepoWorkflowsSpace, BUILD_PATH, "build_steps", None, id="build"),
    pytest.param(NoReportWorkflowsSpace, TEST_PATH, "test_steps", None, id="test"),
    pytest.param(
        ManagedSecuritySpace,
        SECURITY_PATH,
        "trivy_scan_steps",
        TRIVY_STEP_END,
        id="security-trivy",
    ),
    pytest.param(
        ManagedSecuritySpace, SECURITY_PATH, "gitleaks_steps", None, id="security-gitleaks"
    ),
    pytest.param(
        ManagedZervSpace,
        SEMANTIC_PR_PATH,
        "semantic_pull_request_steps",
        None,
        id="semantic-pull-request",
    ),
]


class TestWorkflows:
    @pytest.fixture(autouse=True)
    def python_project(self, project: Path) -> None:
        write_pyproject(project)

    def test_security_workflow_scans_with_trivy_and_gitleaks(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            ManagedSecuritySpace().managed_content_sync()

        written = (project / SECURITY_PATH).read_text()
        assert written.startswith(f"# {HEADER}\nname: security\non:\n    push:\n")
        assert (
            "    trivy-scan:\n"
            "        name: trivy-scan\n"
            "        runs-on: ubuntu-26.04\n"
            "        timeout-minutes: 10\n"
            "        steps:\n"
        ) in written
        assert (
            "    gitleaks:\n"
            "        name: gitleaks\n"
            "        runs-on: ubuntu-26.04\n"
            "        timeout-minutes: 10\n"
            "        steps:\n"
        ) in written
        assert (
            "            - name: run-gitleaks\n              uses: gitleaks/gitleaks-action@"
            in written
        )
        assert (
            "            - uses: aquasecurity/trivy-action@"
            "ed142fd0673e97e23eac54620cfb913e5ce36c25 # v0.36.0\n"
            "              with:\n"
            "                  scan-type: fs\n"
            "                  format: table\n"
            '                  exit-code: "1"\n'
            '                  vuln-type: "os,library"\n'
            "              name: run-trivy-scan\n"
            "\n    gitleaks:\n"
        ) in written
        assert "jobs:\n    trivy-scan:\n" in written
        assert written.endswith(
            "              env:\n                  GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n"
            f"\n{ADDITIONAL_JOBS}"
        )
        assert "(editable)" not in written

    def test_stored_block_a_release_renamed_is_dropped_with_a_note(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        lock = project / "bake.lock"
        entry = f'[managed-content."{SECURITY_PATH}"]\n'
        with ctx:
            ManagedSecuritySpace().managed_content_sync()
            written = (project / SECURITY_PATH).read_text()
            # the name the block had before the naming convention
            lock.write_text(
                lock.read_text().replace(entry, entry + 'editable.trivy_runs_on = "self-hosted"\n')
            )
            capsys.readouterr()
            ManagedSecuritySpace().managed_content_sync()

        assert (project / SECURITY_PATH).read_text() == written
        assert "        runs-on: ubuntu-26.04\n" in written
        assert "editable" not in _lock_entry(project, SECURITY_PATH)
        assert (
            f"{SECURITY_PATH}: editable block 'trivy_runs_on' is no longer in the template, its "
            "content is dropped; move it if you need it:\n    self-hosted\n"
        ) in strip_ansi(capsys.readouterr().err)
        assert "cargo" not in written

    def test_trivy_inputs_stored_under_the_block_name_with_the_with_line_are_dropped_with_a_note(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        lock = project / "bake.lock"
        entry = f'[managed-content."{SECURITY_PATH}"]\n'
        stored = '              with:\n                  exit-code: "0"\n'
        with ctx:
            ManagedSecuritySpace().managed_content_sync()
            written = (project / SECURITY_PATH).read_text()
            lock.write_text(
                lock.read_text().replace(
                    entry, f"{entry}editable.trivy_scan_with = {json.dumps(stored)}\n"
                )
            )
            capsys.readouterr()
            ManagedSecuritySpace().managed_content_sync()

        assert (project / SECURITY_PATH).read_text() == written
        assert "              with:\n                  scan-type: fs\n" in written
        assert 'exit-code: "1"' in written
        assert "editable" not in _lock_entry(project, SECURITY_PATH)
        assert (
            f"{SECURITY_PATH}: editable block 'trivy_scan_with' is no longer in the template, its "
            "content is dropped; move it if you need it:\n"
        ) in strip_ansi(capsys.readouterr().err)

    def test_company_space_inserts_trivy_inputs_and_a_job_at_the_security_hooks(
        self, ctx: Context, project: Path
    ) -> None:
        class CompanySpace(ManagedSecuritySpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                files[SECURITY_PATH] = (
                    files[SECURITY_PATH]
                    .insert("trivy_scan_with", "severity: HIGH,CRITICAL\n")
                    .insert("jobs", "audit:\n    runs-on: ubuntu-latest\n\n")
                )
                return files

        workflow = project / SECURITY_PATH
        with ctx:
            CompanySpace().managed_content_sync()
            edited = (
                workflow.read_text()
                .replace("CRITICAL\n", "CRITICAL\n                  ignore-unfixed: true\n")
                .replace('exit-code: "1"', 'exit-code: "0"')
            )
            workflow.write_text(edited)
            CompanySpace().managed_content_sync()

        assert (
            '                  exit-code: "0"\n'
            '                  vuln-type: "os,library"\n'
            "                  severity: HIGH,CRITICAL\n"
            "                  ignore-unfixed: true\n"
            "              name: run-trivy-scan\n"
        ) in workflow.read_text()
        assert workflow.read_text().endswith(
            "                  GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n"
            f"\n    audit:\n        runs-on: ubuntu-latest\n\n{ADDITIONAL_JOBS}"
        )
        assert set(_lock_entry(project, SECURITY_PATH)["editable"]) == {"trivy_scan_inputs"}

    def test_company_space_inserts_gitleaks_env_and_repo_edits_permissions(
        self, ctx: Context, project: Path
    ) -> None:
        class CompanySpace(ManagedSecuritySpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                files[SECURITY_PATH] = files[SECURITY_PATH].insert(
                    "gitleaks_env", "GITLEAKS_LICENSE: ${{ secrets.GITLEAKS_LICENSE }}\n"
                )
                return files

        workflow = project / SECURITY_PATH
        with ctx:
            CompanySpace().managed_content_sync()
            edited = workflow.read_text().replace(
                "    contents: read\n", "    contents: read\n    pull-requests: write\n"
            )
            workflow.write_text(edited)
            CompanySpace().managed_content_sync()

        written = workflow.read_text()
        assert (
            "permissions:\n    contents: read\n    pull-requests: write\n\nconcurrency:\n"
        ) in written
        assert (
            "              env:\n"
            "                  GITLEAKS_LICENSE: ${{ secrets.GITLEAKS_LICENSE }}\n"
            "                  GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n"
        ) in written
        assert set(_lock_entry(project, SECURITY_PATH)["editable"]) == {"workflow_keys"}

    @pytest.mark.parametrize(("space", "path"), PINNED_WORKFLOWS)
    def test_no_pin_or_inline_block_carries_an_editable_comment(
        self, ctx: Context, project: Path, space: type[BaseSpace], path: str
    ) -> None:
        with ctx:
            space().managed_content_sync()

        lines = (project / path).read_text().splitlines()
        uses = [i for i, line in enumerate(lines) if PINNED_SHA.search(line)]
        runs_on = [line for line in lines if "runs-on:" in line or "timeout-minutes:" in line]
        assert uses
        assert all("(editable)" not in lines[i - 1] for i in uses)
        assert runs_on
        assert all("(editable)" not in line for line in runs_on)

    def test_lint_workflow_lints_every_tier_and_caches_no_hook_tool_without_one(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            RepoWorkflowsSpace().managed_content_sync()

        written = (project / LINT_PATH).read_text()
        assert written.startswith(f"# {HEADER}\nname: lint\n\non:\n    workflow_call:\n\n")
        assert (
            "jobs:\n"
            "    lint:\n        name: lint\n"
            "        runs-on: ubuntu-26.04\n"
            "        timeout-minutes: 30\n"
            "        steps:\n"
        ) in written
        assert written.endswith(f"              run: bake lint --all-tiers\n\n{ADDITIONAL_JOBS}")
        assert "pre-commit" not in written

    def test_lint_workflow_caches_the_hook_tool_and_leaves_its_run_to_bake_lint(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            HookToolWorkflowsSpace().managed_content_sync()

        written = (project / LINT_PATH).read_text()
        lint_run = written.index("              run: bake lint --all-tiers\n")
        assert written.index("~/.cache/pre-commit") < lint_run
        assert "hashFiles('.pre-commit-config.yaml')" in written
        assert "run-pre-commit" not in written
        assert "pre-commit run" not in written

    def test_build_workflow_builds_each_leg_and_uploads_its_dist(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            RepoWorkflowsSpace().managed_content_sync()

        written = (project / BUILD_PATH).read_text()
        assert (
            "                default: |\n"
            "                    [\n"
            '                        {"os": "ubuntu-26.04"}\n'
            "                    ]\n"
        ) in written
        assert "                include: ${{ fromJSON(inputs.targets) }}\n" in written
        assert "        runs-on: ${{ matrix.os }}\n" in written
        assert '              run: bake build --version "$VERSION"\n' in written
        assert "TARGET" not in written
        assert "name: dist-${{ matrix.target || 'default' }}\n" in written
        assert not [line for line in written.splitlines() if "run:" in line and "inputs." in line]

    @pytest.mark.parametrize("space", [ManagedPythonSpace, ManagedPythonLibSpace])
    def test_python_spaces_write_no_github_workflow(
        self, ctx: Context, project: Path, space: type[BaseSpace]
    ) -> None:
        with ctx:
            space().managed_content_sync()

        assert not (project / ".github").exists()

    @pytest.mark.parametrize(
        ("command", "space", "path"),
        mark_slow_except(
            {f"managed_content_sync-{workflow.id}" for workflow in PINNED_WORKFLOWS}
            | {"lint-lint"},
            (
                (
                    f"{command}-{workflow.id}",
                    pytest.param(command, *workflow.values, id=f"{command}-{workflow.id}"),
                )
                for workflow in PINNED_WORKFLOWS
                for command in ("managed_content_sync", "lint")
            ),
        ),
    )
    def test_pin_bump_in_steps_survives(
        self, ctx: Context, project: Path, space: type[BaseSpace], path: str, command: str
    ) -> None:
        workflow = project / path
        (project / "pyproject.toml").write_text('[tool.uv]\nexclude-newer = "1 day"\n')
        with ctx:
            space().managed_content_sync()
            bumped = PINNED_SHA.sub("@" + "a" * 40, workflow.read_text())
            workflow.write_text(bumped)
            with passing_tools(ctx):
                getattr(space(), command)()

        assert "a" * 40 in bumped
        assert workflow.read_text() == bumped
        assert "a" * 40 in "".join(_lock_entry(project, path)["editable"].values())

    @pytest.mark.parametrize(
        ("space", "path"),
        [*PINNED_WORKFLOWS, pytest.param(RepoWorkflowsSpace, TEST_PATH, id="test")],
    )
    def test_repo_only_job_under_the_additional_jobs_line_is_kept(
        self, ctx: Context, project: Path, space: type[BaseSpace], path: str
    ) -> None:
        job = "    mine:\n        runs-on: ubuntu-latest\n        steps:\n            - run: true\n"
        workflow = project / path
        with ctx:
            space().managed_content_sync()
            edited = workflow.read_text() + job
            workflow.write_text(edited)
            space().managed_content_sync()

        assert edited.endswith(f"\n\n{ADDITIONAL_JOBS}{job}")
        assert edited.count(ADDITIONAL_JOBS) == 1
        assert workflow.read_text() == edited
        assert _lock_entry(project, path)["editable"] == {"jobs": job}

    @pytest.mark.parametrize(("space", "path", "block", "marker"), STEPS_WORKFLOWS)
    def test_repo_step_after_the_last_step_is_kept_across_sync_and_upgrade(
        self,
        ctx: Context,
        project: Path,
        space: type[BaseSpace],
        path: str,
        block: str,
        marker: str | None,
    ) -> None:
        base: Any = space

        def upgrade(files: dict[str, ManagedFile]) -> None:
            current = files[path]
            # stands in for a release that changes the template's fixed text
            files[path] = ManagedFile.from_text(
                current.read_template().replace(
                    "        steps:\n", "        timeout-minutes: 30\n        steps:\n", 1
                ),
                package=current.package,
                name=current.name,
            )

        class UpgradedSpace(base):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                files = super()._get_managed_files()
                if path not in FLOW_WORKFLOW_PATHS:
                    upgrade(files)
                return files

            def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
                # a reusable workflow of the flow is declared in its jobs, not its managed files
                jobs = super()._get_zerv_flow_jobs()
                if path in FLOW_WORKFLOW_PATHS:
                    upgrade(jobs.workflows)
                return jobs

        # the repo writes its own blank line above its step; a marker is the fixed line before it
        step = "\n            - name: mine\n              run: true\n"
        job_end = f"\n{ADDITIONAL_JOBS}"
        workflow = project / path
        with ctx:
            space().managed_content_sync()
            written = workflow.read_text()
            assert written.endswith(job_end)
            edited = (
                written.replace(marker, marker + step, 1)
                if marker
                else written.removesuffix(job_end) + step + job_end
            )
            workflow.write_text(edited)
            space().managed_content_sync()
            synced = workflow.read_text()
            UpgradedSpace().managed_content_sync()

        upgraded = workflow.read_text()
        assert synced == edited
        assert "        timeout-minutes: 30\n" in upgraded
        assert step in upgraded
        assert _lock_entry(project, path)["editable"] == {block: step}


class ValueSpace(ManagedSpace):
    target: str = "ci.yml"
    template: str = "t.yml"
    project_name: str = "demo"
    jobs: str = ""

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {self.target: ManagedFile(TEMPLATE_PACKAGE, self.template)}

    @override
    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        return {"project_name": self.project_name, "extra_jobs": self.jobs}


VALUE_TEMPLATE = """name: {{ bakefile.project_name }}
jobs:
    build: {}
    # jobs from Spaces
    {{ bakefile.extra_jobs }}
    # end of jobs from Spaces
"""


class TestBakefileValues:
    def test_setting_and_hook_values_are_rendered_and_never_locked(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        make_template(VALUE_TEMPLATE)
        with ctx:
            ValueSpace(jobs="test:\n    needs: build\n").managed_content_sync()

        assert (project / "ci.yml").read_text() == (
            f"# {HEADER}\nname: demo\njobs:\n    build: {{}}\n    # jobs from Spaces\n"
            "    test:\n        needs: build\n    # end of jobs from Spaces\n"
        )
        assert set(_lock_entry(project, "ci.yml")) == {"template", "hash"}

    def test_block_and_value_names_are_read_from_the_template_text(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        make_template(
            "name: {{ bakefile.project_name }}\n# (editable) more\n"
            "{% editable more %}\n{% endeditable %}\n"
        )
        ci = project / "ci.yml"
        with ctx:
            ValueSpace().managed_content_sync()
            ci.write_text(ci.read_text() + "mine: 1\n")
            ValueSpace().managed_content_sync()

        assert ci.read_text() == f"# {HEADER}\nname: demo\n# (editable) more\nmine: 1\n"
        assert _lock_entry(project, "ci.yml")["editable"] == {"more": "mine: 1\n"}

    def test_changed_hook_value_is_rewritten_with_a_note_keeping_editable_blocks(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        make_template(
            VALUE_TEMPLATE + "# (editable) more\n{% editable more %}\n{% endeditable %}\n"
        )
        ci = project / "ci.yml"

        with ctx:
            ValueSpace(jobs="lint: {}\n").managed_content_sync()
            ci.write_text(ci.read_text() + "mine: 1\n")
            capsys.readouterr()
            ValueSpace(jobs="lint: {}\ntest: {}\n").managed_content_sync()

        assert ci.read_text().endswith(
            "    lint: {}\n    test: {}\n    # end of jobs from Spaces\n"
            "# (editable) more\nmine: 1\n"
        )
        err = strip_ansi(capsys.readouterr().err)
        assert "ci.yml: bakefile value 'extra_jobs' differs from what the Bakebook gives now" in err

    def test_hand_edit_inside_a_value_is_reverted_with_a_note_and_lint_reports_drift(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        make_template(VALUE_TEMPLATE)
        ci = project / "ci.yml"
        with ctx:
            ValueSpace(jobs="lint: {}\n").managed_content_sync()
            written = ci.read_text()
            ci.write_text(written.replace("name: demo", "name: mine"))
            with passing_tools(ctx), pytest.raises(typer.Exit) as exc_info:
                ValueSpace(jobs="lint: {}\n").lint()
            capsys.readouterr()
            ValueSpace(jobs="lint: {}\n").managed_content_sync()

        assert exc_info.value.exit_code == 1
        assert ci.read_text() == written
        assert "bakefile value 'project_name' differs" in strip_ansi(capsys.readouterr().err)

    def test_removed_hook_value_empties_it_and_its_banner_stays(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        make_template(VALUE_TEMPLATE)
        with ctx:
            ValueSpace(jobs="lint: {}\n").managed_content_sync()
            ValueSpace().managed_content_sync()

        assert (project / "ci.yml").read_text() == (
            f"# {HEADER}\nname: demo\njobs:\n    build: {{}}\n    # jobs from Spaces\n"
            "    # end of jobs from Spaces\n"
        )

    def test_multi_line_value_is_indented_without_trailing_whitespace(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        make_template(VALUE_TEMPLATE)
        with ctx:
            ValueSpace(jobs="a: 1\n\nb:\n    c: 2").managed_content_sync()

        assert (
            "    # jobs from Spaces\n    a: 1\n\n    b:\n        c: 2\n    # end"
            in (project / "ci.yml").read_text()
        )

    def test_default_may_contain_a_value_and_follows_it_while_untouched(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        name = make_template(
            "name: {% editable name %}{{ bakefile.project_name }}-ci{% endeditable %}\n"
        )

        class Space(ManagedSpace):
            project_name: str = "demo"

            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"ci.yml": ManagedFile(TEMPLATE_PACKAGE, name)}

            @override
            def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
                return {"project_name": self.project_name}

        with ctx:
            Space().managed_content_sync()
            first = (project / "ci.yml").read_text()
            Space(project_name="other").managed_content_sync()

        assert first == f"# {HEADER}\nname: demo-ci\n"
        assert (project / "ci.yml").read_text() == f"# {HEADER}\nname: other-ci\n"

    def test_raw_passes_tag_like_text_through(
        self, ctx: Context, project: Path, make_template
    ) -> None:
        name = make_template(
            "a: {% raw %}{{ bakefile.x }} {% editable y %}{% endraw %}\n"
            "b: {% raw %}{%{% endraw %}\n"
            "c: {% editable c %}{% raw %}{%{% endraw %}{% endeditable %}\n"
        )
        with ctx:
            _template_space("ci.yml", name).managed_content_sync()
            _template_space("ci.yml", name).managed_content_sync()

        assert (project / "ci.yml").read_text() == (
            f"# {HEADER}\na: {{{{ bakefile.x }}}} {{% editable y %}}\nb: {{%\nc: {{%\n"
        )
        assert "editable" not in _lock_entry(project, "ci.yml")

    @pytest.mark.parametrize(
        ("template", "message"),
        [
            pytest.param(
                "a:\n{% editable x %}\n{% endeditable %}\n{{ bakefile.extra_jobs }}\n"
                "{{ bakefile.project_name }}\n",
                "bakefile value 'extra_jobs' needs fixed text between it "
                "and the editable block 'x' before it: add a fixed line between them",
                id="adjacent",
            ),
            pytest.param(
                "a:\n{% editable x %}\n{% endeditable %}\n\n{{ bakefile.extra_jobs }}\n",
                "bakefile value 'extra_jobs' needs fixed text that is not blank between it "
                "and the editable block 'x' before it: add a fixed line between them",
                id="blank-line-after-block",
            ),
            pytest.param(
                "a:\n{{ bakefile.extra_jobs }}\n\n{% editable x %}\n{% endeditable %}\n",
                "editable block 'x' needs fixed text that is not blank between it "
                "and the bakefile value 'extra_jobs' before it: add a fixed line between them",
                id="blank-line-before-block",
            ),
            pytest.param(
                "a: {{ bakefile.extra_jobs }}\n# {{ bakefile.project_name }}\n",
                "bakefile value 'extra_jobs' has more than one line, so its tag must sit alone",
                id="multi-line-inline",
            ),
            pytest.param(
                "a: {{bakefile.extra_jobs}}\n",
                "malformed tag near '{{bakefile.extra_jobs",
                id="near-miss",
            ),
            pytest.param(
                "a: {% raw %}{{ bakefile.extra_jobs }}\n",
                "`{% raw %}` needs `{% endraw %}`",
                id="unclosed-raw",
            ),
        ],
    )
    def test_load_error_exits_2_and_writes_nothing(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        make_template,
        template: str,
        message: str,
    ) -> None:
        make_template(template)

        with ctx:
            code = _sync_exit_code(ValueSpace(jobs="a\nb\n"))

        assert code == 2
        assert message in strip_ansi(capsys.readouterr().err)
        assert list(project.iterdir()) == []

    def test_value_that_is_not_text_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        name = make_template("a: {{ bakefile.count }}\n")

        class Space(ManagedSpace):
            count: Any = 3

            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"ci.yml": ManagedFile(TEMPLATE_PACKAGE, name)}

            @override
            def _get_managed_values(self, fetch: Fetch) -> dict[str, Any]:
                return {"count": self.count}

        with ctx:
            code = _sync_exit_code(Space())

        assert code == 2
        assert "bakefile value 'count' must be text, got int" in strip_ansi(capsys.readouterr().err)
        assert list(project.iterdir()) == []


class TestManagedValues:
    def test_value_the_bakebook_does_not_give_exits_2(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, make_template
    ) -> None:
        name = make_template("a: {{ bakefile.missing }}\n")

        class Space(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"ci.yml": ManagedFile(TEMPLATE_PACKAGE, name)}

        with ctx:
            code = _sync_exit_code(Space())

        assert code == 2
        assert "bakefile value 'missing' is not among the values the Bakebook gives" in strip_ansi(
            capsys.readouterr().err
        )
        assert list(project.iterdir()) == []

    @pytest.mark.usefixtures("project")
    def test_only_sync_may_fetch_and_only_refresh_fetches_again(
        self, ctx: Context, make_template
    ) -> None:
        make_template("pin: {{ bakefile.pin }}\n")
        modes: list[Fetch] = []

        class PinSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"ci.yml": ManagedFile(TEMPLATE_PACKAGE, "t.yml")}

            def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
                modes.append(fetch)
                return {"pin": "1"}

        with ctx:
            PinSpace().managed_content_sync()
            sync_modes = list(modes)
            modes.clear()
            PinSpace().managed_content_sync(refresh=True)
            refresh_modes = list(modes)
            modes.clear()
            PinSpace().managed_content_lock()
            _lint_exit_code(PinSpace(), ctx)

        assert sync_modes == [Fetch.WHEN_NEEDED]
        assert refresh_modes == [Fetch.REFRESH]
        assert set(modes) == {Fetch.NEVER}

    @pytest.mark.usefixtures("project")
    def test_lint_builds_the_values_once_for_its_lock_and_check(
        self, ctx: Context, make_template
    ) -> None:
        make_template("pin: {{ bakefile.pin }}\n")
        modes: list[Fetch] = []

        class PinSpace(ManagedSpace):
            def _get_managed_files(self) -> dict[str, ManagedFile]:
                return {"ci.yml": ManagedFile(TEMPLATE_PACKAGE, "t.yml")}

            def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
                modes.append(fetch)
                return {"pin": "1"}

        with ctx:
            _lint_exit_code(PinSpace(), ctx)

        assert modes == [Fetch.NEVER]


class NodeSpace(ManagedSpace):
    def _get_gitignore_lines(self) -> set[str]:
        return super()._get_gitignore_lines() | {"node_modules/"}


class TestGitignoreLines:
    def test_child_space_line_is_sorted_in_and_the_repo_block_is_kept(
        self, ctx: Context, project: Path
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            NodeSpace().managed_content_sync()
            edited = gitignore.read_text() + "/repo-rule\n"
            gitignore.write_text(edited)
            NodeSpace().managed_content_sync()

        assert edited.startswith(f"# {HEADER}\n\n{TEMPLATES_START}")
        assert edited.endswith(f"{SPACE_LINES}node_modules/\n\n{REPO_BLOCK}/repo-rule\n")
        assert gitignore.read_text() == edited

    def test_child_space_removes_a_parent_line_and_its_negation_comes_last(
        self, ctx: Context, project: Path
    ) -> None:
        class NegatingSpace(ManagedSpace):
            def _get_gitignore_lines(self) -> set[str]:
                return (super()._get_gitignore_lines() - {".scratch"}) | {"!.env.example"}

        with ctx:
            NegatingSpace().managed_content_sync()

        without_scratch = SPACE_LINES.replace(".scratch\n", "")
        text = (project / ".gitignore").read_text()
        assert text.endswith(f"{without_scratch}!.env.example\n\n{REPO_BLOCK}")


class LocalFileSpace(ManagedSpace):
    def _get_local_files(self) -> set[str]:
        return super()._get_local_files() | {"sub/.env"}


def _listed_by_worktree_include(project: Path) -> set[str]:
    listed = subprocess.run(
        ["git", "ls-files", "--others", "--ignored", "--exclude-from=.worktreeinclude"],
        cwd=project,
        capture_output=True,
        text=True,
        check=True,
    )
    return set(listed.stdout.splitlines())


class TestWorktreeInclude:
    def test_sync_writes_the_sorted_local_files_and_keeps_the_repo_block(
        self, ctx: Context, project: Path
    ) -> None:
        include = project / ".worktreeinclude"
        with ctx:
            ManagedSpace().managed_content_sync()
            written = include.read_text()
            include.write_text(f"{written}certs/dev.pem\n")
            ManagedSpace().managed_content_sync()

        assert written == (
            f"# {HEADER}\n\n"
            "# Local files copied into new worktrees; to change them, override _get_local_files()\n"
            "*.local.md\n*.local.toml\n.claude/settings.local.json\n.env\n.env.local\n"
            "fnox.local.toml\n\n"
            "# Never copied from these folders, unless an entry of yours below names the file\n"
            "!.scratch/**\n!.worktrees/**\n!.claude/worktrees/**\n\n"
            f"{REPO_BLOCK}"
        )
        assert include.read_text() == f"{written}certs/dev.pem\n"
        assert _lock_entry(project, ".worktreeinclude")["editable"] == {"repo": "certs/dev.pem\n"}

    def test_a_local_file_a_space_adds_is_kept_by_clean_and_copied(
        self, ctx: Context, project: Path
    ) -> None:
        space = LocalFileSpace()
        with ctx:
            space.managed_content_sync()

        assert "sub/.env" in space._get_default_exclude_patterns()
        assert "sub/.env" in (project / ".worktreeinclude").read_text().splitlines()

    def test_git_ignores_every_local_file_under_the_managed_gitignore(
        self, ctx: Context, project: Path
    ) -> None:
        samples = {
            ".env": ".env",
            ".env.local": ".env.local",
            "*.local.toml": "app.local.toml",
            "*.local.md": "notes.local.md",
            "fnox.local.toml": "fnox.local.toml",
            ".claude/settings.local.json": ".claude/settings.local.json",
        }
        with ctx:
            ManagedSpace().managed_content_sync()
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)

        ignored = subprocess.run(
            ["git", "-c", "core.excludesFile=", "check-ignore", "--no-index", *samples.values()],
            cwd=project,
            capture_output=True,
            text=True,
            check=False,
        ).stdout.splitlines()

        assert samples.keys() == ManagedSpace()._get_local_files()
        assert set(ignored) == set(samples.values())

    def test_git_lists_no_file_in_scratch_or_a_worktree_until_the_repo_block_names_it(
        self, ctx: Context, project: Path
    ) -> None:
        local_files = {
            ".env",
            ".env.local",
            "app.local.toml",
            "notes.local.md",
            "fnox.local.toml",
            ".claude/settings.local.json",
        }
        left_out = {
            ".scratch/.env",
            ".scratch/task/notes.local.md",
            ".worktrees/fix/.env",
            ".worktrees/fix/app.local.toml",
            ".claude/worktrees/fix/.env",
            ".claude/worktrees/fix/app.local.toml",
        }
        for name in local_files | left_out:
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            (project / name).write_text("x\n")
        include = project / ".worktreeinclude"
        with ctx:
            ManagedSpace().managed_content_sync()
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)

        assert _listed_by_worktree_include(project) == local_files

        named = {".scratch/.env", ".worktrees/fix/.env", ".claude/worktrees/fix/.env"}
        include.write_text("".join([include.read_text(), *(f"{name}\n" for name in sorted(named))]))
        assert _listed_by_worktree_include(project) == local_files | named


SHA_1 = "1" * 40
SHA_2 = "2" * 40
# taken at import, before the autouse fixture swaps in the offline stand-in
_DEFAULT_GITIGNORE_UPSTREAM = BaseSpace._get_gitignore_upstream


class FakeGitHub:
    def __init__(self) -> None:
        self.sha = SHA_1
        self.calls: list[str] = []
        self.offline = False

    def latest_sha(self) -> str:
        self.calls.append("ls-remote")
        if self.offline:
            raise ManagedContentError("could not read the latest commit: offline")
        return self.sha

    def template(self, sha: str, path: str) -> str:
        self.calls.append(f"{path}@{sha[0]}")
        if path == "Cobol":
            raise TemplateNotFoundError(f"gitignore template {path!r} is not in github/gitignore")
        return f"# {path} at {sha[0]}\n/{path.lower()}-out/\n"


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()
    upstream = Upstream(latest_sha=fake.latest_sha, template=fake.template)
    monkeypatch.setattr(BaseSpace, "_get_gitignore_upstream", lambda _self: upstream)
    return fake


class AddTemplateSpace(ManagedSpace):
    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Node"}


class RemoveTemplateSpace(ManagedSpace):
    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() - {"Global/Windows"}


class UnknownTemplateSpace(ManagedSpace):
    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Cobol"}


def _template_paths(text: str) -> list[str]:
    return [line.strip("# ") for line in text.splitlines() if line.startswith("### ")]


class DetachedGitignoreSpace(ManagedSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._get_managed_files()
        files[".gitignore"] = files[".gitignore"].detach()
        return files


class TestDetachedGitignore:
    @pytest.mark.parametrize("refresh", [False, True], ids=["sync", "refresh"])
    def test_is_not_fetched_for(
        self, ctx: Context, project: Path, github: FakeGitHub, refresh: bool
    ) -> None:
        gitignore = project / ".gitignore"
        gitignore.write_text(f"# {HEADER}\n# my own section\n")
        github.offline = True
        with ctx:
            DetachedGitignoreSpace().managed_content_sync(refresh=refresh)

        assert github.calls == []
        assert gitignore.read_text() == f"# {HEADER}\n# my own section\n"


class TestGitignoreTemplates:
    def test_templates_come_from_github_gitignore_by_default(
        self, ctx: Context, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(BaseSpace, "_get_gitignore_upstream", _DEFAULT_GITIGNORE_UPSTREAM)
        listed = subprocess.CompletedProcess([], 0, stdout=f"{SHA_1}\trefs/heads/main\n")
        urls: list[str] = []

        def urlopen(url: str, **_kwargs: object) -> MagicMock:
            urls.append(url)
            response = MagicMock()
            response.__enter__.return_value.read.return_value = b"/from-github/\n"
            return response

        with (
            patch("subprocess.run", return_value=listed),
            patch("urllib.request.urlopen", side_effect=urlopen),
            ctx,
        ):
            ManagedSpace().managed_content_sync()

        raw = f"https://raw.githubusercontent.com/github/gitignore/{SHA_1}/Global"
        assert sorted(urls) == [
            f"{raw}/VisualStudioCode.gitignore",
            f"{raw}/Windows.gitignore",
            f"{raw}/macOS.gitignore",
            f"https://raw.githubusercontent.com/github/gitignore/{SHA_1}/Python.gitignore",
        ]
        text = (project / ".gitignore").read_text()
        assert f"{TEMPLATES_START}{SHA_1}\n" in text
        assert "### Global/macOS ###\n/from-github/\n" in text

    def test_first_sync_fetches_the_templates_from_main_sorted_before_the_space_lines(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()

        assert (
            (project / ".gitignore")
            .read_text()
            .startswith(
                f"# {HEADER}\n\n"
                f"{TEMPLATES_START}{SHA_1}\n"
                f"{TEMPLATES_LINE}Global/VisualStudioCode, Global/Windows, Global/macOS, Python\n"
                "# To change the templates, override _get_gitignore_templates() in bakefile.py\n"
                "\n### Global/VisualStudioCode ###\n# Global/VisualStudioCode at 1\n"
                "/global/visualstudiocode-out/\n"
                "\n### Global/Windows ###\n# Global/Windows at 1\n/global/windows-out/\n"
                "\n### Global/macOS ###\n# Global/macOS at 1\n/global/macos-out/\n"
                "\n### Python ###\n# Python at 1\n/python-out/\n"
                "\n# End of github/gitignore section, sha256:"
            )
        )
        assert (
            "section, sha256:"
            in (project / ".gitignore").read_text().split("# Lines from bakefile.py")[0]
        )
        assert github.calls == [
            "ls-remote",
            "Global/VisualStudioCode@1",
            "Global/Windows@1",
            "Global/macOS@1",
            "Python@1",
        ]

    @pytest.mark.usefixtures("project", "github")
    def test_only_a_sync_that_fetches_shows_the_wait(
        self, ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            fetched = strip_ansi(capsys.readouterr().err).splitlines()
            ManagedSpace().managed_content_sync()
            cached = strip_ansi(capsys.readouterr().err)

        assert fetched[0] == f"{MARKS.start} github/gitignore"
        assert fetched[1].startswith(f"{MARKS.ok} github/gitignore  ")
        assert "github/gitignore" not in cached

    @pytest.mark.usefixtures("project")
    def test_fetch_inside_a_step_shows_no_wait_of_its_own(
        self, ctx: Context, capsys: pytest.CaptureFixture, github: FakeGitHub
    ) -> None:
        with ctx, console.step("sync"):
            ManagedSpace().managed_content_sync()

        assert github.calls
        assert "github/gitignore" not in strip_ansi(capsys.readouterr().err)

    @pytest.mark.usefixtures("project")
    def test_failed_fetch_ends_the_wait_as_failed(
        self, ctx: Context, capsys: pytest.CaptureFixture, github: FakeGitHub
    ) -> None:
        github.offline = True
        with ctx:
            code = _sync_exit_code(ManagedSpace())

        assert code == 2
        err = strip_ansi(capsys.readouterr().err)
        assert f"{MARKS.fail} github/gitignore  failed" in err
        assert "could not read the latest commit: offline" in err

    def test_same_templates_never_fetch_again_from_sync_setup_dev_or_lint(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            written = _snapshot(project)
            github.calls.clear()
            github.sha = SHA_2
            ManagedSpace().managed_content_sync()
            with patch.object(ctx, "run"):
                ManagedSpace().setup_dev(fast=2)
            lint_code = _lint_exit_code(ManagedSpace(), ctx)

        assert github.calls == []
        assert lint_code == 0
        assert _snapshot(project) == written

    @pytest.mark.parametrize(
        ("space", "paths", "fetched"),
        [
            pytest.param(
                AddTemplateSpace,
                ["Global/VisualStudioCode", "Global/Windows", "Global/macOS", "Node", "Python"],
                [
                    "Global/VisualStudioCode@1",
                    "Global/Windows@1",
                    "Global/macOS@1",
                    "Node@1",
                    "Python@1",
                ],
                id="add",
            ),
            pytest.param(
                RemoveTemplateSpace,
                ["Global/VisualStudioCode", "Global/macOS", "Python"],
                ["Global/VisualStudioCode@1", "Global/macOS@1", "Python@1"],
                id="remove",
            ),
        ],
    )
    def test_changed_list_fetches_at_the_section_commit_keeping_editable_blocks(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        github: FakeGitHub,
        space: type[ManagedSpace],
        paths: list[str],
        fetched: list[str],
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            gitignore.write_text(gitignore.read_text() + "/repo-rule\n")
            github.calls.clear()
            github.sha = SHA_2
            space().managed_content_sync()
            capsys.readouterr()
            lint_code = _lint_exit_code(space(), ctx)

        text = gitignore.read_text()
        assert github.calls == fetched
        assert f"{TEMPLATES_START}{SHA_1}\n{TEMPLATES_LINE}{', '.join(paths)}\n" in text
        assert _template_paths(text) == paths
        assert text.endswith(f"{REPO_BLOCK}/repo-rule\n")
        assert lint_code == 0
        # the row, not the step's message: on a terminal a passing step folds its messages away
        assert f"{MARKS.ok} managed-content-drift" in strip_ansi(capsys.readouterr().err)

    def test_lint_reports_a_changed_list_as_drift_without_fetching(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, github: FakeGitHub
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            written = _snapshot(project)
            github.calls.clear()
            lint_code = _lint_exit_code(AddTemplateSpace(), ctx)

        assert lint_code == 1
        assert github.calls == []
        assert _snapshot(project) == written
        err = strip_ansi(capsys.readouterr().err)
        assert ".gitignore: drift" in err
        assert "run `bake mc sync`" in err

    def test_hand_edit_in_the_section_is_drift_and_sync_restores_it_at_its_commit(
        self, ctx: Context, project: Path, capsys: pytest.CaptureFixture, github: FakeGitHub
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            written = gitignore.read_text()
            gitignore.write_text(written.replace("/global/windows-out/\n", "/mine/\n"))
            github.calls.clear()
            github.sha = SHA_2
            lint_code = _lint_exit_code(ManagedSpace(), ctx)
            lint_calls = list(github.calls)
            capsys.readouterr()
            ManagedSpace().managed_content_sync()

        assert lint_code == 1
        assert lint_calls == []
        assert "ls-remote" not in github.calls
        assert gitignore.read_text() == written
        assert "hand edits inside it are not kept" in " ".join(
            strip_ansi(capsys.readouterr().err).split()
        )

    @pytest.mark.parametrize(
        ("space", "old", "new", "commit"),
        [
            pytest.param(
                AddTemplateSpace,
                f"{TEMPLATES_LINE}Global/VisualStudioCode, Global/Windows, Global/macOS, Python\n",
                f"{TEMPLATES_LINE}Global/VisualStudioCode, Global/Windows, Global/macOS, "
                "Node, Python\n",
                "1",
                id="templates-line",
            ),
            pytest.param(
                ManagedSpace,
                f"{TEMPLATES_START}{SHA_1}\n",
                f"{TEMPLATES_START}{SHA_2}\n",
                "2",
                id="commit-line",
            ),
        ],
    )
    def test_hand_edit_of_a_start_line_is_drift_and_sync_fetches_at_the_named_commit(
        self,
        ctx: Context,
        project: Path,
        github: FakeGitHub,
        space: type[ManagedSpace],
        old: str,
        new: str,
        commit: str,
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            written = gitignore.read_text()
            gitignore.write_text(written.replace(old, new))
            github.calls.clear()
            lint_code = _lint_exit_code(space(), ctx)
            lint_calls = list(github.calls)
            space().managed_content_sync()
            lint_code_after_sync = _lint_exit_code(space(), ctx)

        templates = sorted(space()._get_gitignore_templates())
        assert written.count(old) == 1
        assert lint_code == 1
        assert lint_calls == []
        assert github.calls == [f"{path}@{commit}" for path in templates]
        assert _template_paths(gitignore.read_text()) == templates
        assert lint_code_after_sync == 0

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            pytest.param(TEMPLATES_LINE, "# Templatez: ", id="templates-line"),
            pytest.param("# End of github/gitignore section", "# End", id="end-line"),
        ],
    )
    def test_hand_edit_that_breaks_the_section_is_restored_at_its_commit(
        self, ctx: Context, project: Path, github: FakeGitHub, old: str, new: str
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            written = gitignore.read_text()
            gitignore.write_text(written.replace(old, new))
            github.calls.clear()
            github.sha = SHA_2
            ManagedSpace().managed_content_sync()

        assert written.count(old) == 1
        assert github.calls == [
            "Global/VisualStudioCode@1",
            "Global/Windows@1",
            "Global/macOS@1",
            "Python@1",
        ]
        assert gitignore.read_text() == written

    def test_hand_edit_that_breaks_the_commit_line_fetches_from_main(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            written = gitignore.read_text()
            gitignore.write_text(written.replace(f"{TEMPLATES_START}{SHA_1}", TEMPLATES_START))
            github.calls.clear()
            github.sha = SHA_2
            ManagedSpace().managed_content_sync()

        text = gitignore.read_text()
        assert github.calls[0] == "ls-remote"
        assert f"{TEMPLATES_START}{SHA_2}\n" in text
        assert TEMPLATES_START + "\n" not in text

    def test_section_pasted_into_the_editable_block_is_not_the_cache(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            written = gitignore.read_text()
            section = read_section(written)
            assert section is not None
            gitignore.write_text(written.replace(section.text, "") + section.text)
            github.calls.clear()
            github.sha = SHA_2
            lint_code = _lint_exit_code(ManagedSpace(), ctx)
            lint_calls = list(github.calls)
            ManagedSpace().managed_content_sync()

        text = gitignore.read_text()
        assert lint_code == 1
        assert lint_calls == []
        assert github.calls[0] == "ls-remote"
        assert text.startswith(f"# {HEADER}\n\n{TEMPLATES_START}{SHA_2}\n")
        assert text.endswith(f"{REPO_BLOCK}{section.text}")

    def test_section_in_a_headerless_hand_file_is_not_the_cache(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            section = read_section(gitignore.read_text())
            assert section is not None
            (project / "bake.lock").unlink()
            gitignore.write_text(section.text)
            github.calls.clear()
            github.sha = SHA_2
            ManagedSpace().managed_content_sync(force=True)

        text = gitignore.read_text()
        assert github.calls[0] == "ls-remote"
        assert text.startswith(f"# {HEADER}\n\n{TEMPLATES_START}{SHA_2}\n")
        assert text.endswith(f"\n\n{SPACE_LINES}\n{REPO_BLOCK}")

    def test_template_missing_at_the_section_commit_says_to_refresh(
        self, ctx: Context, capsys: pytest.CaptureFixture, github: FakeGitHub
    ) -> None:
        hint = "run `bake mc sync --refresh`"
        with ctx:
            first_code = _sync_exit_code(UnknownTemplateSpace())
            first_err = " ".join(strip_ansi(capsys.readouterr().err).split())
            ManagedSpace().managed_content_sync()
            capsys.readouterr()
            github.calls.clear()
            code = _sync_exit_code(UnknownTemplateSpace())
            kept_calls = list(github.calls)
            err = " ".join(strip_ansi(capsys.readouterr().err).split())
            refresh_code = _sync_exit_code(UnknownTemplateSpace(), refresh=True)
            refresh_err = " ".join(strip_ansi(capsys.readouterr().err).split())

        assert (first_code, code, refresh_code) == (2, 2, 2)
        assert kept_calls == ["Cobol@1"]
        assert "gitignore template 'Cobol' is not in github/gitignore" in err
        assert f"it may have been added after commit {SHA_1}; {hint}" in err
        assert hint not in first_err
        assert hint not in refresh_err

    def test_refresh_fetches_main_again_and_moves_the_commit(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        gitignore = project / ".gitignore"
        with ctx:
            ManagedSpace().managed_content_sync()
            github.sha = SHA_2
            ManagedSpace().managed_content_sync(refresh=True)

        text = gitignore.read_text()
        assert f"{TEMPLATES_START}{SHA_2}\n" in text
        assert "# Global/macOS at 2\n" in text
        assert SHA_1 not in text

    def test_refresh_note_names_the_value_that_changed(
        self, ctx: Context, capsys: pytest.CaptureFixture, github: FakeGitHub
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            github.sha = SHA_2
            capsys.readouterr()
            ManagedSpace().managed_content_sync(refresh=True)

        err = " ".join(strip_ansi(capsys.readouterr().err).split())
        assert "bakefile value 'gitignore_stack_section' differs" in err

    @pytest.mark.parametrize(
        ("space", "offline", "message"),
        [
            pytest.param(
                UnknownTemplateSpace,
                False,
                "gitignore template 'Cobol' is not in github/gitignore",
                id="unknown-template",
            ),
            pytest.param(
                ManagedSpace, True, "could not read the latest commit: offline", id="offline"
            ),
        ],
    )
    def test_failed_fetch_exits_2_and_writes_nothing(
        self,
        ctx: Context,
        project: Path,
        capsys: pytest.CaptureFixture,
        github: FakeGitHub,
        space: type[ManagedSpace],
        offline: bool,
        message: str,
    ) -> None:
        (project / ".gitignore").write_bytes(b"/hand\n")
        github.offline = offline
        with ctx:
            code = _sync_exit_code(space())

        assert code == 2
        assert message in " ".join(strip_ansi(capsys.readouterr().err).split())
        assert _snapshot(project) == {".gitignore": b"/hand\n"}

    def test_composition_order_does_not_change_the_file(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        class ListOrderSpace(ManagedSpace):
            def _get_gitignore_templates(self) -> set[str]:
                return {"Node"} | super()._get_gitignore_templates() | {"Node"}

        with ctx:
            AddTemplateSpace().managed_content_sync()
            written = _snapshot(project)
            github.calls.clear()
            ListOrderSpace().managed_content_sync()

        assert github.calls == []
        assert _snapshot(project) == written

    def test_space_without_templates_writes_no_section_and_never_fetches(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        class NoTemplateSpace(ManagedSpace):
            def _get_gitignore_templates(self) -> set[str]:
                return set()

        gitignore = project / ".gitignore"
        with ctx:
            NoTemplateSpace().managed_content_sync()
            NoTemplateSpace().managed_content_sync(refresh=True)
            lint_code = _lint_exit_code(NoTemplateSpace(), ctx)

        assert github.calls == []
        assert lint_code == 0
        assert gitignore.read_text() == f"# {HEADER}\n\n\n{SPACE_LINES}\n{REPO_BLOCK}"

    @pytest.mark.parametrize(
        ("space", "templates"),
        [
            pytest.param(
                BaseSpace,
                {"Global/macOS", "Global/Windows", "Global/VisualStudioCode", "Python"},
                id="managed-content",
            ),
            pytest.param(
                ManagedPythonSpace,
                {"Global/macOS", "Global/Windows", "Global/VisualStudioCode", "Python"},
                id="python",
            ),
            pytest.param(
                ManagedRustSpace,
                {"Global/macOS", "Global/Windows", "Global/VisualStudioCode", "Python", "Rust"},
                id="rust",
            ),
            pytest.param(
                RustAfterManagedSpace,
                {"Global/macOS", "Global/Windows", "Global/VisualStudioCode", "Python", "Rust"},
                id="rust-after-managed-content",
            ),
        ],
    )
    def test_space_default_templates(self, space: type[BaseSpace], templates: set[str]) -> None:
        assert space.__new__(space)._get_gitignore_templates() == templates

    def test_rust_space_adds_the_rust_analyzer_project_file(self) -> None:
        rust = ManagedRustSpace.__new__(ManagedRustSpace)._get_gitignore_lines()
        assert rust - BaseSpace.__new__(BaseSpace)._get_gitignore_lines() == {"rust-project.json"}


class TestUpdate:
    def test_renovate_bump_is_locked_before_upgrades_and_post_update_runs_last_as_a_subprocess(
        self, ctx: Context, project: Path
    ) -> None:
        commands: list[str] = []
        locked_before_first_command: list[dict] = []

        def run(cmd: str, *_, **__) -> None:
            if not commands:
                locked_before_first_command.append(_lock_entry(project, "ci.yml"))
            commands.append(cmd)

        ci = project / "ci.yml"
        with ctx:
            BlocksSpace().managed_content_sync()
            bumped = BLOCKS_V1.replace("version: 1.0", "version: 1.1")
            ci.write_text(bumped)
            with patch.object(ctx, "run", side_effect=PostUpdateProcess(also=run).run):
                BlocksSpace().update(fast=2)

        assert ci.read_text() == bumped
        assert locked_before_first_command[0]["editable"] == {"version": "1.1"}
        assert commands[-1] == f"bake --chdir {shlex.quote(str(project))} post-update -ff"

    def test_post_update_syncs_with_refresh(
        self, ctx: Context, project: Path, github: FakeGitHub
    ) -> None:
        with ctx:
            ManagedSpace().managed_content_sync()
            github.sha = SHA_2
            ManagedSpace().post_update()

        assert f"{TEMPLATES_START}{SHA_2}\n" in (project / ".gitignore").read_text()
