import io

from bake import Bakebook, Context, Step, Steps, stepped_command
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from tests.utils.stepped import failing, invoke


class SuiteBakebook(Bakebook):
    @stepped_command(help="Build, then run the tests")
    def check(self) -> Steps[Step]:
        return self._get_check_steps()

    def _get_check_steps(self) -> Steps[Step]:
        return Steps(
            {
                "build": Step(lambda: self.ctx.run("echo compiled"), at="prepare"),
                "pytest": Step(lambda: self.ctx.run("echo 3 passed"), at="test", fold=False),
            },
            phases=("prepare", "test"),
        )

    @stepped_command(help="Lint, then build and run the tests")
    def everything(self) -> Steps[Step]:
        return Steps.join(self.suites(), self.check())

    @stepped_command(help="Run the suites side by side")
    def suites(self) -> Steps[Step]:
        return Steps(
            {
                "lint": Step(lambda: self.ctx.run("echo linted"), parallel=True),
                "unit": Step(lambda: self.ctx.run("echo 2 passed"), parallel=True, fold=False),
            }
        )


def _lines(terminal: io.StringIO) -> list[str]:
    return strip_ansi(terminal.getvalue()).splitlines()


def test_a_step_that_does_not_fold_keeps_its_output_on_a_pass_while_its_neighbour_folds(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    result = invoke(SuiteBakebook(), ["check"], real_ctx)

    assert result.exit_code == 0
    lines = _lines(terminal)
    assert f"{MARKS.cmd} echo compiled" not in lines
    assert any(line.startswith(f"{MARKS.ok} build") for line in lines)
    assert lines[lines.index("test") + 1 :][:2] == ["● pytest", f"{MARKS.cmd} echo 3 passed"]


def test_a_step_that_does_not_fold_keeps_its_output_beside_parallel_neighbours_that_fold(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    result = invoke(SuiteBakebook(), ["suites", "-c", "2"], real_ctx)

    assert result.exit_code == 0
    lines = _lines(terminal)
    assert not any("linted" in line for line in lines)
    assert any(line.endswith("2 passed") for line in lines)
    assert any(line.startswith(f"{MARKS.ok} lint") for line in lines)
    assert any(line.startswith(f"{MARKS.ok} unit") for line in lines)


class ChangedBakebook(SuiteBakebook):
    def _get_check_steps(self) -> Steps[Step]:
        steps = super()._get_check_steps()
        steps.add({"docs": Step(lambda: self.ctx.run("echo docs built"), at="prepare")})
        return steps.replace("pytest", run=lambda: self.ctx.run("echo 5 passed")).extend(
            "pytest", after="docs"
        )


class FailingBakebook(SuiteBakebook):
    def _get_check_steps(self) -> Steps[Step]:
        return super()._get_check_steps().replace("pytest", run=failing(1))


def test_a_replaced_and_extended_step_still_keeps_its_output(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    result = invoke(ChangedBakebook(), ["check"], real_ctx)

    assert result.exit_code == 0
    lines = _lines(terminal)
    assert lines[lines.index("test") + 1 :][:2] == ["● pytest", f"{MARKS.cmd} echo 5 passed"]


def test_a_joined_command_keeps_a_member_step_unfolded(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    result = invoke(SuiteBakebook(), ["everything", "-c", "1"], real_ctx)

    assert result.exit_code == 0
    lines = _lines(terminal)
    assert f"{MARKS.cmd} echo linted" not in lines
    assert f"{MARKS.cmd} echo compiled" not in lines
    assert f"{MARKS.cmd} echo 2 passed" in lines
    assert f"{MARKS.cmd} echo 3 passed" in lines


def test_a_failing_step_that_does_not_fold_ends_as_any_failed_step(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    result = invoke(FailingBakebook(), ["check"], real_ctx)

    assert result.exit_code == 1
    assert any(line.startswith(f"{MARKS.fail} pytest") for line in _lines(terminal))


def test_verbose_unfolds_every_step_whatever_fold_says(
    real_ctx: Context, terminal: io.StringIO
) -> None:
    result = invoke(SuiteBakebook(), ["check", "-v"], real_ctx)

    assert result.exit_code == 0
    lines = _lines(terminal)
    assert ["● build", f"{MARKS.cmd} echo compiled"] == lines[1:3]
    assert f"{MARKS.cmd} echo 3 passed" in lines


def test_in_a_log_every_step_prints_its_output_whatever_fold_says(real_ctx: Context) -> None:
    result = invoke(SuiteBakebook(), ["suites", "-c", "2"], real_ctx)

    assert result.exit_code == 0
    assert "linted" in result.output
    assert "2 passed" in result.output
