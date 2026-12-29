import warnings
from pathlib import Path
from typing import Annotated, Any, ClassVar, NamedTuple, Protocol

import typer
from pydantic import PrivateAttr

from bake import command, console
from bake.bakebook.bakebook import GroupKwargs
from bake.steps.steps import StepT
from bakelib.managed_content import (
    BAKEBOOK_DIR,
    EXIT_ERROR,
    ManagedContent,
    ManagedFile,
    exit_on_error,
    read_file,
)
from bakelib.utils import Fetch
from bakelib.utils.gitignore import GITHUB, Upstream, render_lines, stack_section
from bakelib.utils.repo_root import find_git_root, is_non_root_bakebook_dir

from ._shipped_migrations import MigratePrettierConfig, RemoveReplacedFormatterConfig
from ._tools import _ToolsSpace
from .migration import Migration
from .steps import (
    LintStep,
    LintSteps,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)

MANAGED_CONTENT_GROUP = "managed-content"
GITIGNORE = ".gitignore"
WORKTREE_INCLUDE = ".worktreeinclude"
SWITCH = "bake_manage_content"
TURN_ON_MANAGED_CONTENT = f"set `{SWITCH} = True` on your bakebook class in bakefile.py"

# v0.0.94 bakefiles annotate it (`bake_manage_content: bool = True`); it still reads as the switch
warnings.filterwarnings(
    "ignore", message=rf'Field name "{SWITCH}" in ".*" shadows an attribute in parent'
)


class ManagedSyncStep(Protocol):
    def __call__(self, *, dry_run: bool, force: bool) -> None: ...


class _PlacedFiles(NamedTuple):
    here: dict[str, ManagedFile]
    left_to_root: frozenset[str]


