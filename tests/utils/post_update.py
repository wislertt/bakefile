import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

NOTHING_TO_REPORT: dict[str, Any] = {"entries": [], "step_results": []}


class PostUpdateProcess:
    # stands in for `ctx.run` in a unit test of update: no test starts a real `bake post-update`
    def __init__(
        self,
        written: dict[str, Any] | str | None = None,
        returncode: int = 0,
        *,
        died: bool = False,
        also: Callable[..., object] | None = None,
    ) -> None:
        self.written = None if died else (NOTHING_TO_REPORT if written is None else written)
        self.returncode = returncode
        self.also = also
        self.started: list[dict[str, Any]] = []

    def run(self, cmd: str, **kwargs: Any) -> subprocess.CompletedProcess[None] | None:
        if self.also is not None:
            self.also(cmd, **kwargs)
        if "post-update" not in cmd:
            return None
        self.started.append(kwargs)
        if self.written is not None:
            text = self.written if isinstance(self.written, str) else json.dumps(self.written)
            Path(kwargs["env"]["_BAKE_RUN_SUMMARY_FILE"]).write_text(text)
        return subprocess.CompletedProcess(cmd, self.returncode)
