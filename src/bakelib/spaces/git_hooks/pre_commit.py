import os
import re
import shlex
from pathlib import Path
from typing import ClassVar

import typer

from bake import Skip, console
from bake.ui.run.result import exit_code
from bake.utils.settings import bake_settings
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import (
    LINT_GIT_HOOK,
    BaseSpace,
    CiStep,
    GitHook,
    GitStage,
    LintStep,
    LintSteps,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)

PRE_COMMIT_CONFIG = ".pre-commit-config.yaml"
CACHE_KEY = "${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}"
# the key line would pass the line limit written out
CACHE_PRE_COMMIT = """\
- name: cache-pre-commit
  env:
      CACHE_KEY_PREFIX: pre-commit-${{ github.workflow }}-${{ github.job }}-${{ runner.os }}
      CACHE_KEY_DEPS: ${{ hashFiles('.pre-commit-config.yaml') }}
  uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
  with:
      path: ~/.cache/pre-commit
      key: <key>-${{ github.run_id }}-${{ github.run_attempt }}
      restore-keys: |
          <key>-${{ github.run_id }}-
          <key>-
          ${{ env.CACHE_KEY_PREFIX }}-
""".replace("<key>", CACHE_KEY)


def _hook_text(hook_id: str, hook: GitHook) -> str:
    block = re.sub(r"[^a-z0-9]+", "_", hook_id.lower()) + "_options"
    return (
        f"- id: {hook_id}\n"
        f"  name: {hook_id}\n"
        f"  entry: {hook.command}\n"
        "  language: system\n"
        "  pass_filenames: false\n"
        f"  stages: [{', '.join(hook.stages)}]\n"
        f"{{% editable {block} %}}\n"
        "{% endeditable %}\n"
    )


def _skipped_by_the_user() -> list[str]:
    hook_ids = (hook_id.strip() for hook_id in os.environ.get("SKIP", "").split(","))
    return [hook_id for hook_id in hook_ids if hook_id]


class PreCommitSpace(BaseSpace):
    hook_tool: ClassVar[str | None] = "pre-commit"
    repo_root_only: ClassVar[bool] = True

    def _get_ci_steps(self) -> dict[str, CiStep]:
        cache = CiStep("after_install", CACHE_PRE_COMMIT, frozenset({"lint"}))
        return {**super()._get_ci_steps(), "cache-pre-commit": cache}

    def _get_mise_tools(self) -> set[str]:
        return {*super()._get_mise_tools(), "pipx:pre-commit"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        return {**super()._get_required_cli_tools(), "pre-commit": None}

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {**super()._get_managed_files(), PRE_COMMIT_CONFIG: self._pre_commit_config()}

    def _pre_commit_config(self) -> ManagedFile:
        config = ManagedFile(__package__, "pre-commit-config.yaml")
        # sorted, so the file does not depend on base order
        for hook_id, hook in sorted(self._get_git_hooks().items()):
            config = config.insert("pre_commit_hooks", _hook_text(hook_id, hook))
        return config

    def _git_stages(self) -> list[GitStage]:
        return sorted({stage for hook in self._get_git_hooks().values() for stage in hook.stages})

    def _config_hook_types(self) -> set[str]:
        # pre-3.15-lazy
        import yaml

        try:
            config = yaml.safe_load(Path(PRE_COMMIT_CONFIG).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            return set()
        hook_types = config.get("default_install_hook_types") if isinstance(config, dict) else None
        if not isinstance(hook_types, list):
            return set()
        return {hook_type for hook_type in hook_types if isinstance(hook_type, str)}

    def _hook_types(self) -> list[str]:
        # --hook-type makes pre-commit ignore the config's default_install_hook_types
        return sorted({*self._git_stages(), *self._config_hook_types()})

    def _install_hook_scripts(self) -> None:
        hook_types = " ".join(f"--hook-type {stage}" for stage in self._hook_types())
        self.ctx.run(f"pre-commit install {hook_types}")

    def _run_hooks(self) -> Skip | None:
        if bake_settings.pre_commit:
            return Skip("already inside a pre-commit hook")
        # the lint hook runs `bake lint`, which is already running
        skip = ",".join(dict.fromkeys([*_skipped_by_the_user(), LINT_GIT_HOOK]))
        command = "pre-commit run --all-files"
        ran = self.ctx.run(
            command,
            check=False,
            # third-party hooks do not inherit the token
            env={"SKIP": skip, "GITHUB_TOKEN": None},
            echo_cmd=f"SKIP={shlex.quote(skip)} {command}",
        )
        if ran.returncode != 0:
            console.error(
                "If files changed, run the same command again. "
                "Fix by hand what the hooks could not fix."
            )
            raise typer.Exit(exit_code(ran.returncode))
        return None

    def _get_lint_steps(self, **options: object) -> LintSteps:
        hooks = LintStep(
            self._run_hooks,
            at="format",
            tier="slow",
            help="Run the git hooks on all files",
        )
        return super()._get_lint_steps(**options).add({"pre-commit": hooks})

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        steps = super()._get_setup_dev_steps(**options)
        if not self._hook_types():
            return steps
        return steps.add(
            {
                "pre-commit-install": SetupDevStep(
                    self._install_hook_scripts, at="project", parallel=True
                )
            }
        )

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        autoupdate = UpdateStep(
            lambda: self.ctx.run("pre-commit autoupdate"), at="project", parallel=True
        )
        return super()._get_update_steps(**options).add({"pre-commit-autoupdate": autoupdate})
