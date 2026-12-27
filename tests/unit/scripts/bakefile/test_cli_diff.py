import pytest

from scripts.bakefile.cli_diff import diff_lines, plain_env


def test_same_output_has_no_diff() -> None:
    assert diff_lines("main", ["a\n"], ["a\n"]) == []


def test_a_changed_line_shows_under_the_ref_and_the_working_tree() -> None:
    lines = diff_lines("main", ["a\n", "b\n"], ["a\n", "c\n"])

    assert lines[:2] == ["--- main\n", "+++ working tree\n"]
    assert "-b\n" in lines
    assert "+c\n" in lines


def test_the_env_drops_virtual_env_and_turns_colour_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "/elsewhere/.venv")

    env = plain_env()

    assert "VIRTUAL_ENV" not in env
    assert env["NO_COLOR"] == "1"
