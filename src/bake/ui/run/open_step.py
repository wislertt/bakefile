from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bake.ui.line_parts import RowStatus

if TYPE_CHECKING:
    from bake.ui.run.step import Window


@dataclass(slots=True)
class OpenStep:
    window: "Window | None"
    name: str = ""
    outer: "OpenStep | None" = None
    # rows opened inside this step line up with its own
    name_width: int = 0
    # an open step whose row reports the commands that pass, as a folded row does
    quiet_commands: bool = False
    # said in place of `exit N`
    state: str = ""
    status: RowStatus = "passed"
    note: str = ""


open_step: ContextVar[OpenStep | None] = ContextVar("bake_step", default=None)


def current_step() -> OpenStep | None:
    return open_step.get()
