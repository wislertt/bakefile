import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, cast

import pytest
import typer
from pydantic import ValidationError
from rich.text import Text
from typer.testing import CliRunner, Result

from bake import CliTask, Context, command, context
from bake.cli.common.debug_command import DebugCommandGroup
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run.batch import CompletedCliTask
from bake.ui.run.step import current_step
from bake.ui.summary import RunSummary, StepsResult
from bake.utils.settings import ENV__BAKE_CONCURRENCY_BUDGET, ENV__BAKE_RUN_SUMMARY_FILE
from bakelib import BaseSpace, LintStep, LintSteps, MetaBakebook
from bakelib.bakebooks.meta import ForeachCommand, SubBakebook
from bakelib.utils.deploy_units import ENV__BAKE_DECLARED_DEPLOY_UNITS
from tests.utils.stepped import lint_steps


class FakeRunner:
    calls: list["FakeRunner"]

    def __init__(self, tasks: list[CliTask], **kwargs: Any) -> None:
        self.tasks = tasks
        self.kwargs = kwargs
        self.completed: list[CompletedCliTask] = []
        self.calls.append(self)

    def run(self) -> None:
        pass


@pytest.fixture
def runners(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[FakeRunner]]:
    calls: dict[str, list[FakeRunner]] = {"parallel": [], "sequential": []}
    for kind, name in [
        ("parallel", "ParallelCliTaskRunner"),
        ("sequential", "SequentialCliTaskRunner"),
    ]:
        fake = type(name, (FakeRunner,), {"calls": calls[kind]})
        monkeypatch.setattr(f"bakelib.bakebooks.meta.bakebook.{name}", fake)
    return calls


@pytest.fixture(autouse=True)
def cpus(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "process_cpu_count", lambda: 8, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    monkeypatch.delenv(ENV__BAKE_CONCURRENCY_BUDGET, raising=False)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for sub in ["apps/web", "apps/api", "infra"]:
        (tmp_path / sub).mkdir(parents=True)
        (tmp_path / sub / "bakefile.py").write_text("")
    (tmp_path / "apps" / "README.md").write_text("")
    monkeypatch.chdir(tmp_path)
    return tmp_path


DECLARED = {name: ForeachCommand() for name in ["lint", "test", "deploy", "update"]}


def invoke(bakebook: MetaBakebook, args: list[str], ctx: Context | None = None) -> Result:
    # Same wrapping as `bake`: the book's app under a root group, so a lone command keeps its name
    app = typer.Typer(cls=DebugCommandGroup)
    app.callback()(lambda: None)
    app.add_typer(bakebook._app)
    return CliRunner().invoke(app, args, obj=(ctx or context()).obj)


def commands(runner: FakeRunner) -> list[list[str]]:
    return [cast("list[str]", task.command) for task in runner.tasks]


def envs_without_path(runner: FakeRunner) -> list[dict[str, str | None]]:
    # the summary file is a temporary path of each run's own
    left_out = {"PATH", ENV__BAKE_RUN_SUMMARY_FILE, ENV__BAKE_DECLARED_DEPLOY_UNITS}
    return [
        {k: v for k, v in (task.env or {}).items() if k not in left_out} for task in runner.tasks
    ]


def budgets(runner: FakeRunner) -> list[str | None]:
    return [(task.env or {})[ENV__BAKE_CONCURRENCY_BUDGET] for task in runner.tasks]


@pytest.mark.usefixtures("project")
class TestForeachForwarding:
    def test_forwards_command_and_args_to_each_sub_bakebook_in_parallel(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/web", "infra"])

        result = invoke(bakebook, ["foreach", "lint", "--fix", "-v"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "apps/web", "lint", "--fix", "-v"],
            ["bake", "-C", "infra", "lint", "--fix", "-v"],
        ]
        assert runners["sequential"] == []

    def test_passes_all_tiers_to_each_sub_bakebook_like_any_flag(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"], foreach_commands={"lint": ForeachCommand(args=["-s"])}
        )

        result = invoke(bakebook, ["foreach", "lint", "-a"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "lint", "-a"]]

    def test_flags_end_at_the_first_plain_word(self, runners: dict[str, list[FakeRunner]]) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"])

        result = invoke(bakebook, ["foreach", "-c", "2", "test", "-c", "4", "--no-fail-fast"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "test", "-c", "4", "--no-fail-fast"]]
        assert runner.kwargs["fail_fast"] is True

    def test_unknown_flag_before_the_command_is_an_error(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["infra"])

        result = invoke(bakebook, ["foreach", "--fix", "lint"])

        assert result.exit_code != 0
        assert runners["parallel"] == []

    def test_no_command_shows_the_group_help(self, runners: dict[str, list[FakeRunner]]) -> None:
        result = invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]), ["foreach"]
        )

        assert "foreach [OPTIONS] COMMAND [ARGS]..." in strip_ansi(result.output)
        assert "Commands" in result.output
        assert runners == {"parallel": [], "sequential": []}

    def test_foreach_flags_before_the_command_reach_the_runner_and_its_defaults_each_sub_bakebook(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*"],
            foreach_commands={"update": ForeachCommand(args=["-ff"], verbose=True)},
        )

        result = invoke(bakebook, ["foreach", "-c", "1", "-v", "--no-fail-fast", "update"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["sequential"]
        assert commands(runner) == [
            ["bake", "-C", "apps/api", "update", "-ff", "-v"],
            ["bake", "-C", "apps/web", "update", "-ff", "-v"],
        ]
        assert runner.kwargs == {
            "fail_fast": False,
            "show_summary": True,
            "stream": True,
            "show_success_output": None,
        }
        assert runners["parallel"] == []

    def test_unknown_options_after_the_command_replace_the_defaults(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"],
            foreach_commands={"update": ForeachCommand(args=["-ff"])},
        )

        result = invoke(bakebook, ["foreach", "update", "--note=hi", "-x", "word", "-c", "4"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "infra", "update", "--note=hi", "-x", "word", "-c", "4"]
        ]
        assert runner.kwargs["max_workers"] == 1

    def test_sub_bakebook_gets_its_env_vars_and_no_virtual_env(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=[SubBakebook("infra", env_vars={"ENV": "dev"}), "apps/web"],
        )

        invoke(bakebook, ["foreach", "deploy"])

        (runner,) = runners["parallel"]
        assert envs_without_path(runner) == [
            {"VIRTUAL_ENV": None, "ENV": "dev", ENV__BAKE_CONCURRENCY_BUDGET: "4"},
            {"VIRTUAL_ENV": None, ENV__BAKE_CONCURRENCY_BUDGET: "4"},
        ]

    def test_sub_bakebook_runs_with_its_own_venv_bin_first_on_path(
        self, project: Path, runners: dict[str, list[FakeRunner]]
    ) -> None:
        # as in a shell with the sub's venv active: uv's keyring and `python` come from there
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra", "apps/web"])

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        scripts = "Scripts" if sys.platform == "win32" else "bin"
        assert [str((task.env or {})["PATH"]).split(os.pathsep)[0] for task in runner.tasks] == [
            str(project / "infra" / ".venv" / scripts),
            str(project / "apps" / "web" / ".venv" / scripts),
        ]

    def test_bakefile_path_sub_bakebook_runs_that_file(
        self, project: Path, runners: dict[str, list[FakeRunner]]
    ) -> None:
        (project / "infra" / "tasks.py").write_text("")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra/tasks.py"])

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "-f", "tasks.py", "lint"]]


