import logging
from pathlib import Path

from bake.ui import console, run_uv
from bake.utils.exceptions import BakebookError

logger = logging.getLogger(__name__)


def add_inline_metadata(bakefile_path: Path) -> None:
    if not bakefile_path.exists():
        logger.error(f"Bakefile not found at {bakefile_path}")
        raise BakebookError(
            f"Bakefile not found at {bakefile_path}. "
            f"Run 'bakefile init --inline' to create a new bakefile with PEP 723 metadata."
        )

    result = run_uv(
        ["init", "--script", str(bakefile_path.name)],
        check=False,
        cwd=bakefile_path.parent,
        echo=False,
    )

    is_already_pep723 = result.returncode == 2 and "is already a PEP 723 script" in result.stderr

    is_valid_output = result.returncode == 0 or is_already_pep723

    if not is_valid_output:
        command: str = " ".join(result.args)
        logger.error(f"Failed to initialize PEP 723 metadata for {bakefile_path}")
        raise BakebookError(
            f"Failed to initialize PEP 723 metadata.\n\n"
            f"Command: `{command}`\n\n"
            f"Error: {result.stderr.strip()}"
        )

    if is_already_pep723:
        console.warning(f"{bakefile_path.name} already has PEP 723 metadata")

    run_uv(
        ["add", "bakefile[lib]", "--script", str(bakefile_path.name)],
        cwd=bakefile_path.parent,
        echo=False,
    )
