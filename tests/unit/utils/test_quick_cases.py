import pytest

from tests.utils.quick_cases import mark_slow_except


def _marks(case: pytest.ParameterSet) -> list[str]:
    return [mark.name for mark in case.marks if not isinstance(mark, str)]


def test_only_the_cases_not_named_quick_are_slow() -> None:
    skipped = pytest.param(2, 3, id="skipped", marks=pytest.mark.skip)

    first, second = mark_slow_except({"one"}, [("one", pytest.param(1, 2)), ("two", skipped)])

    assert (first.values, first.id, _marks(first)) == ((1, 2), None, [])
    assert (second.values, second.id, _marks(second)) == ((2, 3), "skipped", ["skip", "slow"])


def test_a_quick_name_that_matches_no_case_fails() -> None:
    with pytest.raises(ValueError, match=r"no case is named \[\"'old name'\"\]"):
        mark_slow_except({"old name", "one"}, [("one", pytest.param(1))])
