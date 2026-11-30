import logging
import os
from collections.abc import Mapping
from pathlib import Path
from textwrap import dedent
from typing import Annotated, ClassVar

import typer
import zerv

from bake import (
    DEFAULT_BAKE_LOG,
    DEFAULT_BAKE_LOG_PRETTY,
    CliTask,
    ParallelCliTaskRunner,
    command,
    console,
    spawn_env,
)
from bakelib import (
    FnoxSpace,
    MintlifySpace,
    PythonLibSpace,
    RenovateSpace,
    SecurityGitHubActionsSpace,
    ZervFlowGitHubActionsSpace,
    params,
)
from bakelib.managed_content import ManagedFile
from bakelib.spaces.github_actions import (
    ZERV_CD_VERSIONING,
    ZERV_CHECK_DEPLOY_LABEL,
    ZERV_CI_VERSIONING,
    ZervFlowJob,
    ZervFlowJobs,
    ZervFlowWorkflow,
)
from bakelib.spaces.github_actions.space import ACTIONS_UP_MIN_AGE_DAYS
from scripts.locked_pins import (
    PYPROJECT_PATH,
    UV_LOCK_PATH,
    guard_invariants,
    locked_pin_specs,
    parse_lock_versions,
    relax_locked_pins,
    rewrite_locked_pins,
)
from scripts.template_pins import bump_template_pins

logger = logging.getLogger(__name__)

WORKFLOWS_PACKAGE = "bakelib.spaces.github_actions"
TEST_JOB = """\
uses: $/.github/workflows/test.yml
# repository secrets; to use an environment, edit this job and drop the ignore
# jactionlint ignore=secrets-outside-env
secrets:
    SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
    CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}
"""
PRE_COMMIT_JOB = "uses: $/.github/workflows/pre-commit.yml\n"
PUBLISH_PYPI_JOB = """\
needs: zerv-versioning
uses: $/.github/workflows/publish.yml
with:
    version: ${{ fromJson(needs.zerv-versioning.outputs.versions).pep440 }}
    registry: pypi
# repository secrets; to use an environment, edit this job and drop the ignore
# jactionlint ignore=secrets-outside-env
secrets:
    PYPI_API_TOKEN: ${{ secrets.PYPI_API_TOKEN }}
"""
CHECKS = [ZervFlowJob("test", TEST_JOB), ZervFlowJob("pre-commit", PRE_COMMIT_JOB)]
ZERV_FLOW = ZervFlowJobs(
    ci=ZervFlowWorkflow(
        versioning=ZERV_CI_VERSIONING,
        test_and_lint=CHECKS,
        # ci's hand-written test-PyPI job needs this gate
        deploy=[ZERV_CHECK_DEPLOY_LABEL],
    ),
    cd=ZervFlowWorkflow(
        versioning=ZERV_CD_VERSIONING,
        test_and_lint=CHECKS,
        deploy=[ZervFlowJob("publish-pypi", PUBLISH_PYPI_JOB)],
    ),
    workflows={
        f".github/workflows/{name}": ManagedFile(WORKFLOWS_PACKAGE, name)
        for name in ("test.yml", "pre-commit.yml", "publish.yml")
    },
)