@pytest.mark.usefixtures("project")
class TestSubBakebooks:
    def test_glob_takes_folders_holding_a_bakefile_in_sorted_order(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=["apps/*", SubBakebook("infra", env_vars={"ENV": "dev"})],
        )

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "apps/web", "infra"]

    def test_names_are_the_rows_foreach_prints_for_a_step_to_plan_its_width(self) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*", "infra", "apps/web"])

        assert bakebook._sub_bakebook_names() == ("apps/api", "apps/web", "infra")

    def test_glob_entry_env_applies_to_every_match(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=[SubBakebook("apps/*", env_vars={"ENV": "dev"})],
        )

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert (
            envs_without_path(runner)
            == [{"VIRTUAL_ENV": None, "ENV": "dev", ENV__BAKE_CONCURRENCY_BUDGET: "4"}] * 2
        )

    def test_overlapping_entries_with_the_same_env_run_the_sub_bakebook_once(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=[
                SubBakebook("apps/*", env_vars={"ENV": "dev"}),
                SubBakebook("apps/web", env_vars={"ENV": "dev"}),
            ],
        )

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "apps/web"]

    def test_entries_reaching_one_sub_bakebook_with_different_env_fail_before_any_runner(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=["apps/*", SubBakebook("apps/web", env_vars={"ENV": "dev"})],
        )

        result = invoke(bakebook, ["foreach", "lint"])

        assert result.exit_code == 1
        assert strip_ansi(" ".join(result.output.split())) == (
            "✗ SubBakebook 'apps/web' is reached by entries 'apps/*' and 'apps/web' "
            "with different env_vars, envs or deploy_units"
        )
        assert runners["parallel"] == []

    @pytest.mark.parametrize("entry", ["missing", "apps", "nothing/*"])
    def test_entry_matching_no_bakefile_fails(
        self, runners: dict[str, list[FakeRunner]], entry: str
    ) -> None:
        result = invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=[entry]), ["foreach", "lint"]
        )

        assert result.exit_code == 1
        assert entry in result.output
        assert runners["parallel"] == []


