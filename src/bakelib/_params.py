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


def tier_option(tiers: Sequence[str] = (), help: str | None = None):
    # bakelib's own commands pass no names: a child can add a tier, and --plan shows them all
    if tiers:
        return typer.Option(
            "--tier", help=f"{help or 'Run only this tier (repeatable)'}: {', '.join(tiers)}"
        )
    return typer.Option(
        "--tier", help=help or "Run only this tier (repeatable): --plan shows the tiers"
    )


TierOption = Annotated[list[str] | None, tier_option()]
AllTiersOption = Annotated[
    bool, typer.Option("--all-tiers", "-a", help="Run every tier: --plan shows the tiers")
]
# a child can add a tier, so the help of a stepped command names none
StepsFastOption = Annotated[
    int, fast_option(help="Stop one tier below the default (repeatable): --plan shows the tiers")
]
StepsSlowOption = Annotated[
    int,
    slow_option(help="Reach one tier above the default (repeatable): --plan shows the tiers"),
]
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
    "AllTiersOption",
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
    "StepsFastOption",
    "StepsSlowOption",
    "StepsVerboseOption",
    "TierOption",
    "VerboseBoolOption",
    "fast_bool_option",
    "fast_option",
    "slow_option",
    "tier_option",
]
