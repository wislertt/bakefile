from pathlib import Path
from typing import Any

import pytest
import typer
from typer.testing import CliRunner, Result

from bake import CliTask, Context, command, context
from bakelib import BaseSpace, MetaBakebook
from bakelib.bakebooks.meta import SubBakebook


class FakeRunner:
    calls: list["FakeRunner"]

    def __init__(self, tasks: list[CliTask], **kwargs: Any) -> None:
        self.tasks = tasks
        self.kwargs = kwargs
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


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for sub in ["apps/web", "apps/api", "infra"]:
        (tmp_path / sub).mkdir(parents=True)
        (tmp_path / sub / "bakefile.py").write_text("")
    (tmp_path / "apps" / "README.md").write_text("")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def invoke(bakebook: MetaBakebook, args: list[str], ctx: Context | None = None) -> Result:
    # Same wrapping as `bake`: the book's app under a root group, so a lone command keeps its name
    app = typer.Typer()
    app.callback()(lambda: None)
    app.add_typer(bakebook._app)
    return CliRunner().invoke(app, args, obj=(ctx or context()).obj)


def commands(runner: FakeRunner) -> list[list[str]]:
    return [list(task.command) for task in runner.tasks]


@pytest.mark.usefixtures("project")
class TestForeachForwarding:
    def test_forwards_command_and_args_to_each_sub_bakebook_in_parallel(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/web", "infra"])

        result = invoke(bakebook, ["foreach", "lint", "--fix", "-v"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "apps/web", "lint", "--fix", "-v"],
            ["bake", "-C", "infra", "lint", "--fix", "-v"],
        ]
        assert runners["sequential"] == []

    def test_flags_end_at_the_first_plain_word(self, runners: dict[str, list[FakeRunner]]) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["infra"])

        result = invoke(bakebook, ["foreach", "-c", "2", "test", "-c", "4", "--keep-going"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "test", "-c", "4", "--keep-going"]]
        assert runner.kwargs["max_workers"] == 2
        assert runner.kwargs["fail_fast"] is True

    def test_unknown_flag_before_the_command_is_an_error(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["infra"])

        result = invoke(bakebook, ["foreach", "--fix", "lint"])

        assert result.exit_code != 0
        assert runners["parallel"] == []

    def test_missing_command_is_an_error(self, runners: dict[str, list[FakeRunner]]) -> None:
        result = invoke(MetaBakebook(sub_bakebooks=["infra"]), ["foreach"])

        assert result.exit_code != 0
        assert runners["parallel"] == []

    def test_sub_bakebook_gets_its_env_vars_and_a_cleared_virtual_env(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(
            sub_bakebooks=[SubBakebook("infra", env={"ENV": "dev"}), "apps/web"]
        )

        invoke(bakebook, ["foreach", "deploy"])

        (runner,) = runners["parallel"]
        assert [task.env for task in runner.tasks] == [
            {"VIRTUAL_ENV": "", "ENV": "dev"},
            {"VIRTUAL_ENV": ""},
        ]

    def test_bakefile_path_sub_bakebook_runs_that_file(
        self, project: Path, runners: dict[str, list[FakeRunner]]
    ) -> None:
        (project / "infra" / "tasks.py").write_text("")
        bakebook = MetaBakebook(sub_bakebooks=["infra/tasks.py"])

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert commands(runner) == [["bake", "-C", "infra", "-f", "tasks.py", "lint"]]


@pytest.mark.usefixtures("project")
class TestSubBakebooks:
    def test_glob_takes_folders_holding_a_bakefile_in_sorted_order(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*", SubBakebook("infra", env={"ENV": "dev"})])

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "apps/web", "infra"]

    def test_glob_entry_env_applies_to_every_match(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=[SubBakebook("apps/*", env={"ENV": "dev"})])

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert [task.env for task in runner.tasks] == [{"VIRTUAL_ENV": "", "ENV": "dev"}] * 2

    def test_sub_bakebook_declared_twice_runs_once(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*", "apps/web"])

        invoke(bakebook, ["foreach", "lint"])

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "apps/web"]

    @pytest.mark.parametrize("entry", ["missing", "apps", "nothing/*"])
    def test_entry_matching_no_bakefile_fails(
        self, runners: dict[str, list[FakeRunner]], entry: str
    ) -> None:
        result = invoke(MetaBakebook(sub_bakebooks=[entry]), ["foreach", "lint"])

        assert result.exit_code == 1
        assert entry in result.output
        assert runners["parallel"] == []


@pytest.mark.usefixtures("project")
class TestFilters:
    def test_include_and_exclude_filter_sub_bakebook_paths(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*", "infra"])

        invoke(
            bakebook,
            ["foreach", "--include", "apps/*", "--include", "infra", "--exclude", "*/web", "lint"],
        )

        (runner,) = runners["parallel"]
        assert [task.name for task in runner.tasks] == ["apps/api", "infra"]

    def test_filter_pattern_matching_no_sub_bakebook_fails(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*"])

        result = invoke(bakebook, ["foreach", "--exclude", "infra", "lint"])

        assert result.exit_code == 1
        assert "infra" in result.output
        assert runners["parallel"] == []


@pytest.mark.usefixtures("project")
class TestRunner:
    def test_concurrency_1_runs_sub_bakebooks_one_at_a_time(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        invoke(MetaBakebook(sub_bakebooks=["apps/*"]), ["foreach", "--concurrency", "1", "lint"])

        assert runners["parallel"] == []
        (runner,) = runners["sequential"]
        assert runner.kwargs["fail_fast"] is True

    def test_subclass_sets_the_default_concurrency(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class LayersBakebook(MetaBakebook):
            foreach_concurrency: int | None = 1

        invoke(LayersBakebook(sub_bakebooks=["apps/*"]), ["foreach", "lint"])
        invoke(LayersBakebook(sub_bakebooks=["apps/*"]), ["foreach", "-c", "3", "lint"])

        assert len(runners["sequential"]) == 1
        (runner,) = runners["parallel"]
        assert runner.kwargs["max_workers"] == 3

    def test_keep_going_turns_off_fail_fast(self, runners: dict[str, list[FakeRunner]]) -> None:
        invoke(MetaBakebook(sub_bakebooks=["apps/*"]), ["foreach", "--keep-going", "lint"])

        (runner,) = runners["parallel"]
        assert runner.kwargs["fail_fast"] is False

    def test_dry_run_reaches_the_runner(self, runners: dict[str, list[FakeRunner]]) -> None:
        bakebook = MetaBakebook(sub_bakebooks=["apps/*"])

        invoke(bakebook, ["foreach", "lint"], ctx=context(dry_run=True))

        (runner,) = runners["parallel"]
        assert runner.kwargs["dry_run"] is True

    def test_mixes_into_a_root_space(self, runners: dict[str, list[FakeRunner]]) -> None:
        class RootSpace(BaseSpace, MetaBakebook):
            pass

        result = invoke(RootSpace(sub_bakebooks=["infra"]), ["foreach", "lint"])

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
                self._foreach(["update", "-ff"], exclude=["apps/web"], keep_going=True)

        result = invoke(RootBakebook(sub_bakebooks=["apps/*", "infra"]), ["update-all"])

        assert result.exit_code == 0, result.output
        (runner,) = runners["parallel"]
        assert commands(runner) == [
            ["bake", "-C", "apps/api", "update", "-ff"],
            ["bake", "-C", "infra", "update", "-ff"],
        ]
        assert runner.kwargs["fail_fast"] is False

    def test_step_uses_the_default_concurrency_and_the_dry_run(
        self, runners: dict[str, list[FakeRunner]]
    ) -> None:
        class LayersBakebook(MetaBakebook):
            foreach_concurrency: int | None = 1

            @command()
            def lint_all(self) -> None:
                self._foreach(["lint"])

        result = invoke(
            LayersBakebook(sub_bakebooks=["apps/*"]), ["lint-all"], ctx=context(dry_run=True)
        )

        assert result.exit_code == 0, result.output
        (runner,) = runners["sequential"]
        assert runner.kwargs["dry_run"] is True
        assert runner.kwargs["fail_fast"] is True
