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
    Bakebook,
    CliTask,
    GroupKwargs,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    command,
    console,
)
from bakelib import (
    FnoxSpace,
    LintStep,
    LintSteps,
    ManagedContentSpace,
    MetaBakebook,
    MintlifySpace,
    PythonLibSpace,
    RenovateSpace,
    SecurityGitHubActionsSpace,
    Step,
    Steps,
    UpdateStep,
    UpdateSteps,
    ZervFlowGitHubActionsSpace,
    params,
    run_stepped,
)
from bakelib.spaces.github_actions import (
    ZERV_FLOW_PYTHON_LIB,
    ZervFlowJobs,
)
from scripts.locked_pins import (
    PYPROJECT_PATH,
    UV_LOCK_PATH,
    guard_invariants,
    locked_pin_specs,
    parse_lock_versions,
    relax_locked_pins,
    rewrite_locked_pins,
)

logger = logging.getLogger(__name__)

DEMO = "console-demo"
DEMO_FAILING = (
    "echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2;"
    " echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3"
)
# Shared by every batch scene, so each look is compared on the same entries.
DEMO_PASSING = {
    # quiet: prints nothing, so a streamed sequential run shows it as one result line
    "quiet": "sleep 1",
    "simple": "sleep 0.8; printf '\\033[32mgreen\\033[0m raw output\\n'; sleep 0.4; echo done",
    "python_package": "echo resolving; sleep 1.2; echo built",
    "docs": "sleep 0.6; for i in 1 2 3; do printf '\\rprogress %s/3' $i; sleep 0.3; done; echo",
}
DEMO_WITH_FAILURE = {**DEMO_PASSING, "python_package": DEMO_FAILING}
# long enough to scroll the collapse window
DEMO_LONG = 'for i in $(seq 1 16); do echo "step $i/16: building module_$i"; sleep 0.15; done'
# prints the terminal device, or `not a tty` without one (CI, piped)
DEMO_TTY = "tty || true"
DEMO_LONG_FAILING = (
    'for i in $(seq 1 12); do echo "step $i/16: building module_$i"; sleep 0.15; done;'
    " echo 'error: module_12 failed to compile' >&2; exit 2"
)
DEMO_TIERS = ("fast", "medium", "slow")


def demo_tasks(scripts: dict[str, str]) -> list[CliTask]:
    return [
        CliTask(f"examples/{name.replace('_', '-')}", script) for name, script in scripts.items()
    ]


