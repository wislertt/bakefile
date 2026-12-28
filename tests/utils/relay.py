import pytest

from bake.ui import console
from bake.ui.run import run


def run_collapsed(cmd: list[str]) -> object:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(console.err, "is_interactive", True)
        return run(cmd, collapse=True)
