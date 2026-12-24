from collections.abc import Iterable

from rich.text import Text

from bake import console
from bake.utils.settings import bake_settings
from bakelib.refreshable_cache import SecretError
from bakelib.refreshable_cache.fnox import SEE_WHY_INTRO


def error_details(error: SecretError) -> list[str]:
    left_out = {SEE_WHY_INTRO, *error.debug_commands}
    return [line for line in error.message.splitlines() if line not in left_out]


def echo_commands(commands: Iterable[str]) -> None:
    if unique := list(dict.fromkeys(commands)):
        for line in ("", "To see why, run:", *unique):
            console.text(line)


def echo_warning(
    rows: Iterable[Text],
    details: Iterable[str] = (),
    *,
    annotation: str,
    commands: Iterable[str] = (),
) -> None:
    if bake_settings.github_actions_workflow_commands():
        # empty when the annotation of another warning says this one too
        if annotation:
            console.warning(annotation, **console.VERBATIM)
    else:
        for row in rows:
            console.text(row)
        console.details(details)
    echo_commands(commands)


def echo_failure(
    name: str,
    state: str,
    details: Iterable[str] = (),
    *,
    commands: Iterable[str] = (),
    seconds: float | None = None,
    name_width: int = 0,
) -> None:
    console.row(name, status="failed", state=state, seconds=seconds, name_width=name_width)
    console.details(details)
    echo_commands(commands)