class ConsoleDemoBakebook(Bakebook):
    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        return {**super().get_group_kwargs(), DEMO: GroupKwargs(help="Play each console look")}

    @command(name="parallel", group_name=DEMO, help="A parallel batch, all entries pass")
    def demo_parallel(self) -> None:
        ParallelCliTaskRunner(demo_tasks(DEMO_PASSING)).run()

    @command(name="parallel-fail", group_name=DEMO, help="A parallel batch, one entry fails")
    def demo_parallel_fail(self) -> None:
        ParallelCliTaskRunner(demo_tasks(DEMO_WITH_FAILURE)).run()

    @command(
        name="parallel-many",
        group_name=DEMO,
        help="A parallel batch with more entries than terminal rows",
    )
    def demo_parallel_many(self) -> None:
        tasks = [
            CliTask(
                f"examples/ex-{i:02d}",
                f"for p in 10 40 70 100; do echo progress $p%; sleep {0.2 + (i % 4) * 0.3}; done",
            )
            for i in range(40)
        ]
        tasks[7] = CliTask(tasks[7].name, "echo resolving; sleep 4; echo built")
        ParallelCliTaskRunner(tasks, max_workers=12).run()

    @command(name="sequential", group_name=DEMO, help="A sequential batch, all entries pass")
    def demo_sequential(self) -> None:
        SequentialCliTaskRunner(demo_tasks(DEMO_PASSING)).run()

    @command(name="sequential-fail", group_name=DEMO, help="A sequential batch, one entry fails")
    def demo_sequential_fail(self) -> None:
        SequentialCliTaskRunner(demo_tasks(DEMO_WITH_FAILURE)).run()

    @command(
        name="sequential-captured",
        group_name=DEMO,
        help="A sequential batch with stream=False, all entries pass",
    )
    def demo_sequential_captured(self) -> None:
        SequentialCliTaskRunner(demo_tasks(DEMO_PASSING), stream=False).run()

    @command(
        name="sequential-captured-fail",
        group_name=DEMO,
        help="A sequential batch with stream=False, one entry fails",
    )
    def demo_sequential_captured_fail(self) -> None:
        SequentialCliTaskRunner(demo_tasks(DEMO_WITH_FAILURE), stream=False).run()

    @command(
        name="sequential-collapse",
        group_name=DEMO,
        help="A sequential batch with collapse=True, all entries pass",
    )
    def demo_sequential_collapse(self) -> None:
        tasks = demo_tasks({**DEMO_PASSING, "long": DEMO_LONG})
        SequentialCliTaskRunner(tasks, collapse=True).run()

    @command(
        name="sequential-collapse-fail",
        group_name=DEMO,
        help="A sequential batch with collapse=True, one entry fails",
    )
    def demo_sequential_collapse_fail(self) -> None:
        tasks = demo_tasks({**DEMO_PASSING, "long": DEMO_LONG_FAILING})
        SequentialCliTaskRunner(tasks, collapse=True).run()

    @command(name="dry-run", group_name=DEMO, help="A parallel batch under --dry-run")
    def demo_dry_run(self) -> None:
        tasks = demo_tasks({"simple": "bake update -ff", "python_package": "bake update -ff"})
        ParallelCliTaskRunner(tasks, dry_run=True).run()

    @command(name="helpers", group_name=DEMO, help="Every console helper, colour on then off")
    def demo_helpers(self) -> None:
        for no_color in (False, True):
            console.echo(f"no_color={no_color}", highlight=False, no_color=no_color)
            console.success("Lint passed", no_color=no_color)
            console.info("Using Python 3.15", no_color=no_color)
            console.info("Using Python 3.15", label="NOTE", no_color=no_color)
            console.warning("lockfile is stale", no_color=no_color)
            console.error("Command failed", no_color=no_color)
            console.prefix("Deployed v1.2", label="DEPLOY", no_color=no_color)
            console.cmd("uv sync", no_color=no_color)
            with console.block("Running tests", no_color=no_color):
                console.echo("tests run here", stderr=True, no_color=no_color)
            console.echo("after the block", stderr=True, no_color=no_color)
            console.line("line", no_color=no_color)
            console.echo("after line()", stderr=True, no_color=no_color)
            console.thin_line("thin_line", no_color=no_color)
            console.echo("after thin_line()", stderr=True, no_color=no_color)

    @command(name="script", group_name=DEMO, help="A script block, copyable line by line")
    def demo_script(self) -> None:
        console.script_block(
            "Script: deploy",
            """
            set -euo pipefail
            if [ -n "${CI:-}" ]; then
                uv build
            fi
            uv publish --index "[pypi]"
            """,
        )

    @command(name="run", group_name=DEMO, help="A shell command of ctx.run that passes")
    def demo_run(self) -> None:
        self.ctx.run("echo resolving; sleep 0.3; echo built")
        self.ctx.run("sleep 0.8")

    @command(name="run-fail", group_name=DEMO, help="A shell command of ctx.run that fails")
    def demo_run_fail(self) -> None:
        self.ctx.run(DEMO_FAILING, stream=False, capture_output=True, check=False)
        self.ctx.run(DEMO_FAILING)

    @command(name="run-collapse", group_name=DEMO, help="ctx.run with collapse=True, passing")
    def demo_run_collapse(self) -> None:
        self.ctx.run(DEMO_LONG, collapse=True)
        self.ctx.run(DEMO_PASSING["docs"], collapse=True)

    @command(name="run-collapse-fail", group_name=DEMO, help="ctx.run with collapse=True, failing")
    def demo_run_collapse_fail(self) -> None:
        self.ctx.run(DEMO_LONG_FAILING, collapse=True, check=False)
        self.ctx.run(DEMO_FAILING, collapse=True)

    @command(
        name="run-interactive",
        group_name=DEMO,
        help="ctx.run with interactive=True: the command gets bake's own terminal",
    )
    def demo_run_interactive(self) -> None:
        self.ctx.run(DEMO_TTY, interactive=True)
        with self.ctx.step("Setting up tools", collapse=True):
            self.ctx.run(DEMO_LONG)
            self.ctx.run(DEMO_TTY, interactive=True)

    def _demo_tools(self, *, collapse: bool = False, fail: bool = False) -> None:
        with self.ctx.step("Setting up tools", collapse=collapse):
            self.ctx.run("sleep 0.3; echo 'all tools are installed'")
            self.ctx.run(DEMO_LONG if collapse else "sleep 0.4")
            if fail:
                self.ctx.run(DEMO_LONG_FAILING if collapse else DEMO_FAILING)

    def _demo_project(self, *, collapse: bool = False) -> None:
        with self.ctx.step("Setting up project", collapse=collapse):
            self.ctx.run("sleep 0.2; echo 'pre-commit installed'")
            self.ctx.run(DEMO_PASSING["docs"])

    @command(name="step", group_name=DEMO, help="Two ctx.step blocks that pass")
    def demo_step(self) -> None:
        self._demo_tools()
        self._demo_project()

    @command(name="step-fail", group_name=DEMO, help="A ctx.step block whose command fails")
    def demo_step_fail(self) -> None:
        self._demo_tools(fail=True)

    @command(name="step-collapse", group_name=DEMO, help="ctx.step with collapse=True, passing")
    def demo_step_collapse(self) -> None:
        self._demo_tools(collapse=True)

    @command(
        name="step-collapse-fail", group_name=DEMO, help="ctx.step with collapse=True, failing"
    )
    def demo_step_collapse_fail(self) -> None:
        self._demo_tools(collapse=True, fail=True)

    @command(name="step-nested", group_name=DEMO, help="ctx.step blocks inside a ctx.step")
    def demo_step_nested(self) -> None:
        with self.ctx.step("setup-dev"):
            self._demo_tools()
            self._demo_project()

    def _get_demo_steps(self) -> Steps[Step]:
        return Steps(
            {
                "fetch": Step(
                    lambda: self.ctx.run("echo fetching; sleep 0.6; echo fetched"),
                    at="prepare",
                    tier="fast",
                ),
                "generate": Step(
                    lambda: self.ctx.run("sleep 0.4; echo generated"),
                    at="prepare",
                    tier="fast",
                    after="fetch",
                ),
                "format": Step(
                    lambda: self.ctx.run("sleep 0.5; echo formatted"),
                    at="check",
                    tier="fast",
                    machine_lock="console-demo",
                ),
                "lint": Step(
                    lambda: self.ctx.run(DEMO_PASSING["simple"]),
                    at="check",
                    tier="fast",
                    parallel=True,
                ),
                "typecheck": Step(
                    lambda: self.ctx.run(DEMO_PASSING["python_package"]),
                    at="check",
                    tier="medium",
                    parallel=True,
                ),
                "docs": Step(
                    lambda: self.ctx.run(DEMO_PASSING["docs"]),
                    at="check",
                    tier="medium",
                    parallel=True,
                ),
                "test": Step(
                    lambda: self.ctx.run("echo collecting; sleep 0.8; echo '12 passed'"),
                    at="check",
                    tier="medium",
                ),
                "e2e": Step(
                    lambda: self.ctx.run("sleep 1.2; echo 'browser suite passed'"),
                    at="check",
                    tier="slow",
                    after="test",
                ),
                "package": Step(
                    lambda: self.ctx.run("sleep 0.5; echo 'built dist/'"),
                    at="release",
                    tier="medium",
                ),
                "smoke": Step(
                    lambda: self.ctx.run("sleep 0.7; echo 'smoke test passed'"),
                    at="release",
                    tier="slow",
                    after="package",
                ),
            },
            checkpoints=["prepare", "check", "release"],
            tiers=DEMO_TIERS,
            default_tier="medium",
        )

    @command(
        name="stepped",
        group_name=DEMO,
        help="A stepped command: checkpoints, a parallel batch, a lock and three tiers",
    )
    def demo_stepped(
        self,
        fast: params.FastOption = 0,
        slow: params.SlowOption = 0,
        tier: Annotated[list[str] | None, params.tier_option(DEMO_TIERS)] = None,
        include: params.IncludeOption = None,
        exclude: params.ExcludeOption = None,
        plan: params.PlanOption = False,
        fail_fast: params.FailFastOption = False,
        concurrency: params.ConcurrencyOption = 0,
    ) -> None:
        run_stepped(
            self.ctx,
            "stepped",
            self._get_demo_steps,
            fast=fast,
            slow=slow,
            tier=tier,
            include=include,
            exclude=exclude,
            plan=plan,
            fail_fast=fail_fast,
            concurrency=concurrency,
        )

    @command(name="stepped-fail", group_name=DEMO, help="A stepped command, one batch step fails")
    def demo_stepped_fail(self) -> None:
        run_stepped(
            self.ctx,
            "stepped-fail",
            lambda: self._get_demo_steps().replace(
                "typecheck", run=lambda: self.ctx.run(DEMO_FAILING)
            ),
        )

    @command(name="stepped-plan", group_name=DEMO, help="The --plan table of a stepped command")
    def demo_stepped_plan(self) -> None:
        self.demo_stepped(plan=True)

    @command(
        name="stepped-not-run",
        group_name=DEMO,
        help="A stepped command under -f, its tally counts the steps left out",
    )
    def demo_stepped_not_run(self) -> None:
        self.demo_stepped(fast=1)

    @command(
        name="stepped-flat",
        group_name=DEMO,
        help="A stepped command without checkpoints or tiers, in declared order",
    )
    def demo_stepped_flat(self) -> None:
        run_stepped(
            self.ctx,
            "stepped-flat",
            lambda: Steps(
                {
                    "build": Step(lambda: self.ctx.run("sleep 0.4; echo built")),
                    "lint": Step(lambda: self.ctx.run(DEMO_PASSING["simple"]), parallel=True),
                    "docs": Step(lambda: self.ctx.run(DEMO_PASSING["docs"]), parallel=True),
                    "test": Step(lambda: self.ctx.run("sleep 0.6; echo '12 passed'")),
                }
            ),
        )

    @command(
        name="stepped-error-fail",
        group_name=DEMO,
        help="A stepped command with a misspelt at=, failing before any step runs",
    )
    def demo_stepped_error_fail(self) -> None:
        run_stepped(
            self.ctx,
            "stepped-error-fail",
            lambda: self._get_demo_steps().add(
                {"tag": Step(lambda: self.ctx.run("echo tagged"), at="relase", tier="medium")}
            ),
        )

    @command(
        name="all", group_name=DEMO, help="Every scene in turn, each passing or failing as meant"
    )
    def demo_all(self) -> None:
        scenes = {
            "helpers": self.demo_helpers,
            "script": self.demo_script,
            "run": self.demo_run,
            "run-fail": self.demo_run_fail,
            "run-collapse": self.demo_run_collapse,
            "run-collapse-fail": self.demo_run_collapse_fail,
            "run-interactive": self.demo_run_interactive,
            "step": self.demo_step,
            "step-fail": self.demo_step_fail,
            "step-collapse": self.demo_step_collapse,
            "step-collapse-fail": self.demo_step_collapse_fail,
            "step-nested": self.demo_step_nested,
            "parallel": self.demo_parallel,
            "parallel-fail": self.demo_parallel_fail,
            "parallel-many": self.demo_parallel_many,
            "sequential": self.demo_sequential,
            "sequential-fail": self.demo_sequential_fail,
            "sequential-captured": self.demo_sequential_captured,
            "sequential-captured-fail": self.demo_sequential_captured_fail,
            "sequential-collapse": self.demo_sequential_collapse,
            "sequential-collapse-fail": self.demo_sequential_collapse_fail,
            "dry-run": self.demo_dry_run,
            "stepped": self.demo_stepped,
            "stepped-fail": self.demo_stepped_fail,
            "stepped-plan": self.demo_stepped_plan,
            "stepped-not-run": self.demo_stepped_not_run,
            "stepped-flat": self.demo_stepped_flat,
            "stepped-error-fail": self.demo_stepped_error_fail,
        }
        wrong = []
        for name, scene in scenes.items():
            console.line(name)
            try:
                scene()
                failed = False
            except typer.Exit as exc:
                failed = exc.exit_code != 0
            if failed != name.endswith("-fail"):
                wrong.append(name)
        if wrong:
            console.error(f"Scenes did not pass or fail as meant: {', '.join(wrong)}")
            raise typer.Exit(1)
        console.success(f"All {len(scenes)} scenes passed or failed as meant")