@pytest.mark.usefixtures("project")
class TestFilters:
    def test_include_and_exclude_filter_sub_bakebook_paths(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"])

        invoke(
            bakebook,
            ["foreach", "--include", "apps/*", "--include", "infra", "--exclude", "*/web", "lint"],
        )

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "infra"]

    def test_filter_pattern_matching_no_sub_bakebook_fails(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"])

        result = invoke(bakebook, ["foreach", "--exclude", "infra", "lint"])

        assert result.exit_code == 1
        assert "infra" in result.output
        assert runners["parallel"] == []

    @pytest.mark.parametrize(
        ("flag", "selected"), [("--include", ["apps/api"]), ("--exclude", ["apps/web", "infra"])]
    )
    def test_filter_takes_the_last_path_segment_as_a_short_name(
        self, runners: dict[str, list[FakeRunner]], flag: str, selected: list[str]
    ) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"])

        result = invoke(bakebook, ["foreach", flag, "api", "lint"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == selected

    @pytest.mark.parametrize("flag", ["--include", "--exclude"])
    def test_filter_short_name_of_several_sub_bakebooks_fails_and_lists_their_paths(
        self, runners: dict[str, list[FakeRunner]], tmp_path: Path, flag: str
    ) -> None:
        folder = tmp_path / "libs" / "api"
        folder.mkdir(parents=True)
        (folder / "bakefile.py").write_text("")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "libs/*"])

        result = invoke(bakebook, ["foreach", flag, "api", "lint"])

        assert result.exit_code == 1
        assert strip_ansi(" ".join(result.output.split())) == (
            "✗ Filter 'api' matches several SubBakebooks: apps/api, libs/api. Use the full path"
        )
        assert runners["parallel"] == []

    def test_filter_full_path_wins_over_a_short_name(
        self, runners: dict[str, list[FakeRunner]], tmp_path: Path
    ) -> None:
        folder = tmp_path / "apps" / "infra"
        folder.mkdir(parents=True)
        (folder / "bakefile.py").write_text("")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"])

        result = invoke(bakebook, ["foreach", "--include", "infra", "lint"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["infra"]

    @pytest.mark.parametrize("flag", ["--include", "--exclude"])
    def test_filter_short_name_also_matching_outside_the_commands_set_fails(
        self, runners: dict[str, list[FakeRunner]], tmp_path: Path, flag: str
    ) -> None:
        folder = tmp_path / "apps" / "infra"
        folder.mkdir(parents=True)
        (folder / "bakefile.py").write_text("")
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={"lint": ForeachCommand(sub_bakebooks=["apps/*"])},
        )

        result = invoke(bakebook, ["foreach", flag, "infra", "lint"])

        assert result.exit_code == 1
        assert strip_ansi(" ".join(result.output.split())) == (
            "✗ Filter 'infra' also matches a SubBakebook this command does not cover: infra. "
            "Use the full path: apps/infra"
        )
        assert runners["parallel"] == []

    @pytest.mark.parametrize(
        ("flag", "selected"),
        [("--include", ["apps/infra"]), ("--exclude", ["apps/api", "apps/web"])],
    )
    def test_filter_full_path_in_the_commands_set_works_beside_the_same_name_outside(
        self, runners: dict[str, list[FakeRunner]], tmp_path: Path, flag: str, selected: list[str]
    ) -> None:
        folder = tmp_path / "apps" / "infra"
        folder.mkdir(parents=True)
        (folder / "bakefile.py").write_text("")
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={"lint": ForeachCommand(sub_bakebooks=["apps/*"])},
        )

        result = invoke(bakebook, ["foreach", flag, "apps/infra", "lint"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == selected


def started(runner: FakeRunner) -> list[str]:
    return [task.name for task in runner.tasks if not task.skip]


def skipped(runner: FakeRunner) -> dict[str, str]:
    return {task.name: task.skip for task in runner.tasks if task.skip}


ENVS = [SubBakebook("apps/*", envs=["d", "d1"]), SubBakebook("infra", envs=["d", "n", "p"])]


@pytest.mark.usefixtures("project")
class TestEnvFilter:
    @pytest.fixture(autouse=True)
    def no_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ENV", raising=False)
        monkeypatch.delenv("STAGE", raising=False)

    def test_sub_bakebook_without_the_env_is_skipped_and_the_rest_start(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "d1")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        result = invoke(bakebook, ["foreach", "deploy"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert started(runner) == ["apps/api", "apps/web"]
        assert skipped(runner) == {"infra": "no Env d1"}

    def test_entry_without_envs_runs_for_every_env(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "p")
        bakebook = MetaBakebook(
            foreach_commands=DECLARED, sub_bakebooks=["apps/*", SubBakebook("infra", envs=["d"])]
        )

        invoke(bakebook, ["foreach", "deploy"])

        (runner,) = runners["parallel"]
        assert started(runner) == ["apps/api", "apps/web"]
        assert skipped(runner) == {"infra": "no Env p"}

    @pytest.mark.parametrize("value", [None, ""])
    def test_unset_or_empty_env_skips_nothing(
        self,
        runners: dict[str, list[FakeRunner]],
        monkeypatch: pytest.MonkeyPatch,
        value: str | None,
    ) -> None:
        if value is not None:
            monkeypatch.setenv("ENV", value)
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        invoke(bakebook, ["foreach", "deploy"])

        (runner,) = runners["parallel"]
        assert started(runner) == ["apps/api", "apps/web", "infra"]

    def test_env_var_name_names_the_variable_the_filter_reads(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "d1")
        monkeypatch.setenv("STAGE", "p")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS, env_var_name="STAGE")

        invoke(bakebook, ["foreach", "deploy"])

        (runner,) = runners["parallel"]
        assert started(runner) == ["infra"]
        assert skipped(runner) == {"apps/api": "no Env p", "apps/web": "no Env p"}

    def test_every_selected_sub_bakebook_skipped_fails_before_any_runner(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "dl")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        result = invoke(bakebook, ["foreach", "deploy"])

        assert result.exit_code == 1
        assert strip_ansi(" ".join(result.output.split())) == (
            "✗ No SubBakebook to run offers Env 'dl'. Declared Envs: d, d1, n, p"
        )
        assert runners["parallel"] == []

    def test_every_selected_sub_bakebook_skipped_lists_only_their_declared_envs(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "x")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        result = invoke(bakebook, ["foreach", "--include", "infra", "deploy"])

        assert result.exit_code == 1
        assert strip_ansi(" ".join(result.output.split())) == (
            "✗ No SubBakebook to run offers Env 'x'. Declared Envs: d, n, p"
        )
        assert runners["parallel"] == []

    def test_filter_counts_only_sub_bakebooks_the_include_selected(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "d1")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        excluded = invoke(bakebook, ["foreach", "--exclude", "apps/*", "deploy"])
        included = invoke(bakebook, ["foreach", "--include", "apps/web", "deploy"])

        assert included.exit_code == 0, included.output
        assert excluded.exit_code == 1
        assert "Env 'd1'" in excluded.output
        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/web"]
        assert skipped(runner) == {}

    def test_filter_counts_only_a_foreach_commands_own_sub_bakebooks(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "d1")
        bakebook = MetaBakebook(
            foreach_commands={"deploy": ForeachCommand(sub_bakebooks=["infra"])},
            sub_bakebooks=ENVS,
        )

        result = invoke(bakebook, ["foreach", "deploy"])

        assert result.exit_code == 1
        assert "Env 'd1'" in result.output
        assert runners["parallel"] == []

    def test_dry_run_still_skips_sub_bakebooks_without_the_env(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "d1")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        invoke(bakebook, ["foreach", "deploy"], ctx=context(dry_run=True))

        (runner,) = runners["parallel"]
        assert started(runner) == ["apps/api", "apps/web"]
        assert skipped(runner) == {"infra": "no Env d1"}

    def test_budget_is_shared_only_among_sub_bakebooks_that_start(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "d1")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=ENVS)

        invoke(bakebook, ["foreach", "deploy"])

        (runner,) = runners["parallel"]
        assert runner.kwargs["max_workers"] == 2

    def test_entry_declaring_envs_and_setting_the_env_variable_fails_at_load(self) -> None:
        with pytest.raises(ValidationError, match=r"'infra'.*'ENV'"):
            MetaBakebook(sub_bakebooks=[SubBakebook("infra", env_vars={"ENV": "d"}, envs=["d"])])

    def test_entry_setting_another_env_variable_name_loads(self) -> None:
        MetaBakebook(
            sub_bakebooks=[SubBakebook("infra", env_vars={"ENV": "d"}, envs=["d"])],
            env_var_name="STAGE",
        )

    def test_entries_reaching_one_sub_bakebook_with_different_envs_fail_before_any_runner(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=[SubBakebook("apps/*", envs=["d"]), SubBakebook("apps/web", envs=["p"])],
        )

        result = invoke(bakebook, ["foreach", "lint"])

        assert result.exit_code == 1
        assert strip_ansi(" ".join(result.output.split())) == (
            "✗ SubBakebook 'apps/web' is reached by entries 'apps/*' and 'apps/web' "
            "with different env_vars, envs or deploy_units"
        )
        assert runners["parallel"] == []

    @pytest.mark.usefixtures("runners")
    def test_same_envs_as_a_list_or_a_tuple_reach_one_sub_bakebook(self) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=[
                SubBakebook("apps/*", envs=["d", "p"]),
                SubBakebook("apps/web", envs=("d", "p")),
            ],
        )

        result = invoke(bakebook, ["foreach", "lint"])

        assert result.exit_code == 0, result.output


@pytest.mark.usefixtures("project")
class TestDeployUnits:
    @pytest.fixture(autouse=True)
    def git_root(self, project: Path) -> None:
        (project / ".git").mkdir()

    def test_each_sub_bakebook_declares_its_folder_from_the_git_root(self) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*", "infra"])

        assert bakebook._get_sub_deploy_units() == {"apps/api", "apps/web", "infra"}

    def test_an_entry_s_deploy_units_replace_the_folder_of_each_match(self) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=[SubBakebook("apps/*", deploy_units=["api", "worker"]), "infra"]
        )

        assert bakebook._get_sub_deploy_units() == {"api", "worker", "infra"}

    def test_a_root_below_the_git_root_declares_folders_from_the_git_root(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(project / "apps")

        bakebook = MetaBakebook(sub_bakebooks=["*"])

        assert bakebook._get_sub_deploy_units() == {"apps/api", "apps/web"}

    def test_a_bakefile_at_the_git_root_declares_no_folder(self, project: Path) -> None:
        (project / "other.py").write_text("")

        bakebook = MetaBakebook(sub_bakebooks=["other.py", "infra"])

        assert bakebook._get_sub_deploy_units() == {"infra"}

    def test_each_run_gets_the_units_declared_for_it(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=["apps/web", SubBakebook("apps/api", deploy_units=["api", "worker"])],
        )

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert {
            task.name: (task.env or {})[ENV__BAKE_DECLARED_DEPLOY_UNITS] for task in runner.tasks
        } == {
            "apps/web": "apps/web",
            "apps/api": "api,worker",
        }

    def test_entries_reaching_one_sub_bakebook_with_different_units_fail(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=["apps/*", SubBakebook("apps/web", deploy_units=["web"])],
        )

        result = invoke(bakebook, ["foreach", "lint"])

        assert result.exit_code == 1
        assert "with different env_vars, envs or deploy_units" in " ".join(result.output.split())
        assert runners["parallel"] == []

    def test_same_units_as_a_list_or_a_tuple_reach_one_sub_bakebook(self) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=[
                SubBakebook("apps/*", deploy_units=["a"]),
                SubBakebook("apps/web", deploy_units=("a",)),
            ]
        )

        assert bakebook._get_sub_deploy_units() == {"a"}


def test_sub_bakebook_takes_no_env_alias_of_env_vars() -> None:
    with pytest.raises(TypeError, match=r"^SubBakebook takes no 'env'\. Use 'env_vars'$"):
        SubBakebook("infra", env={"ENV": "dev"})  # ty: ignore[unknown-argument]


@pytest.mark.usefixtures("project")
class TestRunner:
    def test_concurrency_1_runs_sub_bakebooks_one_at_a_time(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]),
            ["foreach", "--concurrency", "1", "lint"],
        )

        assert runners["parallel"] == []
        (runner,) = runners["sequential"]
        assert runner.kwargs["fail_fast"] is True

    def test_subclass_sets_the_default_concurrency(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class LayersBakebook(MetaBakebook):
            foreach_concurrency: int = 1

        invoke(
            LayersBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]), ["foreach", "lint"]
        )
        invoke(
            LayersBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]),
            ["foreach", "-c", "3", "lint"],
        )

        assert len(runners["sequential"]) == 1
        (runner,) = runners["parallel"]
        assert runner.kwargs["max_workers"] == 2

    def test_no_fail_fast_starts_the_remaining_sub_bakebooks_after_a_failure(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]),
            ["foreach", "--no-fail-fast", "lint"],
        )
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]),
            ["foreach", "--fail-fast", "lint"],
        )

        keeps_going, stops = runners["parallel"]
        assert keeps_going.kwargs["fail_fast"] is False
        assert stops.kwargs["fail_fast"] is True

    def test_keep_going_is_no_longer_a_flag(self, runners: dict[str, list[FakeRunner]]) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"])

        result = invoke(bakebook, ["foreach", "--keep-going", "lint"])

        assert result.exit_code != 0
        assert runners["parallel"] == []

    def test_dry_run_starts_each_sub_bakebook_as_its_own_dry_run(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"])

        result = invoke(bakebook, ["foreach", "lint", "--fix"], ctx=context(dry_run=True))

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "apps/api", "-n", "lint", "--fix"],
            ["bake", "-C", "apps/web", "-n", "lint", "--fix"],
        ]
        assert runner.kwargs.get("dry_run", False) is False

    def test_without_a_dry_run_no_sub_bakebook_gets_the_dry_run_flag(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"])

        result = invoke(bakebook, ["foreach", "lint"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert all("-n" not in command for command in commands(runner))
        assert runner.kwargs.get("dry_run", False) is False

    def test_mixes_into_a_root_space(self, runners: dict[str, list[FakeRunner]]) -> None:
        class RootSpace(BaseSpace, MetaBakebook):
            pass

        result = invoke(
            RootSpace(foreach_commands=DECLARED, sub_bakebooks=["infra"]), ["foreach", "lint"]
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "lint"]]


@pytest.mark.usefixtures("project")
class TestForeachStep:
    def test_another_command_runs_a_batch_through_foreach(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class RootBakebook(MetaBakebook):
            @command()
            def update_all(self) -> None:
                self._foreach(["update", "-ff"], exclude=["apps/web"], fail_fast=False)

        result = invoke(
            RootBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"]),
            ["update-all"],
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "apps/api", "update", "-ff"],
            ["bake", "-C", "infra", "update", "-ff"],
        ]
        assert runner.kwargs["fail_fast"] is False
        assert runner.kwargs["show_summary"] is True

    @pytest.mark.parametrize(("concurrency", "kind"), [(0, "parallel"), (1, "sequential")])
    def test_a_batch_inside_a_step_leaves_the_result_to_that_step(
        self, runners: dict[str, list[FakeRunner]], concurrency: int, kind: str
    ) -> None:
        class RootBakebook(MetaBakebook):
            @command()
            def update_all(self) -> None:
                # as a step of a stepped command runs it
                with self.ctx.step("examples-update", collapse=True):
                    self._foreach(["update", "-ff"], concurrency=concurrency)

        result = invoke(
            RootBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]), ["update-all"]
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners[kind]
        # a second tally under the step's row would read as a second run
        assert runner.kwargs["show_summary"] is False

    def test_step_uses_the_default_concurrency_and_the_dry_run(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class LayersBakebook(MetaBakebook):
            foreach_concurrency: int = 1

            @command()
            def lint_all(self) -> None:
                self._foreach(["lint"])

        result = invoke(
            LayersBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]),
            ["lint-all"],
            ctx=context(dry_run=True),
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners["sequential"]
        assert commands(runner) == [
            ["bake", "-C", "apps/api", "-n", "lint"],
            ["bake", "-C", "apps/web", "-n", "lint"],
        ]
        assert runner.kwargs.get("dry_run", False) is False
        assert runner.kwargs["fail_fast"] is True


@pytest.mark.usefixtures("project")
class TestForeachCommands:
    def test_command_in_the_table_gets_its_default_arguments(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"], foreach_commands={"update": ForeachCommand(args=["-ff"])}
        )

        result = invoke(bakebook, ["foreach", "update"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "update", "-ff"]]

    def test_arguments_from_the_user_replace_the_default_arguments_whole(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"], foreach_commands={"update": ForeachCommand(args=["-ff"])}
        )

        invoke(bakebook, ["foreach", "update", "-f"])

        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "update", "-f"]]

    @pytest.mark.parametrize(
        ("typed", "expected"),
        [(["--plan"], ["-ff", "--plan"]), (["-f", "--plan"], ["-f", "--plan"])],
    )
    def test_plan_shows_the_arguments_the_run_without_it_would_use(
        self, runners: dict[str, list[FakeRunner]], typed: list[str], expected: list[str]
    ) -> None:
        class RootBakebook(MetaBakebook):
            @command()
            def update_all(self) -> None:
                self._foreach(["update", *typed])

        bakebook = RootBakebook(
            sub_bakebooks=["infra"], foreach_commands={"update": ForeachCommand(args=["-ff"])}
        )

        for args in (["foreach", "update", *typed], ["update-all"]):
            result = invoke(bakebook, args)
            assert result.exit_code == 0, result.output

        assert [commands(runner) for runner in runners["parallel"]] == [
            [["bake", "-C", "infra", "update", *expected]]
        ] * 2

    def test_command_in_the_table_gets_its_default_concurrency(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*"],
            foreach_commands={"lint": ForeachCommand(concurrency=1), "test": ForeachCommand()},
        )

        invoke(bakebook, ["foreach", "lint"])
        invoke(bakebook, ["foreach", "test"])
        invoke(bakebook, ["foreach", "-c", "0", "lint"])

        assert len(runners["sequential"]) == 1
        assert len(runners["parallel"]) == 2

    def test_table_entry_without_a_concurrency_uses_the_default_concurrency(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class LayersBakebook(MetaBakebook):
            foreach_concurrency: int = 1

        bakebook = LayersBakebook(
            sub_bakebooks=["apps/*"], foreach_commands={"update": ForeachCommand(args=["-ff"])}
        )

        invoke(bakebook, ["foreach", "update"])

        assert runners["parallel"] == []
        assert len(runners["sequential"]) == 1

    def test_subclass_declares_the_table(self, runners: dict[str, list[FakeRunner]]) -> None:
        class RootBakebook(MetaBakebook):
            foreach_commands: Mapping[str, ForeachCommand] = {
                "update": ForeachCommand(args=["-ff"], concurrency=1)
            }

            @command()
            def update_all(self) -> None:
                self._foreach(["update"])

        invoke(RootBakebook(sub_bakebooks=["infra"]), ["update-all"])

        (runner,) = runners["sequential"]
        assert commands(runner) == [["bake", "-C", "infra", "update", "-ff"]]


@pytest.mark.usefixtures("project")
class TestAllowList:
    def test_undeclared_command_fails_before_any_runner_and_lists_the_declared_ones(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*"],
            foreach_commands={"update": ForeachCommand(args=["-ff"]), "hello": ForeachCommand()},
        )

        result = invoke(bakebook, ["foreach", "helo"])

        assert result.exit_code == 2
        assert "helo" in result.output
        assert "update" in result.output
        assert "hello" in result.output
        assert runners == {"parallel": [], "sequential": []}

    def test_empty_table_says_none_are_declared(self, runners: dict[str, list[FakeRunner]]) -> None:
        result = invoke(MetaBakebook(sub_bakebooks=["apps/*"]), ["foreach", "lint"])

        assert result.exit_code == 2
        assert "none declared" in result.output
        assert runners == {"parallel": [], "sequential": []}

    def test_foreach_step_rejects_an_undeclared_command(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class RootBakebook(MetaBakebook):
            foreach_commands: Mapping[str, ForeachCommand] = {"update": ForeachCommand()}

            @command()
            def lint_all(self) -> None:
                self._foreach(["lint"])

        result = invoke(RootBakebook(sub_bakebooks=["apps/*"]), ["lint-all"])

        assert result.exit_code == 1
        assert "lint" in result.output
        assert "update" in result.output
        assert runners == {"parallel": [], "sequential": []}


@pytest.mark.usefixtures("project")
class TestVerbose:
    def test_verbose_shows_passing_output(self, runners: dict[str, list[FakeRunner]]) -> None:
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"])

        invoke(bakebook, ["foreach", "lint"])
        result = invoke(bakebook, ["foreach", "-v", "lint"])

        assert result.exit_code == 0, result.output
        quiet, verbose = runners["parallel"]
        assert quiet.kwargs.get("show_success_output", False) is False
        assert verbose.kwargs["show_success_output"] is True

    def test_verbose_appends_v_only_to_a_command_declared_verbose(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"],
            foreach_commands={
                "update": ForeachCommand(args=["-ff"], verbose=True),
                "hello": ForeachCommand(),
            },
        )

        invoke(bakebook, ["foreach", "-v", "update"])
        invoke(bakebook, ["foreach", "--verbose", "update", "-f"])
        invoke(bakebook, ["foreach", "-v", "hello"])
        invoke(bakebook, ["foreach", "update"])

        assert [commands(runner) for runner in runners["parallel"]] == [
            [["bake", "-C", "infra", "update", "-ff", "-v"]],
            [["bake", "-C", "infra", "update", "-f", "-v"]],
            [["bake", "-C", "infra", "hello"]],
            [["bake", "-C", "infra", "update", "-ff"]],
        ]

    def test_verbose_one_at_a_time_inside_a_step_keeps_passing_output(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class RootBakebook(MetaBakebook):
            @command()
            def lint_all(self) -> None:
                with self.ctx.override_show_output(True), self.ctx.step("lint", collapse=True):
                    self._foreach(["lint"], concurrency=1)

        result = invoke(
            RootBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]), ["lint-all"]
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners["sequential"]
        assert runner.kwargs["stream"] is False
        assert runner.kwargs["show_success_output"] is True

    def test_stepped_command_verbose_reaches_a_foreach_inside_a_step(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class RootSpace(BaseSpace, MetaBakebook):
            def _get_lint_steps(self, **_: object) -> LintSteps:
                return lint_steps(
                    {
                        "examples": LintStep(
                            lambda: self._foreach(["update"]), tier="fast", at="check"
                        )
                    }
                )

        bakebook = RootSpace(
            sub_bakebooks=["infra"], foreach_commands={"update": ForeachCommand(verbose=True)}
        )

        quiet = invoke(bakebook, ["lint"])
        verbose = invoke(bakebook, ["lint", "-v"])

        assert quiet.exit_code == 0, quiet.output
        assert verbose.exit_code == 0, verbose.output
        folded, unfolded = runners["parallel"]
        assert folded.kwargs.get("show_success_output", False) is False
        assert commands(folded) == [["bake", "-C", "infra", "update"]]
        assert unfolded.kwargs["show_success_output"] is True
        assert commands(unfolded) == [["bake", "-C", "infra", "update", "-v"]]


@pytest.mark.usefixtures("project")
class TestForeachCommandSubBakebooks:
    def test_command_limited_to_some_sub_bakebooks_runs_only_there(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={
                "build": ForeachCommand(sub_bakebooks=["apps/web", "infra"]),
                "lint": ForeachCommand(),
            },
        )

        invoke(bakebook, ["foreach", "build"])
        invoke(bakebook, ["foreach", "lint"])

        build, lint = runners["parallel"]
        assert [task.name for task in build.tasks] == ["apps/web", "infra"]
        assert [task.name for task in lint.tasks] == ["apps/api", "apps/web", "infra"]

    def test_glob_entry_takes_every_matching_sub_bakebook(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={"build": ForeachCommand(sub_bakebooks=["apps/*"])},
        )

        invoke(bakebook, ["foreach", "build"])

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "apps/web"]

    @pytest.mark.parametrize("entry", ["services/web", "apps/web/nested", "infra/*"])
    def test_entry_outside_the_meta_bakebooks_sub_bakebooks_fails_at_load(self, entry: str) -> None:
        with pytest.raises(ValidationError, match=re.escape(repr(entry))):
            MetaBakebook(
                sub_bakebooks=["apps/*", "infra"],
                foreach_commands={"build": ForeachCommand(sub_bakebooks=[entry])},
            )

    def test_subclass_table_entry_outside_fails_at_load(self) -> None:
        class RootBakebook(MetaBakebook):
            foreach_commands: Mapping[str, ForeachCommand] = {
                "build": ForeachCommand(sub_bakebooks=["services/web"])
            }

        with pytest.raises(ValidationError, match="'services/web'"):
            RootBakebook(sub_bakebooks=["apps/*"])

    def test_entry_inside_a_glob_that_matches_no_sub_bakebook_fails_before_any_runner(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={"build": ForeachCommand(sub_bakebooks=["apps/web", "apps/nope"])},
        )

        result = invoke(bakebook, ["foreach", "build"])

        assert result.exit_code == 1
        assert "'apps/nope'" in result.output
        assert runners == {"parallel": [], "sequential": []}

    def test_include_and_exclude_narrow_within_the_commands_sub_bakebooks(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={"build": ForeachCommand(sub_bakebooks=["apps/*"])},
        )

        invoke(bakebook, ["foreach", "--include", "*", "--exclude", "*/api", "build"])

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/web"]

    def test_filter_matching_nothing_in_the_commands_set_fails(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={"build": ForeachCommand(sub_bakebooks=["apps/*"])},
        )

        result = invoke(bakebook, ["foreach", "--include", "infra", "build"])

        assert result.exit_code == 1
        assert "infra" in result.output
        assert runners == {"parallel": [], "sequential": []}

    def test_foreach_step_runs_only_in_the_commands_sub_bakebooks(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class RootBakebook(MetaBakebook):
            foreach_commands: Mapping[str, ForeachCommand] = {
                "build": ForeachCommand(sub_bakebooks=["infra"])
            }

            @command()
            def build_all(self) -> None:
                self._foreach(["build"])

        invoke(RootBakebook(sub_bakebooks=["apps/*", "infra"]), ["build-all"])

        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "build"]]


def help_text(bakebook: MetaBakebook, args: list[str]) -> str:
    result = invoke(bakebook, args)
    assert result.exit_code == 0, result.output
    return " ".join(strip_ansi(result.output).split())


@pytest.mark.usefixtures("project")
class TestForeachGroupHelp:
    def test_lists_each_command_with_its_help_or_a_summary(self) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={
                "update": ForeachCommand(args=["-ff"], concurrency=1, verbose=True),
                "build": ForeachCommand(sub_bakebooks=["apps/web", "infra"]),
                "hello": ForeachCommand(args=["--loud"], help="Greet from each example"),
            },
        )

        text = help_text(bakebook, ["foreach", "--help"])

        assert text.endswith(
            "Commands update update -ff; verbose build build; in apps/web, infra "
            "hello Greet from each example SubBakebooks apps/api apps/web infra"
        )

    def test_lists_the_resolved_sub_bakebook_paths_last(self) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*", "infra/bakefile.py"])

        text = help_text(bakebook, ["foreach", "--help"])

        assert text.endswith(" SubBakebooks apps/api apps/web infra")

    def test_entry_matching_no_bakefile_is_shown_as_matching_nothing(self) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["infra", "services/*"])

        text = help_text(bakebook, ["foreach", "--help"])

        assert text.endswith(" SubBakebooks infra services/* (matches nothing)")

    def test_empty_table_shows_none_declared(self) -> None:
        text = help_text(MetaBakebook(sub_bakebooks=["apps/*"]), ["foreach", "--help"])

        assert "Foreach commands: none declared" in text
        assert " Commands " not in text

    def test_says_how_to_run_every_sub_bakebook_in_one_env(self) -> None:
        text = help_text(MetaBakebook(sub_bakebooks=["apps/*"]), ["foreach", "--help"])

        assert "Run every SubBakebook in one Env: ENV=p bake foreach deploy" in text

    def test_one_env_line_names_the_env_var_name(self) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*"], env_var_name="STAGE")

        assert "STAGE=p bake foreach deploy" in help_text(bakebook, ["foreach", "--help"])

    def test_without_rich_lists_the_commands_and_paths_as_plain_text(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("typer.core.HAS_RICH", False)
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*"], foreach_commands={"update": ForeachCommand(args=["-ff"])}
        )

        result = invoke(bakebook, ["foreach", "--help"])

        assert result.exit_code == 0, result.output
        assert "│" not in result.output
        assert re.search(r"Commands:\n\s+update\s+update -ff\n", result.output)
        assert re.search(r"SubBakebooks:\n\s+apps/api\n\s+apps/web\n", result.output)


