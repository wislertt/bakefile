from collections.abc import Sequence
from typing import Annotated

import typer

from bake._params import (
    BakeLogVerbosityField,
    FastBoolOption,
    FastOption,
    SlowOption,
    VerboseBoolOption,
    fast_bool_option,
    fast_option,
    slow_option,
)

PublishTokenOption = Annotated[str | None, typer.Option(help="Publish token")]
PublishVersionOption = Annotated[str | None, typer.Option(help="Version to publish")]

BuildVersionOption = Annotated[str | None, typer.Option(help="Version to build")]
DeployVersionOption = Annotated[str | None, typer.Option(help="Version to deploy")]
BdVersionOption = Annotated[
    str | None, typer.Option(help="Version to build and deploy (zerv flow when not given)")
]

DurationsOption = Annotated[
    int | None,
    typer.Option("-d", "--durations", help="Show N slowest tests (0 for all)"),
]

IncludeOption = Annotated[
    list[str] | None,
    typer.Option("--include", help="Run only steps whose name matches this name or glob"),
]
ExcludeOption = Annotated[
    list[str] | None,
    typer.Option("--exclude", help="Skip steps whose name matches this name or glob"),
]


def tier_option(tiers: Sequence[str] = (), help: str = "Run only this tier (repeatable)"):
    # the names are the command's own, so they come in here; a misspelt one fails in run_stepped
    return typer.Option("--tier", help=f"{help}: {', '.join(tiers)}" if tiers else help)


TierOption = Annotated[list[str] | None, tier_option()]
PlanOption = Annotated[
    bool, typer.Option("--plan", help="Print every step in run order and run nothing")
]
FailFastOption = Annotated[
    bool, typer.Option("--fail-fast/--no-fail-fast", help="Stop at the first failed step")
]
StepsVerboseOption = Annotated[
    bool,
    typer.Option("-v", "--verbose", help="Show every step's output, passing ones included"),
]
ConcurrencyOption = Annotated[
    int,
    typer.Option(
        "--concurrency",
        "-c",
        min=0,
        help="Parallel steps run at once: 0 is one per CPU, 1 runs them in order",
    ),
]

__all__ = [
    "BakeLogVerbosityField",
    "BdVersionOption",
    "BuildVersionOption",
    "ConcurrencyOption",
    "DeployVersionOption",
    "DurationsOption",
    "ExcludeOption",
    "FailFastOption",
    "FastBoolOption",
    "FastOption",
    "IncludeOption",
    "PlanOption",
    "PublishTokenOption",
    "PublishVersionOption",
    "SlowOption",
    "StepsVerboseOption",
    "TierOption",
    "VerboseBoolOption",
    "fast_bool_option",
    "fast_option",
    "slow_option",
    "tier_option",
]
