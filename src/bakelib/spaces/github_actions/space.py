import shlex
from datetime import date
from pathlib import Path
from typing import ClassVar, Literal

import typer

from bake import Context, console
from bakelib.bakebooks.misc import CiVars
from bakelib.spaces.base import (
    PROJECT_PHASE,
    BaseSpace,
    LintStep,
    LintSteps,
    Migration,
    UpdateStep,
    UpdateSteps,
)
from bakelib.utils._mise import add_missing_mise_tools, local_mise_tools

from .action_pins import bump_action_pins

ACTIONS_UP_MIN_AGE_DAYS = 3
JACTIONLINT_MISE_TOOLS = frozenset({"jactionlint", "shellcheck"})


class RemoveActionlint(Migration):
    expires = date(2027, 2, 25)
    description = "Replace actionlint with jactionlint and shellcheck in the project's mise config"

    def check(self, ctx: Context) -> bool:
        return "actionlint" in local_mise_tools(ctx)

    def apply(self, ctx: Context) -> None:
        ctx.run("mise unuse actionlint")
        add_missing_mise_tools(ctx, JACTIONLINT_MISE_TOOLS)


class GitHubActionsSpace(BaseSpace, CiVars):
    _kept_steps: ClassVar[str] = "jactionlint and pin bumps"
    # every bakelib workflow template passes pedantic; None lets .github/jactionlint.yaml decide
    jactionlint_profile: ClassVar[Literal["correctness", "default", "pedantic"] | None] = "pedantic"

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | JACTIONLINT_MISE_TOOLS | {"npm:actions-up"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["jactionlint"] = None
        tools["actions-up"] = None
        # jactionlint skips run: scripts without shellcheck, unlike CI runners
        tools["shellcheck"] = None
        return tools

    def _get_migrations(self) -> dict[str, Migration]:
        return {**super()._get_migrations(), "remove-actionlint": RemoveActionlint()}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "jactionlint": LintStep(
                        self._jactionlint, tier="fast", at="check", parallel=True
                    ),
                    "jactionlint-online": LintStep(
                        lambda: self._jactionlint("--online"), at="check", parallel=True
                    ),
                }
            )
        )

    def _jactionlint(self, *flags: str) -> None:
        # --profile overrides the config file's profile, so pass it only when set
        profile = ["--profile", self.jactionlint_profile] if self.jactionlint_profile else []
        self.ctx.run(" ".join(["jactionlint", *profile, *flags]))

    def _actions_up(self):
        # Separate method for overriding - subclasses can customize the command
        self.ctx.run(f"actions-up --yes --min-age {ACTIONS_UP_MIN_AGE_DAYS}")

    def _get_action_pin_sources(self) -> list[Path]:
        return []

    def _require_own_pin_sources(self, sources: list[Path]) -> None:
        # a bump rewrites the source, which must not happen to a library this repo only installs
        project = Path.cwd().resolve()
        for source in sources:
            resolved = source.resolve()
            if not resolved.is_relative_to(project):
                reason = f"is outside the project ({project})"
            elif "site-packages" in resolved.parts:
                reason = "is in an installed package"
            else:
                continue
            console.error(
                f"action pin source {source} {reason}, so `bake update` will not rewrite it; "
                f"list a source in the bakebook of the repo that holds it",
                markup=False,
            )
            raise typer.Exit(1)

    def _bump_action_pin_sources(self) -> list[Path]:
        sources = self._get_action_pin_sources()
        if not sources:
            return []
        self._require_own_pin_sources(sources)
        if self.ctx.dry_run:
            listed = ", ".join(str(path) for path in sources)
            console.info(f"Would bump action pins in {listed} (dry run)")
            return []
        # through the context, so the step's row holds the output
        changed = bump_action_pins(
            sources,
            min_age_days=ACTIONS_UP_MIN_AGE_DAYS,
            run=lambda command: self.ctx.run(shlex.join(command)),
        )
        for path in changed:
            console.success(f"Updated {path}")
        return changed

    def _run_action_pin_sources_step(self) -> None:
        self._bump_action_pin_sources()

    def _run_actions_up_step(self) -> None:
        self._actions_up()
        if self._runs_managed_content_steps():
            # the refresh locked the pins it wrote, so record the bumped ones
            self._run_managed_lock()

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        steps = super()._get_update_steps(**options)
        project = [name for name, step in steps.items() if step.at == PROJECT_PHASE]
        steps.add(
            {
                "action-pin-sources": UpdateStep(
                    self._run_action_pin_sources_step,
                    at="project",
                    help="Bump the action pins in the listed source files",
                ),
                # after managed-content-refresh, which cannot read a file edited since the lock
                "actions-up": UpdateStep(self._run_actions_up_step, at="post"),
            }
        )
        # sources first, so the rendered pins land on the new defaults
        for name in project:
            steps.extend(name, after="action-pin-sources")
        return steps
