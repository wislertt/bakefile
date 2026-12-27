from typing import Annotated

import typer

from bake import (
    CliTask,
    GroupKwargs,
    ParallelCliTaskRunner,
    SequentialCliTaskRunner,
    command,
    console,
)
from scripts.bakefile.demo._common import (
    DEMO,
    DEMO_TTY,
    demo_failing,
    demo_long,
    demo_long_failing,
    demo_passing,
    demo_tasks,
    demo_with_failure,
    pause,
    scene,
    show_scene,
    shown_count,
    skip_pauses,
)
from scripts.bakefile.demo.meta import MetaDemoBakebook
from scripts.bakefile.demo.stepped import SteppedDemoBakebook

__all__ = ["DemoBakebook"]


class DemoBakebook(SteppedDemoBakebook, MetaDemoBakebook):
    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        return {**super().get_group_kwargs(), DEMO: GroupKwargs(help="Play each demo scene")}

    @scene("parallel", help="A parallel batch, all entries pass")
    def demo_parallel(self) -> None:
        show_scene(api="ParallelCliTaskRunner(tasks).run()")
        ParallelCliTaskRunner(demo_tasks(demo_passing())).run()

    @scene("parallel-fail", help="A parallel batch, one entry fails")
    def demo_parallel_fail(self) -> None:
        show_scene(api="ParallelCliTaskRunner(tasks).run()")
        ParallelCliTaskRunner(demo_tasks(demo_with_failure())).run()

    @scene("parallel-many", help="A parallel batch with more entries than terminal rows")
    def demo_parallel_many(self) -> None:
        show_scene(api="ParallelCliTaskRunner(tasks, max_workers=12).run()")
        tasks = [
            CliTask(
                f"examples/ex-{i:02d}",
                f"for p in 10 40 70 100; do echo progress $p%; {pause(0.2 + (i % 4) * 0.3)}; done",
            )
            for i in range(40)
        ]
        tasks[7] = CliTask(tasks[7].name, f"echo resolving; {pause(4)}; echo built")
        ParallelCliTaskRunner(tasks, max_workers=12).run()

    @scene("sequential", help="A sequential batch, all entries pass")
    def demo_sequential(self) -> None:
        show_scene(api="SequentialCliTaskRunner(tasks).run()")
        SequentialCliTaskRunner(demo_tasks(demo_passing())).run()

    @scene("sequential-fail", help="A sequential batch, one entry fails")
    def demo_sequential_fail(self) -> None:
        show_scene(api="SequentialCliTaskRunner(tasks).run()")
        SequentialCliTaskRunner(demo_tasks(demo_with_failure())).run()

    @scene("sequential-captured", help="A sequential batch with stream=False, all entries pass")
    def demo_sequential_captured(self) -> None:
        show_scene(
            api="SequentialCliTaskRunner(tasks, stream=False).run()",
        )
        SequentialCliTaskRunner(demo_tasks(demo_passing()), stream=False).run()

    @scene("sequential-captured-fail", help="A sequential batch with stream=False, one entry fails")
    def demo_sequential_captured_fail(self) -> None:
        show_scene(
            api="SequentialCliTaskRunner(tasks, stream=False).run()",
        )
        SequentialCliTaskRunner(demo_tasks(demo_with_failure()), stream=False).run()

    @scene("sequential-collapse", help="A sequential batch with collapse=True, all entries pass")
    def demo_sequential_collapse(self) -> None:
        show_scene(
            api="SequentialCliTaskRunner(tasks, collapse=True).run()",
        )
        tasks = demo_tasks({**demo_passing(), "long": demo_long()})
        SequentialCliTaskRunner(tasks, collapse=True).run()

    @scene(
        "sequential-collapse-fail", help="A sequential batch with collapse=True, one entry fails"
    )
    def demo_sequential_collapse_fail(self) -> None:
        show_scene(
            api="SequentialCliTaskRunner(tasks, collapse=True).run()",
        )
        tasks = demo_tasks({**demo_passing(), "long": demo_long_failing()})
        SequentialCliTaskRunner(tasks, collapse=True).run()

    @scene("dry-run", help="A parallel batch under --dry-run")
    def demo_dry_run(self) -> None:
        show_scene(api="ParallelCliTaskRunner(tasks, dry_run=True).run()")
        tasks = demo_tasks({"simple": "bake update -f", "python_package": "bake update -f"})
        ParallelCliTaskRunner(tasks, dry_run=True).run()

    @scene("helpers", help="Every console helper, colour on then off")
    def demo_helpers(self) -> None:
        show_scene(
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

    @scene("script", help="A script block, copyable line by line")
    def demo_script(self) -> None:
        show_scene(api="console.script_block(title, script)")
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

    @scene("run", help="A shell command of ctx.run that passes")
    def demo_run(self) -> None:
        show_scene(api="ctx.run(...)")
        self.ctx.run(f"echo resolving; {pause(0.3)}; echo built")
        self.ctx.run(pause(0.8))

    @scene("run-fail", help="A shell command of ctx.run that fails")
    def demo_run_fail(self) -> None:
        show_scene(api="ctx.run(...)")
        self.ctx.run(demo_failing(), stream=False, capture_output=True, check=False)
        self.ctx.run(demo_failing())

    @scene("run-collapse", help="ctx.run with collapse=True, passing")
    def demo_run_collapse(self) -> None:
        show_scene(api="ctx.run(..., collapse=True)")
        self.ctx.run(demo_long(), collapse=True)
        self.ctx.run(demo_passing()["docs"], collapse=True)

    @scene("run-collapse-fail", help="ctx.run with collapse=True, failing")
    def demo_run_collapse_fail(self) -> None:
        show_scene(api="ctx.run(..., collapse=True)")
        self.ctx.run(demo_long_failing(), collapse=True, check=False)
        self.ctx.run(demo_failing(), collapse=True)

    @scene(
        "run-interactive",
        help="ctx.run with interactive=True: the command gets bake's own terminal",
    )
    def demo_run_interactive(self) -> None:
        show_scene(api="ctx.run(..., interactive=True)")
        self.ctx.run(DEMO_TTY, interactive=True)
        with self.ctx.step("Setting up tools", collapse=True):
            self.ctx.run(demo_long())
            self.ctx.run(DEMO_TTY, interactive=True)

    def _demo_tools(self, *, collapse: bool = False, fail: bool = False) -> None:
        with self.ctx.step("Setting up tools", collapse=collapse):
            self.ctx.run(f"{pause(0.3)}; echo 'all tools are installed'")
            self.ctx.run(demo_long() if collapse else pause(0.4))
            if fail:
                self.ctx.run(demo_long_failing() if collapse else demo_failing())

    def _demo_project(self, *, collapse: bool = False) -> None:
        with self.ctx.step("Setting up project", collapse=collapse):
            self.ctx.run(f"{pause(0.2)}; echo 'pre-commit installed'")
            self.ctx.run(demo_passing()["docs"])

    @scene("step", help="Two ctx.step blocks that pass")
    def demo_step(self) -> None:
        show_scene(api="ctx.step(...)")
        self._demo_tools()
        self._demo_project()

    @scene("step-fail", help="A ctx.step block whose command fails")
    def demo_step_fail(self) -> None:
        show_scene(api="ctx.step(...)")
        self._demo_tools(fail=True)

    @scene("step-collapse", help="ctx.step with collapse=True, passing")
    def demo_step_collapse(self) -> None:
        show_scene(api="ctx.step(..., collapse=True)")
        self._demo_tools(collapse=True)

    @scene("step-collapse-fail", help="ctx.step with collapse=True, failing")
    def demo_step_collapse_fail(self) -> None:
        show_scene(api="ctx.step(..., collapse=True)")
        self._demo_tools(collapse=True, fail=True)

    @scene("step-nested", help="ctx.step blocks inside a ctx.step")
    def demo_step_nested(self) -> None:
        show_scene(api="ctx.step(...) inside ctx.step(...)")
        with self.ctx.step("setup-dev"):
            self._demo_tools()
            self._demo_project()

    @command(
        name="all", group_name=DEMO, help="Every scene in turn, each passing or failing as meant"
    )
    def demo_all(
        self,
        fast: Annotated[
            bool, typer.Option("--fast", "-f", help="Skip the pauses, as off a terminal")
        ] = False,
    ) -> None:
        if fast:
            skip_pauses()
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
        for name, play in scenes.items():
            console.line(name)
            shown = shown_count()
            try:
                play()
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
