import os
from pathlib import Path
from typing import ClassVar

import typer

from bake import console
from bakelib.managed_content import EXIT_ERROR, ManagedFile
from bakelib.spaces.base import BaseSpace

AGENTS_MD = "AGENTS.md"
CLAUDE_MD = ".claude/CLAUDE.md"
# relative, so the link survives moving or cloning the repo
CLAUDE_MD_TARGET = os.path.join("..", AGENTS_MD)


class LocalMarkdownTrackerFactory(BaseSpace):
    factory_slot: ClassVar[str] = "tracker"

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            AGENTS_MD: ManagedFile(__package__, "local-markdown-agents.md"),
            "docs/agents/domain.md": ManagedFile(__package__, "local-markdown-domain.md"),
            "docs/agents/issue-tracker.md": ManagedFile(
                __package__, "local-markdown-issue-tracker.md"
            ),
            "docs/agents/triage-labels.md": ManagedFile(
                __package__, "local-markdown-triage-labels.md"
            ),
        }

    def _run_managed_sync(self, *, dry_run: bool, force: bool, refresh: bool = False) -> None:
        super()._run_managed_sync(dry_run=dry_run, force=force, refresh=refresh)
        self._link_claude_md(dry_run=dry_run, force=force)

    def _link_claude_md(self, *, dry_run: bool, force: bool) -> None:
        link = Path.cwd() / CLAUDE_MD
        if link.is_symlink() and os.readlink(link) == CLAUDE_MD_TARGET:
            return
        exists = link.is_symlink() or link.exists()
        if exists and not force:
            console.error(
                f"{CLAUDE_MD}: not a link to {AGENTS_MD}; run `bake mc sync --force` to replace "
                f"it with one (git diff shows what is dropped)",
                markup=False,
            )
            raise typer.Exit(EXIT_ERROR)
        if dry_run:
            console.info(f"would link {CLAUDE_MD} to {AGENTS_MD}", markup=False)
            return
        if exists:
            link.unlink()
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(CLAUDE_MD_TARGET)
        console.success(f"{CLAUDE_MD}: linked to {AGENTS_MD}", markup=False)
