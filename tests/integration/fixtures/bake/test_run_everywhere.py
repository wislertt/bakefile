import pytest

from bake import run

NAMES_ITS_SHELL = 'echo "${0##*/}" | grep -q sh && exit 3'


# the one test of run() for Windows too: there a string runs in the `sh.exe` of Git
@pytest.mark.parametrize("is_captured", [False, True])
def test_a_string_runs_in_a_posix_shell(is_captured: bool) -> None:
    if is_captured:
        result = run(NAMES_ITS_SHELL, capture_output=True, check=False)
    else:
        result = run(NAMES_ITS_SHELL, check=False)

    assert result.returncode == 3


def test_the_text_of_a_capture_is_what_the_command_wrote() -> None:
    assert run("printf 'a\\r\\nb'", capture_output=True).stdout == "a\r\nb"
