import re
import shlex
from datetime import date
from pathlib import Path
from typing import ClassVar, Literal

import typer

from bake import Context, console
from bake.utils.settings import bake_settings
from bakelib.bakebooks.misc import CiVars
from bakelib.managed_content.engine import read_lock
from bakelib.spaces.base import (
    PROJECT_PHASE,
    BaseSpace,
    LintStep,
    LintSteps,
    Migration,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.ci_context import CiContext
from bakelib.utils._mise import add_missing_mise_tools, mise_file_listing, remove_mise_tool

from .action_pins import bump_action_pins
from .ci_context import GitHubActionsContext

ACTIONS_UP_MIN_AGE_DAYS = 3
ARBITRE_MISE_TOOLS = frozenset({"arbitre", "shellcheck"})
# arbitre is jactionlint renamed; jactionlint replaced actionlint
REPLACED_MISE_TOOLS = ("actionlint", "jactionlint")
GITHUB = Path(".github")
# what an old config keeps is the repo's call, so the Migration only asks for its rename
OLD_CONFIGS = (GITHUB / "jactionlint.yaml", GITHUB / "jactionlint.yml")
OLD_BASELINE = GITHUB / "jactionlint-baseline.json"
BASELINE = GITHUB / "arbitre-baseline.json"
REWRITES = (
    (re.compile(r"#(\s*)jactionlint(\s+ignore=)"), r"#\1arbitre\2"),
    (
        re.compile(r"jdx/jactionlint/main/schema/jactionlint-config\.json"),
        "jdx/arbitre/main/schema/arbitre-config.json",
    ),
)


def _read(path: Path) -> str:
    # bytes keep a CRLF file's line endings on the way back out
    return path.read_bytes().decode("utf-8")


def _rewritten(text: str) -> str:
    for pattern, replacement in REWRITES:
        text = pattern.sub(replacement, text)
    return text


def _files_to_rewrite() -> list[Path]:
    if not GITHUB.is_dir():
        return []
    # an edit would break the lock's hash, and the refresh re-renders these with the new names
    managed = {Path(path) for path in read_lock(Path.cwd())}
    return [
        path
        for path in sorted(GITHUB.rglob("*"))
        if path.suffix in (".yml", ".yaml")
        and path not in managed
        and path not in OLD_CONFIGS
        and path.is_file()
        and _rewritten(text := _read(path)) != text
    ]


def _baseline_to_rename() -> bool:
    # arbitre no longer reads the old baseline, so the findings it hid come back until it moves
    return OLD_BASELINE.is_file() and not BASELINE.exists()


class MoveToArbitre(Migration):
    expires = date(2027, 3, 19)
    description = (
        "Replace actionlint and jactionlint with arbitre and shellcheck in the project's mise "
        "config, rename jactionlint's baseline, schema URL and ignore comments, and stop until "
        "the repo renames its jactionlint config; a Space's jactionlint_profile is now "
        "arbitre_profile"
    )

    def check(self, ctx: Context) -> bool:
        if any(mise_file_listing(ctx, tool) for tool in REPLACED_MISE_TOOLS):
            return True
        old_configs = [config for config in OLD_CONFIGS if config.is_file()]
        return bool(old_configs or _baseline_to_rename() or _files_to_rewrite())

    def apply(self, ctx: Context) -> None:
        for tool in REPLACED_MISE_TOOLS:
            edited: set[Path] = set()
            # mise names one file at a time; a dry run keeps naming the first
            while (config := mise_file_listing(ctx, tool)) and config not in edited:
                remove_mise_tool(ctx, tool, config)
                edited.add(config)
        add_missing_mise_tools(ctx, ARBITRE_MISE_TOOLS)
        if _baseline_to_rename():
            console.cmd(f"mv {OLD_BASELINE} {BASELINE}")
            if not ctx.dry_run:
                OLD_BASELINE.rename(BASELINE)
        elif OLD_BASELINE.is_file():
            console.warning(
                f"Kept {OLD_BASELINE}: {BASELINE} exists, so merge them by hand", markup=False
            )
        for path in _files_to_rewrite():
            console.info(f"Moving jactionlint names to arbitre's in {path}", markup=False)
            if not ctx.dry_run:
                path.write_bytes(_rewritten(_read(path)).encode("utf-8"))
        if old_configs := [str(config) for config in OLD_CONFIGS if config.is_file()]:
            raise RuntimeError(
                f"rename {' and '.join(old_configs)} to {GITHUB / 'arbitre.yaml'} and decide "
                "what it keeps: arbitre reads the old name only until v4"
            )


class GitHubActionsSpace(BaseSpace, CiVars):
    _kept_steps: ClassVar[str] = "arbitre and pin bumps"
    # every bakelib workflow template passes pedantic; None lets .github/arbitre.yaml decide
    arbitre_profile: ClassVar[Literal["correctness", "default", "pedantic"] | None] = "pedantic"
    arbitre_online_strict: ClassVar[bool] = True

    def _get_ci_context(self) -> CiContext:
        return GitHubActionsContext() if bake_settings.github_actions else super()._get_ci_context()

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | ARBITRE_MISE_TOOLS | {"npm:actions-up"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["arbitre"] = None
        tools["actions-up"] = None
        # arbitre skips run: scripts without shellcheck, unlike CI runners
        tools["shellcheck"] = None
        return tools

    def _get_migrations(self) -> dict[str, Migration]:
        return {**super()._get_migrations(), "move-to-arbitre": MoveToArbitre()}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "arbitre": LintStep(self._arbitre, tier="fast", at="check", parallel=True),
                    "arbitre-online": LintStep(self._arbitre_online, at="check", parallel=True),
                }
            )
        )

    def _arbitre(self, *flags: str) -> None:
        # --profile overrides the config file's profile, so pass it only when set
        profile = ["--profile", self.arbitre_profile] if self.arbitre_profile else []
        self.ctx.run(" ".join(["arbitre", *profile, *flags]))

    def _arbitre_online(self) -> None:
        strict = bake_settings.ci and self.arbitre_online_strict
        self._arbitre("--online=strict" if strict else "--online")

    def _action_min_age_days(self) -> int:
        return ACTIONS_UP_MIN_AGE_DAYS if self.release_age_days is None else self.release_age_days

    def _actions_up(self):
        # Separate method for overriding - subclasses can customize the command
        self.ctx.run(f"actions-up --yes --min-age {self._action_min_age_days()}")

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
            min_age_days=self._action_min_age_days(),
            run=lambda command: self.ctx.run(shlex.join(command)),
        )
        for path in changed:
            console.success(f"Updated {path}")
        return changed

    def _run_action_pin_sources_step(self) -> None:
        self._bump_action_pin_sources()

    def _run_actions_up_step(self) -> None:
        self._actions_up()
        if self._managed_content_refreshed:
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
                "actions-up": UpdateStep(self._run_actions_up_step, at="post"),
            }
        )
        if "release-age" in steps:
            # mise's shims refuse actions-up once the config has [settings] and no trust
            steps.extend("release-age", after="actions-up")
        # sources first, so the rendered pins land on the new defaults
        for name in project:
            steps.extend(name, after="action-pin-sources")
        return steps