class MyBakebook(
    ZervFlowGitHubActionsSpace,
    SecurityGitHubActionsSpace,
    RenovateSpace,
    PythonLibSpace,
    FnoxSpace,
    MintlifySpace,
):
    bake_manage_content: bool = True
    bake_log: str = DEFAULT_BAKE_LOG
    bake_log_verbosity: params.BakeLogVerbosityField = 3
    bake_log_pretty: bool = DEFAULT_BAKE_LOG_PRETTY
    zerv_flow = ZERV_FLOW

    #: Chicken-and-egg credentials for fnox's own providers (see FnoxSpace).
    fnox_bootstrap_secrets: ClassVar[Mapping[str, str]] = {
        "FNOX_BWS_ACCESS_TOKEN": "Bitwarden access token",
    }

    def test(self, durations: params.DurationsOption = None) -> None:
        self._test(tests_paths="tests/unit/", parallel=True, durations=durations)

    def _get_mise_tools(self) -> set[str]:
        mise_tools = super()._get_mise_tools()
        mise_tools.remove("pipx:bakefile[extras=locked]")
        return mise_tools

    def _update_project(self) -> None:
        super()._update_project()
        self._update_locked_pins()
        self._update_template_actions()
        self._update_examples()

    def _update_template_actions(self) -> None:
        if self.ctx.dry_run:
            console.info("Would bump action pins in templates under src/ (dry run)")
            return
        templates = sorted(
            path for path in Path("src").rglob("*") if path.suffix in {".yml", ".py"}
        )
        changed = bump_template_pins(templates, min_age_days=ACTIONS_UP_MIN_AGE_DAYS)
        for path in changed:
            console.success(f"Updated {path}")
        if not changed:
            return
        self.ctx.run(
            "uv run pytest tests/unit/bakelib/managed_content/test_templates.py",
            env={**os.environ, "BAKE_UPDATE_EXPECTED": "1"},
        )

    def _update_locked_pins(self) -> None:
        original_text = PYPROJECT_PATH.read_text()
        relaxed_text, relaxed = relax_locked_pins(original_text)
        if relaxed:
            console.info(f"Relaxed {len(relaxed)} [locked] pins to base floors")
        if relaxed and not self.ctx.dry_run:
            PYPROJECT_PATH.write_text(relaxed_text)

        self.ctx.run("uv lock --upgrade")

        lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
        new_text, _changes = rewrite_locked_pins(lock_map, PYPROJECT_PATH.read_text())
        before = locked_pin_specs(original_text)
        after = locked_pin_specs(new_text)
        for name in sorted(after):
            if before.get(name) != after[name]:
                console.info(f"[locked] {name}: {before.get(name)} -> {after[name]}")
        if new_text == PYPROJECT_PATH.read_text():
            return
        if self.ctx.dry_run:
            console.info(f"Would update {PYPROJECT_PATH} (dry run)")
            return
        PYPROJECT_PATH.write_text(new_text)
        console.success(f"Updated {PYPROJECT_PATH}")
        # uv.lock recorded the relaxed floors; re-lock so it records the exact pins
        self.ctx.run("uv lock")

    def _lint_slow(self) -> None:
        super()._lint_slow()
        self._guard_locked_pins()

    def _guard_locked_pins(self) -> None:
        lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
        violations = guard_invariants(lock_map, PYPROJECT_PATH.read_text())
        if not violations:
            console.success("[locked] pins consistent with base floors and uv.lock")
            return
        for violation in violations:
            console.error(violation)
        raise typer.Exit(1)

    def _example_tasks(self, bake_command: str) -> list[CliTask]:
        examples_dir = Path("examples")
        if not examples_dir.exists():
            return []
        return [
            CliTask(
                name=example_dir.name,
                command=["bake", *bake_command.split()],
                cwd=example_dir,
                env=spawn_env(example_dir, prepend_venv=True),
                echo=True,
            )
            for example_dir in sorted(examples_dir.iterdir())
            if example_dir.is_dir()
        ]

    def _update_examples(self) -> None:
        ParallelCliTaskRunner(
            self._example_tasks("update -ff"),
            dry_run=self.ctx.dry_run,
            show_count=True,
            show_summary=False,
        ).run()

    @command()
    def uvx_install_bake_local(
        self,
        editable: Annotated[
            bool, typer.Option("--editable", "-e", help="Install in editable mode")
        ] = False,
    ):
        new_version = zerv.flow(schema="standard-base-prerelease-post-dev", output_format="pep440")
        with self._version_bump_context(new_version):
            editable_flag = "-e " if editable else ""
            self.ctx.run(f"uv tool install {editable_flag}.[lib] --reinstall --force")


bakebook = MyBakebook()


@bakebook.command()
def uvx_install_bake():
    bakebook.ctx.run("uv tool install 'bakefile[lib]' --reinstall")


@bakebook.command()
def uvx_install_bake_test():
    bakebook.ctx.run(
        dedent("""\
        uv tool install 'bakefile[lib]' \\
            --index-url https://test.pypi.org/simple/ \\
            --extra-index-url https://pypi.org/simple \\
            --prerelease allow \\
            --reinstall \\
            --index-strategy unsafe-best-match
    """)
    )
