import re
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from bake import command
from bake.bakebook.bakebook import GroupKwargs
from bakelib.managed_content import ManagedContent, ManagedFile, exit_on_error, read_file
from bakelib.utils import Fetch
from bakelib.utils.gitignore import GITHUB, Upstream, render_lines, stack_section

from .space import BaseSpace
from .steps import LintStage, LintStep, LintSteps, SetupDevStage, SetupDevStep, SetupDevSteps

MANAGED_CONTENT_GROUP = "managed-content"
GITIGNORE = ".gitignore"


class ManagedContentSpace(BaseSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            GITIGNORE: ManagedFile(__package__, "gitignore"),
            "oxfmt.config.ts": ManagedFile(__package__, "oxfmt-config.ts"),
            ".pre-commit-config.yaml": self._pre_commit_config(),
        }

    def _get_gitignore_templates(self) -> set[str]:
        # every repo runs bakefile.py, which leaves __pycache__/ behind
        return super()._get_gitignore_templates() | {
            "Global/macOS",
            "Global/Windows",
            "Global/VisualStudioCode",
            "Python",
        }

    def _get_gitignore_upstream(self) -> Upstream:
        return GITHUB

    def _get_gitignore_lines(self) -> set[str]:
        return super()._get_gitignore_lines() | {
            ".env*",
            "*.local.md",
            "*.local.toml",
            ".claude/settings.local.json",
            ".claude/worktrees/",
            ".playwright-mcp/",
            ".scratch",
            "**/.ssh/id_*",
            "**/.ssh/*_id_*",
            "**/.ssh/known_hosts",
        }

    def _get_pre_commit_hooks(self) -> dict[str, str]:
        return {}

    def _pre_commit_config(self) -> ManagedFile:
        config = ManagedFile(__package__, "pre-commit-config.yaml")
        # sorted, so the file does not depend on base order
        for hook_id, text in sorted(self._get_pre_commit_hooks().items()):
            block = "hook_" + re.sub(r"[^a-z0-9_]", "_", hook_id.lower())
            config = config.insert(
                "pre_commit_hooks",
                f"# (editable) {hook_id} hook\n{{% editable {block} %}}\n{text.rstrip()}\n"
                "{% endeditable %}\n",
            )
        return config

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

    def _assembled_managed_files(self) -> dict[str, ManagedFile]:
        return self._get_managed_files()

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        with exit_on_error():
            # a child Space's insert or set_default raises here
            managed_files = self._assembled_managed_files()
            values = self._get_managed_values(fetch)
        return ManagedContent(Path.cwd(), managed_files, values)

    def _run_managed_lock(self, *, rebuild: bool = False) -> None:
        self._managed_content(Fetch.NEVER).lock(dry_run=self.ctx.dry_run, rebuild=rebuild)

    def _run_managed_sync(self, *, dry_run: bool, force: bool, refresh: bool = False) -> None:
        fetch = Fetch.REFRESH if refresh else Fetch.WHEN_NEEDED
        self._managed_content(fetch).sync(dry_run=dry_run, force=force)

    def _get_lint_steps(self) -> LintSteps:
        # before any formatter, so drift is reported against the files as committed
        drift = LintStep(
            self._check_managed_content_drift,
            tier="fast",
            priority=LintStage.PRE_FORMAT,
            parallel=True,
        )
        return super()._get_lint_steps().add({"managed-content-drift": drift})

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        # with the files as they are, before anything changes: it needs no installed tool
        sync = SetupDevStep(
            lambda: self._run_managed_sync(dry_run=self.ctx.dry_run, force=False),
            priority=SetupDevStage.PRE,
        )
        return super()._get_setup_dev_steps().add({"managed-content-sync": sync})

    def _get_update_steps_before_upgrade(self) -> dict[str, Callable[[], object]]:
        return {
            **super()._get_update_steps_before_upgrade(),
            # lock with the outgoing templates, before upgrades replace them
            "managed-content-lock": self._run_managed_lock,
        }

    def _get_update_steps_after_upgrade(self) -> dict[str, Callable[[], object]]:
        return {
            **super()._get_update_steps_after_upgrade(),
            "managed-content-refresh": partial(self._sync_managed_content, refresh=True),
        }

    def _check_managed_content_drift(self) -> None:
        content = self._managed_content(Fetch.NEVER)
        content.lock(dry_run=self.ctx.dry_run)
        content.check()

    def _sync_managed_content(self, *, refresh: bool = False) -> None:
        with self.ctx.step("Syncing managed content"):
            self._run_managed_sync(dry_run=self.ctx.dry_run, force=False, refresh=refresh)

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        group_kwargs = super().get_group_kwargs()
        group_kwargs[MANAGED_CONTENT_GROUP] = GroupKwargs(
            help="Write and check files Spaces manage (alias: mc)", aliases=("mc",)
        )
        return group_kwargs

    @command(name="lock", group_name=MANAGED_CONTENT_GROUP, help="Rebuild bake.lock from the files")
    def managed_content_lock(self) -> None:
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
        self._run_managed_sync(dry_run=dry_run or self.ctx.dry_run, force=force, refresh=refresh)