class MyBakebook(
    ZervFlowGitHubActionsSpace,
    SecurityGitHubActionsSpace,
    RenovateSpace,
    PythonLibSpace,
    ManagedContentSpace,
    FnoxSpace,
    MintlifySpace,
    ConsoleDemoBakebook,
    MetaBakebook,
):
    bake_log: str = DEFAULT_BAKE_LOG
    bake_log_verbosity: params.BakeLogVerbosityField = 3
    bake_log_pretty: bool = DEFAULT_BAKE_LOG_PRETTY
    zerv_flow = ZERV_FLOW_PYTHON_LIB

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

    def _get_zerv_flow_jobs(self) -> ZervFlowJobs:
        jobs = super()._get_zerv_flow_jobs()
        # ci declares no job here; the section holds the hand-written test-PyPI job
        jobs.ci.deploy_without_env.shown = True
        return jobs

    def _get_update_steps(self) -> UpdateSteps:
        # alone, so after the project batch: locked-pins re-locks what uv-upgrade wrote
        return (
            super()
            ._get_update_steps()
            .add(
                {
                    "locked-pins-update": UpdateStep(self._update_locked_pins, at="project"),
                    "examples-update": UpdateStep(
                        self._update_examples,
                        at="project",
                        nested_rows=self._sub_bakebook_names(),
                    ),
                }
            )
        )

    def _get_action_pin_sources(self) -> list[Path]:
        return [*super()._get_action_pin_sources(), Path("src")]

    def _bump_action_pin_sources(self) -> list[Path]:
        changed = super()._bump_action_pin_sources()
        if changed:
            self.ctx.run(
                "uv run pytest tests/unit/bakelib/managed_content/test_templates.py",
                env={**os.environ, "BAKE_UPDATE_EXPECTED": "1"},
            )
        return changed

    def _update_locked_pins(self) -> None:
        original_text = PYPROJECT_PATH.read_text()
        relaxed_text, relaxed = relax_locked_pins(original_text)
        if relaxed:
            console.info(f"Relaxed {len(relaxed)} [locked] pins to base floors", markup=False)
        if relaxed and not self.ctx.dry_run:
            PYPROJECT_PATH.write_text(relaxed_text)

        self.ctx.run("uv lock --upgrade")

        lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
        new_text, _changes = rewrite_locked_pins(lock_map, PYPROJECT_PATH.read_text())
        before = locked_pin_specs(original_text)
        after = locked_pin_specs(new_text)
        for name in sorted(after):
            if before.get(name) != after[name]:
                console.info(f"[locked] {name}: {before.get(name)} -> {after[name]}", markup=False)
        if new_text == PYPROJECT_PATH.read_text():
            return
        if self.ctx.dry_run:
            console.info(f"Would update {PYPROJECT_PATH} (dry run)")
            return
        PYPROJECT_PATH.write_text(new_text)
        console.success(f"Updated {PYPROJECT_PATH}")
        # uv.lock recorded the relaxed floors; re-lock so it records the exact pins
        self.ctx.run("uv lock")

    def _get_lint_steps(self) -> LintSteps:
        return (
            super()
            ._get_lint_steps()
            .add({"locked-pins": LintStep(self._guard_locked_pins, at="check", parallel=True)})
        )

    def _guard_locked_pins(self) -> None:
        lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
        violations = guard_invariants(lock_map, PYPROJECT_PATH.read_text())
        if not violations:
            console.success("[locked] pins consistent with base floors and uv.lock", markup=False)
            return
        for violation in violations:
            console.error(violation)
        raise typer.Exit(1)

    def _update_examples(self) -> None:
        self._foreach(["update", "-ff"], fail_fast=False)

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


bakebook = MyBakebook(sub_bakebooks=["examples/*"])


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
