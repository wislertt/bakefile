import logging
import os
import sys
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from textwrap import dedent
from typing import Annotated, Any

import typer
import zerv

from bake import (
    DEFAULT_BAKE_LOG,
    DEFAULT_BAKE_LOG_PRETTY,
    command,
    console,
)
from bake.steps.steps import StepFunction
from bake.utils.settings import bake_settings
from bakelib import (
    BaseFactory,
    DeployJob,
    DesignPrinciplesFactory,
    ForeachCommand,
    LintStep,
    LintSteps,
    LocalMarkdownTrackerFactory,
    MetaBakebook,
    MintlifySpace,
    PreCommitSpace,
    PythonLibSpace,
    QuickTestSpace,
    RenovateSpace,
    RootDeployEventsSpace,
    SecurityGitHubActionsSpace,
    TestStep,
    TestTier,
    UnitDeployEventsSpace,
    UpdateStep,
    UpdateSteps,
    ZervFlowFactory,
    ZervFlowGitHubSettingsSpace,
    params,
)
from bakelib.factories import (
    BAKEFILE_TOPIC,
    FACTORY,
    FACTORY_SLOT,
    FACTORY_TERMS,
    GlossaryTopic,
)
from bakelib.spaces.github_actions import ZERV_FLOW_PYTHON_LIB
from scripts.bakefile.bench_startup.scenarios import scenario_help
from scripts.bakefile.cli_diff import cli_diff as run_cli_diff
from scripts.bakefile.demo import DemoBakebook
from scripts.bakefile.locked_pins import guard_locked_pins, update_locked_pins

logger = logging.getLogger(__name__)

ISSUE_TRACKER_INTRO = """\
# Issue tracker: agent-home, with older work in `.tracker/`

New specs and tickets go in agent-home, the maintainer's private repo, at `memory/2-mid/01-action-support/repos/bakefile/<job>/`. Read that repo's `docs/agents/issue-tracker.md` before writing one, and follow it instead of the conventions below.

A spec or ticket already in `.tracker/` stays there until it is finished, and the conventions below are for it. Debriefs, retro state and watches stay in `.tracker/`; a debrief for a spec in agent-home is named as for a task with no spec folder.

A contributor needs no ticket.
"""  # noqa: E501


def hello_args(
    name: Annotated[str, typer.Option(help="Name each example greets")] = "world",
) -> list[str]:
    return ["--name", name]