class _ManagedContentSpace(_ToolsSpace):
    # a ClassVar, not a field, so no environment variable or settings source can set it
    bake_manage_content: ClassVar[bool] = False
    _managed_content_refreshed: bool = PrivateAttr(default=False)  # NOSONAR

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        if (field := cls.model_fields.get(SWITCH)) is not None:
            # the class default, never a value a settings source passes to the field
            type.__setattr__(cls, SWITCH, bool(field.default))

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            GITIGNORE: ManagedFile(__package__, "gitignore"),
            WORKTREE_INCLUDE: ManagedFile(__package__, "worktreeinclude"),
            "oxfmt.config.ts": ManagedFile(__package__, "oxfmt-config.ts"),
        }

    def _get_gitignore_templates(self) -> set[str]:
        # every repo runs bakefile.py, which leaves __pycache__/ behind
        return {
            "Global/macOS",
            "Global/Windows",
            "Global/VisualStudioCode",
            "Python",
        }

    def _get_gitignore_upstream(self) -> Upstream:
        return GITHUB

    def _get_gitignore_lines(self) -> set[str]:
        return {
            ".env*",
            "*.local.md",
            "*.local.toml",
            ".claude/settings.local.json",
            ".claude/worktrees/",
            ".playwright-mcp/",
            ".scratch",
            ".worktrees/",
            "**/.ssh/id_*",
            "**/.ssh/*_id_*",
            "**/.ssh/known_hosts",
        }

    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        gitignore = self._managed_files_here().get(GITIGNORE)
        if gitignore is None or gitignore.detached:
            # nothing renders the section, so it must not fetch
            fetch = Fetch.NEVER
        return {
            "gitignore_stack_section": stack_section(
                read_file(Path.cwd(), GITIGNORE),
                self._get_gitignore_templates(),
                fetch,
                self._get_gitignore_upstream(),
            ),
            "gitignore_lines_section": render_lines(self._get_gitignore_lines()),
            "local_files_section": render_lines(self._get_local_files()),
        }

    def _assembled_managed_files(self) -> dict[str, ManagedFile]:
        return self._get_managed_files()

    def _managed_files_here(self) -> dict[str, ManagedFile]:
        return self._placed_managed_files().here

    def _placed_managed_files(self) -> _PlacedFiles:
        with exit_on_error():
            # a child Space's insert or set_default raises here
            managed_files = self._assembled_managed_files()
        if not _in_non_root_bakebook():
            return _PlacedFiles(managed_files, left_to_root=frozenset())
        here = {
            path: managed_file
            for path, managed_file in managed_files.items()
            if managed_file.location == BAKEBOOK_DIR
        }
        return _PlacedFiles(here, left_to_root=frozenset(managed_files) - frozenset(here))

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        placed = self._placed_managed_files()
        with exit_on_error():
            values = self._get_managed_values(fetch)
        # an older bake may have locked repo-level files here; they are not this bakebook's
        return ManagedContent(Path.cwd(), placed.here, values, untouched=placed.left_to_root)

    def _run_managed_lock(self, *, rebuild: bool = False) -> None:
        self._managed_content(Fetch.NEVER).lock(dry_run=self.ctx.dry_run, rebuild=rebuild)

    def _run_managed_sync(self, *, dry_run: bool, force: bool, refresh: bool = False) -> None:
        fetch = Fetch.REFRESH if refresh else Fetch.WHEN_NEEDED
        self._managed_content(fetch).sync(dry_run=dry_run, force=force)
        for step in self._get_managed_sync_steps().values():
            step(dry_run=dry_run, force=force)

    def _run_managed_refresh(self) -> None:
        self._run_managed_sync(dry_run=self.ctx.dry_run, force=False, refresh=True)
        self._managed_content_refreshed = True

    def _get_managed_sync_steps(self) -> dict[str, ManagedSyncStep]:
        return {}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        # before any formatter, to see the files as committed; alone, as it rewrites bake.lock
        drift = LintStep(
            self._check_managed_content_drift,
            tier="fast",
            at="pre-format",
            help="Fail when a managed file differs from bake's text",
        )
        return (
            super()
            ._get_lint_steps(**options)
            .add(self._if_managed({"managed-content-drift": drift}))
        )

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        # with the files as they are, before anything changes: it needs no installed tool
        sync = SetupDevStep(
            lambda: self._run_managed_sync(dry_run=self.ctx.dry_run, force=False),
            at="pre",
            help="Write the managed files from their templates",
        )
        return (
            super()
            ._get_setup_dev_steps(**options)
            .add(self._if_managed({"managed-content-sync": sync}))
        )

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        # lock with the outgoing templates, before upgrades replace them
        lock = UpdateStep(
            self._run_managed_lock, at="pre", help="Lock the managed files to the current templates"
        )
        refresh = UpdateStep(
            self._run_managed_refresh,
            at="post",
            help="Fetch new templates and rewrite the managed files",
        )
        steps = (
            super()
            ._get_update_steps(**options)
            .add(
                self._if_managed({"managed-content-lock": lock, "managed-content-refresh": refresh})
            )
        )
        if "managed-content-refresh" in steps and "release-age" in steps:
            # a failed re-lock then leaves no file on the outgoing templates
            steps.extend("release-age", after="managed-content-refresh")
        return steps

    def _check_managed_content_drift(self) -> None:
        content = self._managed_content(Fetch.NEVER)
        content.lock(dry_run=self.ctx.dry_run)
        content.check()

    def _get_migrations(self) -> dict[str, Migration]:
        files = self._managed_files_here() if self.bake_manage_content else {}
        detached = frozenset(path for path, managed_file in files.items() if managed_file.detached)
        paths = {"managed_paths": frozenset(files) - detached, "detached_paths": detached}
        return {
            **super()._get_migrations(),
            "remove-replaced-formatter-config": RemoveReplacedFormatterConfig(
                manages_content=self.bake_manage_content, **paths
            ),
            "migrate-prettier-config": MigratePrettierConfig(
                manages_content=self.bake_manage_content, **paths
            ),
        }

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        group_kwargs = super().get_group_kwargs()
        group_kwargs[MANAGED_CONTENT_GROUP] = GroupKwargs(
            help="Write and check files Spaces manage (alias: mc)",
            aliases=("mc",),
            hidden=not self.bake_manage_content,
        )
        return group_kwargs

    def _if_managed(self, steps: dict[str, StepT]) -> dict[str, StepT]:
        return steps if self._runs_managed_content_steps() else {}

    def _runs_managed_content_steps(self) -> bool:
        if not self.bake_manage_content:
            return False
        # at the repo root every file belongs, so steps are planned without assembling the files
        return not _in_non_root_bakebook() or bool(self._managed_files_here())

    def _announce_stepped_command(self) -> None:
        super()._announce_stepped_command()
        if not self.bake_manage_content or not _in_non_root_bakebook():
            return
        if not self._placed_managed_files().left_to_root:
            return
        console.info(
            "repo-level managed content is left to the root bakebook at "
            f"{find_git_root(Path.cwd())}",
            markup=False,
        )

    def _require_managed_content(self) -> None:
        if self.bake_manage_content:
            return
        console.error(f"managed content is off: {TURN_ON_MANAGED_CONTENT}")
        raise typer.Exit(EXIT_ERROR)

    @command(name="lock", group_name=MANAGED_CONTENT_GROUP, help="Rebuild bake.lock from the files")
    def managed_content_lock(self) -> None:
        self._require_managed_content()
        self._run_managed_lock(rebuild=True)

    @command(
        name="view",
        group_name=MANAGED_CONTENT_GROUP,
        help=(
            "Show a managed file with its editable blocks marked; "
            "with no path, list the managed files"
        ),
    )
    def managed_content_view(
        self,
        path: Annotated[
            str | None,
            typer.Argument(help="A managed file; without it, every managed file is listed"),
        ] = None,
    ) -> None:
        self._require_managed_content()
        self._managed_content(Fetch.NEVER).view(path)

    @command(name="sync", group_name=MANAGED_CONTENT_GROUP, help="Write managed files")
    def managed_content_sync(
        self,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Show what would change, write nothing")
        ] = False,
        force: Annotated[
            bool,
            typer.Option(
                "--force",
                help="Overwrite files that do not match their template, "
                "keeping only block edits that bake.lock holds or proves",
            ),
        ] = False,
        refresh: Annotated[
            bool,
            typer.Option(
                "--refresh",
                help="Fetch values that come from the network again, from their latest upstream",
            ),
        ] = False,
    ) -> None:
        self._require_managed_content()
        self._run_managed_sync(dry_run=dry_run or self.ctx.dry_run, force=force, refresh=refresh)


def _in_non_root_bakebook() -> bool:
    # bake runs from the bakefile.py directory
    return is_non_root_bakebook_dir(Path.cwd())