@pytest.mark.usefixtures("project")
class TestForeachCommandHelp:
    def test_shows_the_commands_help_defaults_concurrency_sub_bakebooks_and_verbose(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*", "infra"],
            foreach_commands={
                "update": ForeachCommand(
                    args=["-ff"],
                    concurrency=1,
                    sub_bakebooks=["apps/web"],
                    verbose=True,
                    help="Update every example",
                )
            },
        )

        text = help_text(bakebook, ["foreach", "update", "--help"])

        assert "foreach update [OPTIONS] [ARGS]..." in text
        assert "Update every example" in text
        assert "Default arguments: -ff" in text
        assert "Concurrency: 1" in text
        assert "SubBakebooks: apps/web" in text
        assert "Verbose: yes" in text
        assert "Arguments typed after the command replace its default arguments whole" in text
        assert "--plan alone keeps them" in text
        assert runners == {"parallel": [], "sequential": []}

    def test_plain_command_shows_its_defaults_and_no_concurrency(self) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"], foreach_commands={"hello": ForeachCommand()}
        )

        text = help_text(bakebook, ["foreach", "hello", "--help"])

        assert "Default arguments: none" in text
        assert "Concurrency" not in text
        assert "SubBakebooks: all" in text
        assert "Verbose: no" in text

    def test_help_after_a_double_dash_reaches_the_sub_bakebooks(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"], foreach_commands={"update": ForeachCommand(args=["-ff"])}
        )

        result = invoke(bakebook, ["foreach", "update", "--", "--help"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "update", "--help"]]


