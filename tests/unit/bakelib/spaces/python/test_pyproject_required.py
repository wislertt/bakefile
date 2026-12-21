from pathlib import Path

import pytest

from bake.utils.exceptions import BakebookError
from bakelib.spaces.python import PythonSpace


class SubfolderSpace(PythonSpace):
    python_project_dir = "python"


@pytest.fixture
def empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.usefixtures("empty")
def test_listing_python_space_without_a_pyproject_fails_at_load() -> None:
    with pytest.raises(BakebookError) as raised:
        PythonSpace()

    message = str(raised.value)
    assert "no pyproject.toml" in message
    assert "add a pyproject.toml" in message
    assert "remove `PythonSpace`" in message
    assert "PEP 723" in message


def test_the_error_names_the_python_project_dir(empty: Path) -> None:
    (empty / "pyproject.toml").write_text("[project]\nname = 'root'\n")

    with pytest.raises(BakebookError, match=r"no pyproject\.toml in python"):
        SubfolderSpace()


def test_a_pyproject_in_the_python_project_dir_loads(empty: Path) -> None:
    (empty / "python").mkdir()
    (empty / "python" / "pyproject.toml").write_text("[project]\nname = 'member'\n")

    SubfolderSpace()
