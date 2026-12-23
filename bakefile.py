import logging
import os
import sys
from collections.abc import Mapping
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
from scripts.bench_startup.scenarios import scenario_help
from scripts.cli_diff import cli_diff as run_cli_diff
from scripts.demo import DemoBakebook
from scripts.locked_pins import (
    PYPROJECT_PATH,
    TOOL_PINS_PATH,
    UV_LOCK_PATH,
    guard_invariants,
    guard_tool_pins,
    locked_pin_specs,
    parse_lock_versions,
    relax_locked_pins,
    rewrite_locked_pins,
    rewrite_tool_pins,
)

logger = logging.getLogger(__name__)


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
        "update": ForeachCommand(args=["-ff"], verbose=True),
        "hello": ForeachCommand(args=hello_args),
        "foo": ForeachCommand(sub_bakebooks=["examples/simple"]),
        "warm": ForeachCommand(verbose=True),
        "check": ForeachCommand(),
    }

    def _pytest_step(self, tests_paths: str, *, tier: TestTier, **test_options: Any) -> TestStep:
        return super()._pytest_step(
            tests_paths, tier=tier, parallel=True, coverage_report=tier == "unit", **test_options
        )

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
        original_text = PYPROJECT_PATH.read_text()
        # exact pins cap their own upgrade, so relax them before `uv lock --upgrade`
        relaxed_text, relaxed = relax_locked_pins(original_text)
        if relaxed:
            console.info(f"Relaxed {len(relaxed)} [locked] pins to base floors", markup=False)
        if relaxed and not self.ctx.dry_run:
            PYPROJECT_PATH.write_text(relaxed_text)

        self.ctx.run("uv lock --upgrade")

        lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
        self._update_tool_pins(lock_map)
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

    def _update_tool_pins(self, lock_map: dict[str, set[str]]) -> None:
        new_text, changes = rewrite_tool_pins(lock_map, TOOL_PINS_PATH.read_text())
        for change in changes:
            console.info(change, markup=False)
        if changes and not self.ctx.dry_run:
            TOOL_PINS_PATH.write_text(new_text)

    def _get_lint_steps(self, **options: object) -> LintSteps:
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "locked-pins": LintStep(self._guard_locked_pins, at="check", parallel=True),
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
            clean_capture_output=False,
        )
        # git still lists a tracked file deleted from disk
        tracked = [path for path in listed.stdout.split("\0") if Path(path).is_file()]
        # complexipy applies the pyproject.toml excludes to a named file only with --force-exclude
        return ["--failed", "--force-exclude", *tracked]

    def _guard_locked_pins(self) -> None:
        lock_map = parse_lock_versions(UV_LOCK_PATH.read_text())
        violations = [
            *guard_invariants(lock_map, PYPROJECT_PATH.read_text()),
            *guard_tool_pins(lock_map, TOOL_PINS_PATH.read_text()),
        ]
        if not violations:
            console.success(
                "[locked] pins and tool pins consistent with base floors and uv.lock", markup=False
            )
            return
        for violation in violations:
            console.error(violation)
        raise typer.Exit(1)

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
        from scripts.bench_startup.runner import bench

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