class MyBakebook(
    ZervFlowFactory,
    ZervFlowGitHubSettingsSpace,
    SecurityGitHubActionsSpace,
    RenovateSpace,
    RootDeployEventsSpace,
    UnitDeployEventsSpace,
    PythonLibSpace,
    QuickTestSpace,
    MintlifySpace,
    DemoBakebook,
    MetaBakebook,
    PreCommitSpace,
    LocalMarkdownTrackerFactory,
    DesignPrinciplesFactory,
    BaseFactory,
):
    bake_manage_content = True
    bake_log: str = DEFAULT_BAKE_LOG
    bake_log_verbosity: params.BakeLogVerbosityField = 3
    bake_log_pretty: bool = DEFAULT_BAKE_LOG_PRETTY
    zerv_flow = ZERV_FLOW_PYTHON_LIB

    foreach_commands: Mapping[str, ForeachCommand] = {
        "update": ForeachCommand(args=["-f"], verbose=True),
        "hello": ForeachCommand(args=hello_args),
        "foo": ForeachCommand(sub_bakebooks=["examples/simple"]),
        "warm": ForeachCommand(verbose=True),
        "check": ForeachCommand(),
    }

    def _pytest_workers(self) -> str:
        # added after the default of 2, and the last --maxprocesses wins
        return "" if bake_settings.ci else "--maxprocesses 4"

    def _pytest_step(self, tests_paths: str, *, tier: TestTier, **test_options: Any) -> TestStep:
        return super()._pytest_step(
            tests_paths,
            tier=tier,
            parallel=True,
            coverage_report=tier == "unit",
            extra_args=self._pytest_workers(),
            **test_options,
        )

    def _get_quick_tests(self, **options: Any) -> dict[str, StepFunction]:
        quick = partial(
            self._test,
            tests_paths="tests/unit/",
            markers="not slow",
            coverage_report=False,
            parallel=True,
            extra_args=self._pytest_workers(),
            durations=options.get("durations"),
        )
        return {**super()._get_quick_tests(**options), "pytest-unit": quick}

    @command(help="Refresh the templates' expected files, then sync this repo's managed files")
    def update_expected(self) -> None:
        self.ctx.run(
            "uv run pytest tests/unit/bakelib/managed_content/test_templates.py -q",
            env={"BAKE_UPDATE_EXPECTED": "1"},
        )
        self.ctx.run("uv run bake mc sync")

    @command(help="Diff a bake command's output at a git ref against the working tree")
    def cli_diff(
        self,
        ref: Annotated[str, typer.Argument(help="Git ref to compare against")],
        args: Annotated[list[str], typer.Argument(help="The bake arguments, after --")],
    ) -> None:
        lines = run_cli_diff(Path.cwd(), ref, args)
        if not lines:
            console.success(f"same output at {ref} and in the working tree", markup=False)
            return
        console.echo("".join(lines), end="", soft_wrap=True, **console.VERBATIM)
        raise typer.Exit(1)

    def _get_mise_tools(self) -> set[str]:
        mise_tools = super()._get_mise_tools()
        mise_tools.remove("pipx:bakefile[extras=locked]")
        return mise_tools

    def _get_glossary_topics(self) -> list[GlossaryTopic]:
        # bakefile is the product here, so its own words are shared domain terms
        return [BAKEFILE_TOPIC.with_terms(FACTORY, FACTORY_SLOT, *FACTORY_TERMS)]

    def _get_issue_tracker_intro(self) -> str:
        return ISSUE_TRACKER_INTRO

    def _get_agents_skills(self) -> dict[str, str]:
        line = (
            "- **Issue tracker**: new specs and tickets go in agent-home, the maintainer's private "
            "repo; work already in `.tracker/` stays there until finished. "
            "Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket."
        )
        return {**super()._get_agents_skills(), "issue-tracker": line}

    def _get_contributing_tickets(self) -> str | None:
        return (
            "A contribution needs no ticket. The maintainer's specs and tickets are in a private "
            "repo, and older ones in `.tracker/` until they are finished. "
            "Read `docs/agents/issue-tracker.md` before reading or writing one."
        )

    def _get_pre_pr_commands(self) -> dict[str, str]:
        line = "- Integration tests (before you open a pull request): `bake test-integration`."
        return {**super()._get_pre_pr_commands(), "test-integration": line}

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [
            DeployJob("cd", "pypi"),
            DeployJob("cd", "test-pypi", allow_fail=True),
            DeployJob("ci", "test-pypi", allow_fail=True, when="pre-release-label"),
            DeployJob("ci", "pypi", when="release-candidate"),
        ]

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        # alone, so after the project batch: locked-pins re-locks what uv-upgrade wrote
        return (
            super()
            ._get_update_steps(**options)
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
        update_locked_pins(self.ctx)

    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "locked-pins": LintStep(guard_locked_pins, at="check", parallel=True),
                    # SonarCloud's cognitive complexity limit (python:S3776), caught before the PR
                    "complexipy": LintStep(
                        self._run_complexipy, at="check", tier="fast", parallel=True
                    ),
                }
            )
        )

    def _run_complexipy(self) -> None:
        self.ctx.run(["uv", "run", "complexipy", *self._complexipy_args()])

    def _complexipy_args(self) -> list[str]:
        if not self._untracked_paths():
            return ["src", "--failed"]
        listed = self.ctx.run(
            ["git", "ls-files", "-z", "--", "src/*.py"],
            stream=False,
            dry_run=False,
            echo=False,
            capture_output=True,
        )
        # git still lists a tracked file deleted from disk
        tracked = [path for path in listed.stdout.split("\0") if Path(path).is_file()]
        # complexipy applies the pyproject.toml excludes to a named file only with --force-exclude
        return ["--failed", "--force-exclude", *tracked]

    def _update_examples(self) -> None:
        self._foreach(["update"], fail_fast=False)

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

    @command(
        name="bench-startup",
        help=(
            "Time bake and bakefile startup per phase (from _BAKE_STARTUP_TRACE), interleaving"
            " two builds round by round. A build is checkout (the working tree),"
            " release[:<version>] (from PyPI, latest by default) or ref:<git-ref>. Builds and"
            " fixtures are prepared in the temp folder, each fixture's environment installs its"
            " own build. Prints median, p10 and p90 in ms per phase."
        ),
    )
    def bench_startup(
        self,
        scenario: Annotated[
            list[str] | None,
            typer.Option(
                "--scenario",
                "-s",
                help=f"Scenario to time, repeatable, or all. {scenario_help()}",
            ),
        ] = None,
        rounds: Annotated[
            int, typer.Option("--rounds", "-n", min=0, help="Timed rounds per build")
        ] = 15,
        build_a: Annotated[str, typer.Option("--build-a", "-a", help="First build")] = "release",
        build_b: Annotated[str, typer.Option("--build-b", "-b", help="Second build")] = "checkout",
        importtime: Annotated[
            Path | None,
            typer.Option(
                "--importtime",
                help=(
                    "After the timed rounds, run one round under -X importtime and write one"
                    " file per process and build into this folder, for `tuna <file>`"
                ),
            ),
        ] = None,
    ) -> None:
        # bake takes this folder off sys.path after load; imported here to keep pytest out of it
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from scripts.bakefile.bench_startup.runner import bench

        bench(
            scenario or ["help"],
            rounds=rounds,
            build_a=build_a,
            build_b=build_b,
            importtime=importtime,
        )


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
