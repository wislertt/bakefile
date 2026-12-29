import sys
from collections.abc import Callable
from pathlib import Path

_BIN = Path(sys.executable).parent
# the same Python by a path that nothing else writes
FOUND_PYTHON = _BIN / ".." / _BIN.name / Path(sys.executable).name


def finds_python_of(
    bakefile_path: Path, python_path: Path = FOUND_PYTHON
) -> Callable[[Path | None], Path]:
    def find(asked: Path | None) -> Path:
        assert asked == bakefile_path
        return python_path

    return find
