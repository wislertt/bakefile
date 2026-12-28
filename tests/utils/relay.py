from typing import Any

from bake.ui.run import main


def run_on_a_pty(cmd: str | list[str], **options: Any) -> int:
    # what a live command gets on a terminal, where bake shows a spinner until its first output
    result = main._run_with_split(
        cmd,
        isinstance(cmd, str),
        None,
        capture_output=False,
        on_first_output=lambda: None,
        **options,
    )
    return result.returncode
