import pytest

from bakelib import GitHubLabel


@pytest.mark.parametrize("color", ["fbca0", "fbca044", "gbca04", ""])
def test_a_colour_that_is_not_six_hex_digits_raises(color: str) -> None:
    with pytest.raises(ValueError, match="six hex digits"):
        GitHubLabel("pre-release", color, "Version this pull request as a pre-release")


def test_a_colour_with_a_leading_hash_says_to_drop_it() -> None:
    with pytest.raises(ValueError, match="drop the leading '#'"):
        GitHubLabel("deploy", "#0e8a16", "Run the deploy jobs gated on this label")


@pytest.mark.parametrize("name", ["", "   "])
def test_an_empty_name_raises(name: str) -> None:
    with pytest.raises(ValueError, match="give it a name"):
        GitHubLabel(name, "0e8a16", "Run the deploy jobs gated on this label")


def test_a_description_over_100_characters_raises() -> None:
    with pytest.raises(ValueError, match="over GitHub's limit of 100"):
        GitHubLabel("deploy", "0e8a16", "x" * 101)


def test_a_description_of_100_characters_is_valid() -> None:
    assert GitHubLabel("deploy", "0E8A16", "x" * 100).description == "x" * 100


def test_the_case_of_a_colour_does_not_matter() -> None:
    assert GitHubLabel("deploy", "FBCA04", "x") == GitHubLabel("deploy", "fbca04", "x")
    assert GitHubLabel("deploy", "FBCA04", "x").color == "fbca04"
