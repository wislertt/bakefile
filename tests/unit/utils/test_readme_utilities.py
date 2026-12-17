import re
from pathlib import Path

from tests.utils.markdown import section

TESTS_DIR = Path(__file__).parents[2]


def test_every_module_the_test_utilities_list_names_exists():
    listed = re.findall(
        r"^- `([^`]+\.py)`",
        section((TESTS_DIR / "README.md").read_text(encoding="utf-8"), "Test Utilities"),
        re.M,
    )
    assert listed
    assert [name for name in listed if not (TESTS_DIR / "utils" / name).is_file()] == []