@pytest.mark.usefixtures("project")
class TestConcurrencyBudget:
    @pytest.mark.parametrize(
        ("cpus", "flags", "at_once", "budget"),
        [
            (8, [], 3, "2"),
            (2, [], 2, "1"),
            (8, ["-c", "0"], 3, "2"),
            (2, ["-c", "7"], 3, "2"),
            (8, ["-c", "2"], 2, "1"),
        ],
    )
    def test_budget_is_shared_between_the_sub_bakebooks_running_at_once(
        self,
        runners: dict[str, list[FakeRunner]],
        monkeypatch: pytest.MonkeyPatch,
        cpus: int,
        flags: list[str],
        at_once: int,
        budget: str,
    ) -> None:
        monkeypatch.setattr(os, "process_cpu_count", lambda: cpus, raising=False)
        monkeypatch.setattr(os, "cpu_count", lambda: cpus)
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"])

        invoke(bakebook, ["foreach", *flags, "lint"])

        (runner,) = runners["parallel"]
        assert runner.kwargs["max_workers"] == at_once
        assert budgets(runner) == [budget] * 3

    def test_a_single_sub_bakebook_gets_the_whole_budget(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]), ["foreach", "lint"]
        )

        (runner,) = runners["parallel"]
        assert budgets(runner) == ["8"]

    def test_one_at_a_time_gives_each_sub_bakebook_a_budget_of_1(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*"]),
            ["foreach", "-c", "1", "lint"],
        )

        (runner,) = runners["sequential"]
        assert budgets(runner) == ["1", "1"]

    def test_auto_concurrency_inside_another_foreach_takes_the_budget_it_was_given(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(ENV__BAKE_CONCURRENCY_BUDGET, "4")
        bakebook = MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"])

        invoke(bakebook, ["foreach", "lint"])
        invoke(bakebook, ["foreach", "-c", "6", "lint"])

        auto, explicit = runners["parallel"]
        assert (auto.kwargs["max_workers"], budgets(auto)) == (3, ["1"] * 3)
        assert (explicit.kwargs["max_workers"], budgets(explicit)) == (3, ["2"] * 3)

    def test_budget_of_a_sub_bakebook_overrides_one_in_its_env(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            foreach_commands=DECLARED,
            sub_bakebooks=[SubBakebook("infra", env_vars={ENV__BAKE_CONCURRENCY_BUDGET: "99"})],
        )

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert budgets(runner) == ["8"]

    def test_negative_concurrency_is_an_error(self, runners: dict[str, list[FakeRunner]]) -> None:
        result = invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]),
            ["foreach", "-c", "-1", "lint"],
        )

        assert result.exit_code != 0
        assert runners["parallel"] == []


