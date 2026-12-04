import typer

from bake import (
    CliTask,
    GroupKwargs,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    command,
    console,
)
from scripts.demo._common import (
    DEMO,
    DEMO_FAILING,
    DEMO_LONG,
    DEMO_LONG_FAILING,
    DEMO_PASSING,
    DEMO_TTY,
    DEMO_WITH_FAILURE,
    demo_tasks,
    show_command,
    shown_count,
)
from scripts.demo.meta import MetaDemoBakebook
from scripts.demo.stepped import SteppedDemoBakebook

__all__ = ["DemoBakebook"]


class DemoBakebook(SteppedDemoBakebook, MetaDemoBakebook):
    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        return {**super().get_group_kwargs(), DEMO: GroupKwargs(help="Play each demo scene")}

    @command(name="parallel", group_name=DEMO, help="A parallel batch, all entries pass")
    def demo_parallel(self) -> None:
        show_command("bake demo parallel", api="ParallelCliTaskRunner(tasks).run()")
        ParallelCliTaskRunner(demo_tasks(DEMO_PASSING)).run()

    @command(name="parallel-fail", group_name=DEMO, help="A parallel batch, one entry fails")
    def demo_parallel_fail(self) -> None:
        show_command("bake demo parallel-fail", api="ParallelCliTaskRunner(tasks).run()")
        ParallelCliTaskRunner(demo_tasks(DEMO_WITH_FAILURE)).run()

    @command(
        name="parallel-many",
        group_name=DEMO,
        help="A parallel batch with more entries than terminal rows",
    )
    def demo_parallel_many(self) -> None:
        show_command(
            "bake demo parallel-many", api="ParallelCliTaskRunner(tasks, max_workers=12).run()"
        )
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
        show_command("bake demo sequential", api="SequentialCliTaskRunner(tasks).run()")
        SequentialCliTaskRunner(demo_tasks(DEMO_PASSING)).run()

    @command(name="sequential-fail", group_name=DEMO, help="A sequential batch, one entry fails")
    def demo_sequential_fail(self) -> None:
        show_command("bake demo sequential-fail", api="SequentialCliTaskRunner(tasks).run()")
        SequentialCliTaskRunner(demo_tasks(DEMO_WITH_FAILURE)).run()

    @command(
        name="sequential-captured",
        group_name=DEMO,
        help="A sequential batch with stream=False, all entries pass",
    )
    def demo_sequential_captured(self) -> None:
        show_command(
            "bake demo sequential-captured",
            api="SequentialCliTaskRunner(tasks, stream=False).run()",
        )
        SequentialCliTaskRunner(demo_tasks(DEMO_PASSING), stream=False).run()

    @command(
        name="sequential-captured-fail",
        group_name=DEMO,
        help="A sequential batch with stream=False, one entry fails",
    )
    def demo_sequential_captured_fail(self) -> None:
        show_command(
            "bake demo sequential-captured-fail",
            api="SequentialCliTaskRunner(tasks, stream=False).run()",
        )
        SequentialCliTaskRunner(demo_tasks(DEMO_WITH_FAILURE), stream=False).run()

    @command(
        name="sequential-collapse",
        group_name=DEMO,
        help="A sequential batch with collapse=True, all entries pass",
    )
    def demo_sequential_collapse(self) -> None:
        show_command(
            "bake demo sequential-collapse",
            api="SequentialCliTaskRunner(tasks, collapse=True).run()",
        )
        tasks = demo_tasks({**DEMO_PASSING, "long": DEMO_LONG})
        SequentialCliTaskRunner(tasks, collapse=True).run()

    @command(
        name="sequential-collapse-fail",
        group_name=DEMO,
        help="A sequential batch with collapse=True, one entry fails",
    )
    def demo_sequential_collapse_fail(self) -> None:
        show_command(
            "bake demo sequential-collapse-fail",
            api="SequentialCliTaskRunner(tasks, collapse=True).run()",
        )
        tasks = demo_tasks({**DEMO_PASSING, "long": DEMO_LONG_FAILING})
        SequentialCliTaskRunner(tasks, collapse=True).run()

    @command(name="dry-run", group_name=DEMO, help="A parallel batch under --dry-run")
    def demo_dry_run(self) -> None:
        show_command("bake demo dry-run", api="ParallelCliTaskRunner(tasks, dry_run=True).run()")
        tasks = demo_tasks({"simple": "bake update -ff", "python_package": "bake update -ff"})
        ParallelCliTaskRunner(tasks, dry_run=True).run()

    @command(name="helpers", group_name=DEMO, help="Every console helper, colour on then off")
    def demo_helpers(self) -> None:
        show_command(
            "bake demo helpers",
            api="console.success(...), console.block(...) and the other helpers",
        )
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
        show_command("bake demo script", api="console.script_block(title, script)")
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
        show_command("bake demo run", api="ctx.run(...)")
        self.ctx.run("echo resolving; sleep 0.3; echo built")
        self.ctx.run("sleep 0.8")

    @command(name="run-fail", group_name=DEMO, help="A shell command of ctx.run that fails")
    def demo_run_fail(self) -> None:
        show_command("bake demo run-fail", api="ctx.run(...)")
        self.ctx.run(DEMO_FAILING, stream=False, capture_output=True, check=False)
        self.ctx.run(DEMO_FAILING)

    @command(name="run-collapse", group_name=DEMO, help="ctx.run with collapse=True, passing")
    def demo_run_collapse(self) -> None:
        show_command("bake demo run-collapse", api="ctx.run(..., collapse=True)")
        self.ctx.run(DEMO_LONG, collapse=True)
        self.ctx.run(DEMO_PASSING["docs"], collapse=True)

    @command(name="run-collapse-fail", group_name=DEMO, help="ctx.run with collapse=True, failing")
    def demo_run_collapse_fail(self) -> None:
        show_command("bake demo run-collapse-fail", api="ctx.run(..., collapse=True)")
        self.ctx.run(DEMO_LONG_FAILING, collapse=True, check=False)
        self.ctx.run(DEMO_FAILING, collapse=True)

    @command(
        name="run-interactive",
        group_name=DEMO,
        help="ctx.run with interactive=True: the command gets bake's own terminal",
    )
    def demo_run_interactive(self) -> None:
        show_command("bake demo run-interactive", api="ctx.run(..., interactive=True)")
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
        show_command("bake demo step", api="ctx.step(...)")
        self._demo_tools()
        self._demo_project()

    @command(name="step-fail", group_name=DEMO, help="A ctx.step block whose command fails")
    def demo_step_fail(self) -> None:
        show_command("bake demo step-fail", api="ctx.step(...)")
        self._demo_tools(fail=True)

    @command(name="step-collapse", group_name=DEMO, help="ctx.step with collapse=True, passing")
    def demo_step_collapse(self) -> None:
        show_command("bake demo step-collapse", api="ctx.step(..., collapse=True)")
        self._demo_tools(collapse=True)

    @command(
        name="step-collapse-fail", group_name=DEMO, help="ctx.step with collapse=True, failing"
    )
    def demo_step_collapse_fail(self) -> None:
        show_command("bake demo step-collapse-fail", api="ctx.step(..., collapse=True)")
        self._demo_tools(collapse=True, fail=True)

    @command(name="step-nested", group_name=DEMO, help="ctx.step blocks inside a ctx.step")
    def demo_step_nested(self) -> None:
        show_command("bake demo step-nested", api="ctx.step(...) inside ctx.step(...)")
        with self.ctx.step("setup-dev"):
            self._demo_tools()
            self._demo_project()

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
            "stepped -v": lambda: self.demo_stepped(verbose=True),
            "stepped --plan": lambda: self.demo_stepped(plan=True),
            "stepped -f": lambda: self.demo_stepped(fast=1),
            "stepped-fail": self.demo_stepped_fail,
            "stepped-flat": self.demo_stepped_flat,
            "stepped-error-fail": self.demo_stepped_error_fail,
            "foreach": self.demo_foreach,
            "foreach-sequential": self.demo_foreach_sequential,
            "foreach-verbose": self.demo_foreach_verbose,
            "foreach-defaults": self.demo_foreach_defaults,
            "foreach-subset": self.demo_foreach_subset,
            "foreach-fail": self.demo_foreach_fail,
            "foreach-undeclared": self.demo_foreach_undeclared,
            "foreach-lock": self.demo_foreach_lock,
            "foreach-options": self.demo_foreach_options,
            "stepped-meta": self.demo_stepped_meta,
            "stepped-meta -v": lambda: self.demo_stepped_meta(verbose=True),
            "stepped-meta --plan": lambda: self.demo_stepped_meta(plan=True),
        }
        # fails as meant without the -fail suffix: the name says what it shows
        meant_to_fail = {"foreach-undeclared"}
        wrong = []
        silent = []
        for name, scene in scenes.items():
            console.line(name)
            shown = shown_count()
            try:
                scene()
                failed = False
            except typer.Exit as exc:
                failed = exc.exit_code != 0
            if failed != (name.split()[0].endswith("-fail") or name in meant_to_fail):
                wrong.append(name)
            if shown_count() == shown:
                silent.append(name)
        if wrong:
            console.error(f"Scenes did not pass or fail as meant: {', '.join(wrong)}")
        if silent:
            console.error(f"Scenes printed no `$ ...` line: {', '.join(silent)}", markup=False)
        if wrong or silent:
            raise typer.Exit(1)
        console.success(f"All {len(scenes)} scenes passed or failed as meant")
