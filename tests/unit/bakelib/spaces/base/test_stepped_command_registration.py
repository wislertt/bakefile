import inspect
import re
from typing import Any, get_args

import pytest
import typer
import typer.main
from typer.models import OptionInfo

from bake import Bakebook, Context, Step, Steps, command, stepped_command
from bake.utils.exceptions import BakebookError
from bakelib import BaseSpace
from tests.utils.stepped import commands_ran, documented_first_column, echo, invoke


class A(Bakebook):
    @stepped_command(help="Release from A", fail_fast=True)
    def release(self) -> Steps[Step]:
        return Steps({"a": Step(echo(self, "a"))})


class B(A):
    def release(self) -> Steps[Step]:
        return super().release().add({"b": Step(echo(self, "b"))})


class C(B):
    pass


class D(C):
    def release(self) -> Steps[Step]:
        return super().release().add({"d": Step(echo(self, "d"))})


class E(D):
    @stepped_command(help="Release from E")
    def release(self) -> Steps[Step]:
        return super().release().add({"e": Step(echo(self, "e"))})


class F(E):
    def release(self) -> Steps[Step]:
        return super().release().remove("a")


def _shared(parameters: dict[str, inspect.Parameter]) -> dict[str, tuple[Any, str | None, Any]]:
    shared: dict[str, tuple[Any, str | None, Any]] = {}
    for name, parameter in parameters.items():
        kind, option = get_args(parameter.annotation)
        assert isinstance(option, OptionInfo)
        shared[name] = (kind, option.help, option.param_decls)
    return shared


def _decorator_options() -> dict[str, tuple[Any, str | None, Any]]:
    class Probe(Bakebook):
        @stepped_command()
        def probe(self) -> Steps[Step]:
            return Steps()

    return _shared(dict(inspect.signature(Probe().probe).parameters))


def test_stepped_command_takes_every_argument_of_command_plus_fail_fast() -> None:
    ours = dict(inspect.signature(stepped_command).parameters)
    fail_fast = ours.pop("fail_fast")

    assert ours == dict(inspect.signature(command).parameters)
    assert (fail_fast.kind, fail_fast.default) == (inspect.Parameter.KEYWORD_ONLY, False)


@pytest.mark.parametrize(
    ("method", "left_out"), [("update", set()), ("post_update", {"plan"})], ids=str
)
def test_update_takes_the_shared_options_but_left_out_ones_and_fails_fast(
    method: str, left_out: set[str]
) -> None:
    parameters = dict(inspect.signature(getattr(BaseSpace(), method)).parameters)
    decorator = _decorator_options()

    assert left_out <= decorator.keys()
    assert _shared(parameters) == {
        name: option for name, option in decorator.items() if name not in left_out
    }
    assert parameters["fail_fast"].default is True


def test_the_stepped_commands_page_lists_every_shared_flag() -> None:
    class Probe(Bakebook):
        @stepped_command()
        def probe(self) -> Steps[Step]:
            return Steps()

    app = typer.Typer(add_completion=False)
    app.command()(Probe().probe)
    shipped = {
        flag
        for param in typer.main.get_command(app).params
        for flag in [*param.opts, *param.secondary_opts]
        if flag != "--help"
    }
    documented = {
        flag
        for cell in documented_first_column("## Running one")
        for flag in re.findall(r"`(-[-\w]+)", cell.replace(" / ", "` `"))
    }

    assert documented == shipped


def test_a_parameter_named_like_a_shared_option_fails_when_the_class_is_defined() -> None:
    with pytest.raises(BakebookError) as raised:

        class Clashing(Bakebook):
            @stepped_command()
            def release(self, plan: bool = False, verbose: bool = False) -> Steps[Step]:
                del plan, verbose
                return Steps()

    assert str(raised.value) == (
        "Stepped command 'release' declares plan, verbose: "
        "@stepped_command adds those options itself."
    )


def test_an_undecorated_override_takes_the_nearest_decorated_parent_settings() -> None:
    fail_fast = {
        book.__name__: inspect.signature(book().release).parameters["fail_fast"].default
        for book in (A, B, C, D, E, F)
    }

    assert fail_fast == {"A": True, "B": True, "C": True, "D": True, "E": False, "F": False}


@pytest.mark.parametrize(
    ("book", "expected"),
    [(D, ["a", "b", "d"]), (F, ["b", "d", "e"])],
    ids=["D", "F"],
)
def test_super_meets_a_stepped_command_at_every_level_of_a_six_class_chain(
    real_ctx: Context, book: type[Bakebook], expected: list[str]
) -> None:
    result = invoke(book(), [], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == expected


class Mixin(Bakebook):
    def release(self) -> Steps[Step]:
        return super().release().add({"mixin": Step(echo(self, "mixin"))})  # ty: ignore[missing-attribute]


class WithA(Mixin, A):
    pass


class WithE(Mixin, E):
    pass


def test_a_mixin_over_two_parents_whose_settings_differ_fails_at_the_second() -> None:
    WithA()

    with pytest.raises(BakebookError) as raised:
        WithE()

    assert str(raised.value) == (
        "Mixin.release took its settings from A when it was first registered, but in WithE "
        "it overrides E, whose settings differ: decorate Mixin.release itself."
    )


class EnvRelease(A):
    def release(self) -> Steps[Step]:
        return super().release().add({"env": Step(echo(self, "env"))})


class SilentPick(EnvRelease, B):
    pass


class Combined(EnvRelease, B):
    def release(self) -> Steps[Step]:
        return super().release()


class OnCombined(Combined):
    pass


def test_two_unrelated_overrides_the_bakebook_does_not_write_fail_at_registration() -> None:
    with pytest.raises(BakebookError) as raised:
        SilentPick()

    assert str(raised.value) == (
        "SilentPick gets release from EnvRelease, but B overrides it too and neither inherits "
        "from the other: write release in SilentPick."
    )


@pytest.mark.parametrize("book", [Combined, OnCombined], ids=["writes", "inherits"])
def test_a_class_that_writes_the_command_over_both_overrides_registers(
    real_ctx: Context, book: type[Bakebook]
) -> None:
    result = invoke(book(), [], real_ctx)

    assert result.exit_code == 0, result.output
    assert commands_ran(result.output) == ["a", "b", "env"]