def lint_args(
    fix: Annotated[bool, typer.Option("--fix/--no-fix", help="Fix what lint finds")] = True,
) -> list[str]:
    return [*(["--fix"] if fix else []), "-s", "--tier", "slow"]


LINT_WITH_OPTIONS = {"lint": ForeachCommand(args=lint_args)}


@pytest.mark.usefixtures("project")
class TestForeachCommandOptions:
    @pytest.mark.parametrize(
        ("typed", "expected"),
        [([], ["--fix", "-s", "--tier", "slow"]), (["--no-fix"], ["-s", "--tier", "slow"])],
    )
    def test_function_builds_the_sub_bakebook_arguments_from_the_options_typed(
        self, runners: dict[str, list[FakeRunner]], typed: list[str], expected: list[str]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*"], foreach_commands=LINT_WITH_OPTIONS)

        result = invoke(bakebook, ["foreach", "lint", *typed])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "apps/api", "lint", *expected],
            ["bake", "-C", "apps/web", "lint", *expected],
        ]

    @pytest.mark.parametrize("typed", [["--tier", "fast"], ["src"]])
    def test_anything_the_function_does_not_declare_is_a_usage_error_before_any_runner(
        self, runners: dict[str, list[FakeRunner]], typed: list[str]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*"], foreach_commands=LINT_WITH_OPTIONS)

        result = invoke(bakebook, ["foreach", "lint", *typed])

        assert result.exit_code == 2
        assert runners == {"parallel": [], "sequential": []}

    def test_verbose_appends_v_after_what_the_function_returns(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"],
            foreach_commands={"lint": ForeachCommand(args=lint_args, verbose=True)},
        )

        result = invoke(bakebook, ["foreach", "-v", "lint", "--no-fix"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "lint", "-s", "--tier", "slow", "-v"]]

    @pytest.mark.parametrize(
        ("args", "expected"),
        [(["lint"], ["--fix", "-s", "--tier", "slow"]), (["lint", "--quick"], ["--quick"])],
    )
    def test_foreach_step_runs_the_function_defaults_or_the_arguments_as_written(
        self, runners: dict[str, list[FakeRunner]], args: list[str], expected: list[str]
    ) -> None:
        class RootBakebook(MetaBakebook):
            @command()
            def lint_all(self) -> None:
                self._foreach(args)

        result = invoke(
            RootBakebook(sub_bakebooks=["infra"], foreach_commands=LINT_WITH_OPTIONS),
            ["lint-all"],
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "lint", *expected]]

    def test_help_lists_the_functions_options_and_no_default_arguments(self) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["infra"],
            foreach_commands={"lint": ForeachCommand(args=lint_args, concurrency=1)},
        )

        text = help_text(bakebook, ["foreach", "lint", "--help"])

        assert "foreach lint [OPTIONS]" in text
        assert "[ARGS]" not in text
        assert re.search(r"Options --fix --no-fix .*Fix what lint finds \[default: fix\]", text)
        assert "Concurrency: 1" in text
        assert "SubBakebooks: all" in text
        assert "Default arguments" not in text
        assert "replace its default arguments" not in text

    def test_group_help_summarises_the_command_without_a_default_argument_line(self) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=["apps/*"],
            foreach_commands={"lint": ForeachCommand(args=lint_args, sub_bakebooks=["apps/web"])},
        )

        text = help_text(bakebook, ["foreach", "--help"])

        assert "Commands lint lint [OPTIONS]; in apps/web SubBakebooks" in text


