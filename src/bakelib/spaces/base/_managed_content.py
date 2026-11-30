from pathlib import Path
from typing import Annotated

import typer

from bake import command, console
from bake.bakebook.bakebook import GroupKwargs
from bakelib.managed_content import (
    EXIT_ERROR,
    ManagedContent,
    ManagedFile,
    exit_on_error,
    read_file,
)
from bakelib.utils import Fetch
from bakelib.utils.gitignore import render_lines, stack_section

from ._pre_commit import _PreCommitSpace

MANAGED_CONTENT_GROUP = "managed-content"
GITIGNORE = ".gitignore"


class _ManagedContentSpace(_PreCommitSpace):
    bake_manage_content: bool = False

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            GITIGNORE: ManagedFile(__package__, "gitignore"),
            "oxfmt.config.ts": ManagedFile(__package__, "oxfmt-config.ts"),
            ".pre-commit-config.yaml": self._pre_commit_config(),
        }

    def _get_read_templates(self) -> list[ManagedFile]:
        return []

    def _get_managed_values(self, fetch: Fetch) -> dict[str, str]:
        gitignore = self._get_managed_files().get(GITIGNORE)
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
        }

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        with exit_on_error():
            # a child Space's insert or set_default raises here
            managed_files = self._get_managed_files()
            values = self._get_managed_values(fetch)
        return ManagedContent(Path.cwd(), managed_files, values)

    def _run_managed_lock(self, *, rebuild: bool = False) -> None:
        self._managed_content(Fetch.NEVER).lock(dry_run=self.ctx.dry_run, rebuild=rebuild)

    def _run_managed_sync(self, *, dry_run: bool, force: bool, refresh: bool = False) -> None:
        fetch = Fetch.REFRESH if refresh else Fetch.WHEN_NEEDED
        self._managed_content(fetch).sync(dry_run=dry_run, force=force)

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        group_kwargs = super().get_group_kwargs()
        group_kwargs[MANAGED_CONTENT_GROUP] = GroupKwargs(
            help="Write and check files Spaces manage (alias: mc)", aliases=("mc",)
        )
        return group_kwargs

    def _require_managed_content(self) -> None:
        if self.bake_manage_content:
            return
        console.error(
            "managed content is off: set `bake_manage_content: bool = True` on your Bakebook "
            "in bakefile.py, or BAKE_MANAGE_CONTENT=true"
        )
        raise typer.Exit(EXIT_ERROR)

    @command(name="lock", group_name=MANAGED_CONTENT_GROUP, help="Rebuild bake.lock from the files")
    def managed_content_lock(self) -> None:
        self._require_managed_content()
        self._run_managed_lock(rebuild=True)

    @command(name="sync", group_name=MANAGED_CONTENT_GROUP, help="Write managed files")
    def managed_content_sync(
        self,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Show what would change, write nothing")
        ] = False,
        force: Annotated[
            bool, typer.Option("--force", help="Overwrite files that do not match their template")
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
