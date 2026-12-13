import functools
import inspect
from collections.abc import Callable, Collection
from contextvars import ContextVar
from dataclasses import dataclass
from types import FunctionType
from typing import Any, ParamSpec, TypeVar, cast

from typer.main import get_command_name

from bake._params import (
    AllTiersOption,
    ConcurrencyOption,
    ExcludeOption,
    FailFastOption,
    IncludeOption,
    NoTiersOption,
    PlanOption,
    StepsFastOption,
    StepsSlowOption,
    StepsVerboseOption,
    TierOption,
)
from bake._typer_compat import TyperCommand
from bake.bakebook.bakebook import Bakebook
from bake.bakebook.decorator import command
from bake.steps.runner import StepSelectionKwargs, run_stepped
from bake.steps.steps import Steps, StepsError
from bake.utils.constants import BAKE_REDECORATE
from bake.utils.exceptions import BakebookError

P = ParamSpec("P")
StepsT = TypeVar("StepsT", bound=Steps[Any])
T = TypeVar("T")

# set while a stepped command builds its steps: a stepped command called then only builds
_BUILDING: ContextVar[bool] = ContextVar("_BUILDING", default=False)


class SteppedOptions(StepSelectionKwargs, total=False, closed=True):
    plan: bool
    fail_fast: bool
    concurrency: int
    verbose: bool


def _shared_options(fail_fast: bool) -> dict[str, tuple[Any, Any]]:
    return {
        "fast": (StepsFastOption, 0),
        "slow": (StepsSlowOption, 0),
        "tier": (TierOption, None),
        "all_tiers": (AllTiersOption, False),
        "no_tiers": (NoTiersOption, False),
        "include": (IncludeOption, None),
        "exclude": (ExcludeOption, None),
        "plan": (PlanOption, False),
        "fail_fast": (FailFastOption, fail_fast),
        "concurrency": (ConcurrencyOption, 0),
        "verbose": (StepsVerboseOption, False),
    }


def _add_options(
    method: Callable[..., Any], signature: inspect.Signature, shared: dict[str, tuple[Any, Any]]
) -> None:
    own = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind is not inspect.Parameter.VAR_KEYWORD
    ]
    added = [
        inspect.Parameter(key, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=option)
        for key, (option, default) in shared.items()
    ]
    method.__signature__ = signature.replace(parameters=[*own, *added])  # ty: ignore[missing-attribute]
    method.__annotations__ = {
        **{parameter.name: parameter.annotation for parameter in own[1:]},
        **{key: option for key, (option, _) in shared.items()},
    }
    if signature.return_annotation is not inspect.Signature.empty:
        method.__annotations__["return"] = signature.return_annotation


def stepped_options(
    *, fail_fast: bool = False, without: Collection[str] = ()
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    # for a command that runs its steps itself: it takes the options as **options
    def decorator(method: Callable[P, T]) -> Callable[P, T]:
        shared = {
            key: value for key, value in _shared_options(fail_fast).items() if key not in without
        }
        defaults = {key: default for key, (_, default) in shared.items()}

        @functools.wraps(method)
        def run(*args: P.args, **kwargs: P.kwargs) -> T:
            return method(*args, **(defaults | kwargs))

        _add_options(run, inspect.signature(method), shared)
        return run

    return decorator


@dataclass(frozen=True)
class _SteppedSettings:
    name: str | None
    fail_fast: bool
    command_kwargs: dict[str, Any]

    def __call__(self, build: FunctionType) -> Callable[..., Any]:
        return _decorate(build, self)


def _built(build: FunctionType, command_name: str, *args: Any, **kwargs: Any) -> Steps[Any]:
    token = _BUILDING.set(True)
    try:
        steps = build(*args, **kwargs)
    finally:
        _BUILDING.reset(token)
    if not isinstance(steps, Steps):
        raise StepsError(
            f"Stepped command {command_name!r} returned {type(steps).__name__}: "
            f"{build.__qualname__} must return Steps."
        )
    steps.command = command_name
    return steps


def _decorate(build: FunctionType, settings: _SteppedSettings) -> Callable[..., Any]:
    shared = _shared_options(settings.fail_fast)
    command_name = settings.name or get_command_name(build.__name__)
    signature = inspect.signature(build)
    own = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind is not inspect.Parameter.VAR_KEYWORD
    ]
    if clash := [parameter.name for parameter in own if parameter.name in shared]:
        raise BakebookError(
            f"Stepped command {command_name!r} declares {', '.join(clash)}: "
            "@stepped_command adds those options itself."
        )

    @functools.wraps(build)
    def run(self: Bakebook, *args: Any, **kwargs: Any) -> Steps[Any]:
        given = {key: kwargs.pop(key) for key in shared if key in kwargs}
        if _BUILDING.get():
            if given:
                raise StepsError(
                    f"Stepped command {command_name!r} was called while another builds its "
                    f"steps, so it only builds its own and cannot take {', '.join(given)}."
                )
            return _built(build, command_name, self, *args, **kwargs)
        built: list[Steps[Any]] = []

        def get_steps() -> Steps[Any]:
            built.append(_built(build, command_name, self, *args, **kwargs))
            return built[-1]

        options = {key: default for key, (_, default) in shared.items()} | given
        run_stepped(self.ctx, command_name, get_steps, **options)
        return built[-1]

    _add_options(run, signature, shared)
    setattr(run, BAKE_REDECORATE, settings)
    return command(settings.name, **settings.command_kwargs)(run)


def stepped_command(
    name: str | None = None,  # NOSONAR
    *,
    group_name: str | None = None,
    cls: type[TyperCommand] | None = None,
    context_settings: dict[Any, Any] | None = None,
    help: str | None = None,
    epilog: str | None = None,
    short_help: str | None = None,
    options_metavar: str | None = None,
    add_help_option: bool = True,
    no_args_is_help: bool = False,
    hidden: bool = False,
    deprecated: bool = False,
    rich_help_panel: str | None = None,
    fail_fast: bool = False,
) -> Callable[[Callable[P, StepsT]], Callable[P, StepsT]]:
    settings = _SteppedSettings(
        name,
        fail_fast,
        {
            "group_name": group_name,
            "cls": cls,
            "context_settings": context_settings,
            "help": help,
            "epilog": epilog,
            "short_help": short_help,
            "options_metavar": options_metavar,
            "add_help_option": add_help_option,
            "no_args_is_help": no_args_is_help,
            "hidden": hidden,
            "deprecated": deprecated,
            "rich_help_panel": rich_help_panel,
        },
    )

    def decorator(build: Callable[P, StepsT]) -> Callable[P, StepsT]:
        return _decorate(cast(FunctionType, build), settings)

    return decorator