def _report_lint(summary: RunSummary) -> None:
    summary.warning("lock is stale")
    summary.warning("2 issues", under="ty")
    summary.tally("lint", StepsResult(passed=["ruff"], warned=["ty"], failed=[("mypy", 2)]))


def _report_passed(summary: RunSummary) -> None:
    summary.tally("lint", StepsResult(passed=["ruff", "ty"]))


def _report_nothing(summary: RunSummary) -> None:
    pass


def _report_warned_step(summary: RunSummary) -> None:
    summary.tally("lint", StepsResult(passed=["ruff"], warned=["ty"]))


def _report_warning(summary: RunSummary) -> None:
    summary.warning("lock is stale")


class HandingRunner(FakeRunner):
    # each SubBakebook named here hands over what it reported, as a real bake does
    reports: Mapping[str, Callable[[RunSummary], None]] = {}
    exit_codes: Mapping[str, int] = {}
    raises: BaseException | None = None

    def run(self) -> None:
        for task in self.tasks:
            if task.name in self.reports:
                summary = RunSummary()
                self.reports[task.name](summary)
                summary.write(Path(str((task.env or {})[ENV__BAKE_RUN_SUMMARY_FILE])))
            code = self.exit_codes.get(task.name, 0)
            self.completed.append(
                CompletedCliTask(task, subprocess.CompletedProcess(task.command, code))
            )
        if self.raises is not None:
            raise self.raises


@pytest.fixture
def handing(monkeypatch: pytest.MonkeyPatch) -> type[HandingRunner]:
    fake = type("ParallelCliTaskRunner", (HandingRunner,), {"calls": []})
    monkeypatch.setattr("bakelib.bakebooks.meta.bakebook.ParallelCliTaskRunner", fake)
    return fake


def summary_lines(ctx: Context) -> list[str]:
    return [Text.from_markup(entry.message).plain for entry in ctx.summary.entries]


