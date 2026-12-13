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
RegistryOption = Annotated[
    str | None, typer.Option(help="Registry to upload to (the Space's default when not given)")
]
RegistryDryRunOption = Annotated[
    bool,
    typer.Option(
        "--dry-run", help="Run the Registry tool's own check without uploading or a token"
    ),
]

BuildVersionOption = Annotated[
    str | None, typer.Option(help="Version to build (zerv flow when not given)")
]
BuildTargetOption = Annotated[
    str | None, typer.Option(help="Rust target triple to build for (e.g. aarch64-apple-darwin)")
]
DeployVersionOption = Annotated[str | None, typer.Option(help="Version to deploy")]
BdVersionOption = Annotated[
    str | None, typer.Option(help="Version to build and deploy (zerv flow when not given)")
]

CheckDeployVersionOption = Annotated[
    str | None, typer.Option(help="Version to check (zerv flow when not given)")
]

DurationsOption = Annotated[
    int | None,
    typer.Option("-d", "--durations", help="Show N slowest tests (0 for all)"),
]

__all__ = [
    "BakeLogVerbosityField",
    "BdVersionOption",
    "BuildTargetOption",
    "BuildVersionOption",
    "CheckDeployVersionOption",
    "DeployVersionOption",
    "DurationsOption",
    "FastBoolOption",
    "FastOption",
    "PublishTokenOption",
    "PublishVersionOption",
    "RegistryDryRunOption",
    "RegistryOption",
    "SlowOption",
    "VerboseBoolOption",
    "fast_bool_option",
    "fast_option",
    "slow_option",
]