@pytest.mark.usefixtures("project")
class TestRollUp:
    def test_each_sub_bakebook_gets_its_own_summary_file(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["apps/*", "infra"]),
            [
                "foreach",
                "lint",
            ],
        )

        (runner,) = runners["parallel"]
        files = [(task.env or {}).get(ENV__BAKE_RUN_SUMMARY_FILE) for task in runner.tasks]
        assert all(files)
        assert len(set(files)) == 3

    def test_the_root_gathers_each_sub_bakebook_summary_under_its_path_in_order(
        self, handing: type[HandingRunner]
    ) -> None:
        handing.reports = {
            "infra": _report_lint,
            "apps/web": _report_passed,
            "apps/api": _report_lint,
        }
        ctx = context()

        result = invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra", "apps/*"]),
            ["foreach", "lint"],
            ctx=ctx,
        )

        assert result.exit_code == 0, result.output
        lines = summary_lines(ctx)
        assert [line.split("\n")[0].split("  ")[0] for line in lines] == [
            "infra: lock is stale",
            "2 issues",
            "infra: lint",
            "apps/api: lock is stale",
            "2 issues",
            "apps/api: lint",
        ]
        tally = lines[2].split("\n")
        assert "1 passed, 1 warned, 1 failed" in tally[0]
        assert [line.strip() for line in tally[1:]] == [
            f"{MARKS.fail} mypy (exit 2)",
            f"{MARKS.warn} ty",
        ]
        assert [entry.under for entry in ctx.summary.entries] == [
            None,
            "infra: ty",
            None,
            None,
            "apps/api: ty",
            None,
        ]

    @pytest.mark.parametrize(
        "raises", [typer.Exit(1), KeyboardInterrupt()], ids=["failed", "ctrl-c"]
    )
    def test_the_root_gathers_the_summaries_when_the_run_fails(
        self, handing: type[HandingRunner], raises: BaseException
    ) -> None:
        handing.reports = {"infra": _report_lint}
        handing.raises = raises
        ctx = context()

        result = invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]),
            ["foreach", "lint"],
            ctx=ctx,
        )

        assert result.exit_code != 0
        assert summary_lines(ctx)[0] == "infra: lock is stale"

    def test_a_sub_bakebook_that_failed_outside_a_step_gets_an_error_naming_its_path(
        self, handing: type[HandingRunner]
    ) -> None:
        handing.reports = {"infra": _report_passed, "apps/web": _report_nothing}
        handing.exit_codes = {"infra": 3, "apps/web": 1}
        handing.raises = typer.Exit(1)
        ctx = context()

        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra", "apps/web"]),
            ["foreach", "lint"],
            ctx=ctx,
        )

        assert [(e.severity, e.message) for e in ctx.summary.entries] == [
            ("error", "infra: lint failed (exit 3)"),
            ("error", "apps/web: lint failed (exit 1)"),
        ]

    def test_a_sub_bakebook_with_a_failed_step_gets_no_extra_error(
        self, handing: type[HandingRunner]
    ) -> None:
        handing.reports = {"infra": _report_lint}
        handing.exit_codes = {"infra": 1}
        handing.raises = typer.Exit(1)
        ctx = context()

        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]),
            ["foreach", "lint"],
            ctx=ctx,
        )

        assert not any("failed (exit" in line for line in summary_lines(ctx))

    def test_a_sub_bakebook_without_a_summary_file_adds_nothing(
        self, handing: type[HandingRunner]
    ) -> None:
        handing.exit_codes = {"infra": 1}
        handing.raises = typer.Exit(1)
        ctx = context()

        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]),
            ["foreach", "lint"],
            ctx=ctx,
        )

        assert ctx.summary.entries == ()

    def test_inside_a_step_entries_and_errors_reach_the_summary_without_a_tally(
        self, handing: type[HandingRunner]
    ) -> None:
        handing.reports = {"infra": _report_lint, "apps/web": _report_nothing}
        handing.exit_codes = {"infra": 1, "apps/web": 2}
        handing.raises = typer.Exit(1)

        class RootBakebook(MetaBakebook):
            @command()
            def lint_all(self) -> None:
                with self.ctx.step("sub-lint", collapse=True):
                    self._foreach(["lint"])

        ctx = context()

        invoke(
            RootBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra", "apps/web"]),
            ["lint-all"],
            ctx=ctx,
        )

        assert all(entry.steps is None for entry in ctx.summary.entries)
        assert [(e.severity, Text.from_markup(e.message).plain) for e in ctx.summary.entries] == [
            ("warning", "infra: lock is stale"),
            ("warning", "infra: ty: 2 issues"),
            ("error", "apps/web: lint failed (exit 2)"),
        ]

    @pytest.mark.parametrize(
        ("report", "status"),
        [
            (_report_passed, "passed"),
            (_report_warned_step, "warned"),
            (_report_warning, "warned"),
        ],
        ids=["clean", "warned step", "warning"],
    )
    def test_inside_a_step_a_sub_bakebook_that_warned_marks_that_step_warned(
        self, handing: type[HandingRunner], report: Callable[[RunSummary], None], status: str
    ) -> None:
        handing.reports = {"infra": report}
        statuses: list[str] = []

        class RootBakebook(MetaBakebook):
            @command()
            def lint_all(self) -> None:
                with self.ctx.step("sub-lint", collapse=True):
                    self._foreach(["lint"])
                    row = current_step()
                    assert row is not None
                    statuses.append(row.status)

        result = invoke(
            RootBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]), ["lint-all"]
        )

        assert result.exit_code == 0, result.output
        assert statuses == [status]

    def test_a_root_handing_over_its_summary_passes_the_gathered_entries_on(
        self, handing: type[HandingRunner], tmp_path: Path
    ) -> None:
        handing.reports = {"infra": _report_lint}
        handing.exit_codes = {"infra": 1}
        handing.raises = typer.Exit(1)
        ctx = context()
        invoke(
            MetaBakebook(foreach_commands=DECLARED, sub_bakebooks=["infra"]),
            ["foreach", "lint"],
            ctx=ctx,
        )

        # as bake does at exit when its parent set the summary file
        ctx.summary.write(tmp_path / "root.json")
        parent = RunSummary()
        [steps] = parent.absorb(tmp_path / "root.json") or []

        assert [Text.from_markup(entry.message).plain for entry in parent.entries] == [
            "infra: lock is stale",
            "2 issues",
        ]
        assert parent.entries[1].under == "infra: ty"
        assert steps.failed == [("infra: mypy", 2)]


@pytest.mark.usefixtures("project", "runners")
class TestBeforeForeach:
    class Prepared(MetaBakebook):
        def _before_foreach(self, name: str, tasks: Sequence[CliTask]) -> None:
            for task in tasks:
                self.ctx.run(["echo", name, task.name])

    def _prepared(self) -> "TestBeforeForeach.Prepared":
        return self.Prepared(
            foreach_commands=DECLARED,
            sub_bakebooks=["apps/web", SubBakebook("apps/api", envs=["p"]), "infra"],
        )

    def test_runs_once_before_the_runner_with_the_sub_bakebooks_that_start(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events: list[str] = []

        class Recording(MetaBakebook):
            def _before_foreach(self, name: str, tasks: Sequence[CliTask]) -> None:
                events.append(f"{name}: {', '.join(task.name for task in tasks)}")

        monkeypatch.setattr(FakeRunner, "run", lambda _: events.append("runner"))
        monkeypatch.setenv("ENV", "d")
        bakebook = Recording(
            foreach_commands=DECLARED,
            sub_bakebooks=["apps/web", SubBakebook("apps/api", envs=["p"]), "infra"],
        )

        result = invoke(bakebook, ["foreach", "--exclude", "infra", "lint"])

        assert result.exit_code == 0, result.output
        assert events == ["lint: apps/web", "runner"]

    def test_a_dry_run_calls_it_and_its_commands_only_print(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        result = invoke(
            self._prepared(), ["foreach", "--include", "infra", "lint"], context(dry_run=True)
        )

        assert result.exit_code == 0, result.output
        assert strip_ansi(result.output).splitlines() == [f"{MARKS.cmd} echo lint infra"]
        assert len(runners["parallel"]) == 1

    def test_a_failure_in_it_starts_no_sub_bakebook(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class Failing(MetaBakebook):
            def _before_foreach(self, name: str, tasks: Sequence[CliTask]) -> None:
                self.ctx.run(f"exit {len(name) + len(tasks)}")

        bakebook = Failing(foreach_commands=DECLARED, sub_bakebooks=["infra"])

        assert invoke(bakebook, ["foreach", "lint"]).exit_code == len("lint") + 1
        assert not runners["parallel"]

    def test_is_not_called_when_no_sub_bakebook_offers_the_env(
        self, runners: dict[str, list[FakeRunner]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "nope")

        result = invoke(self._prepared(), ["foreach", "--include", "apps/api", "lint"])

        assert result.exit_code == 1
        assert "echo" not in result.output
        assert not runners["parallel"]
