import sys
from collections.abc import Callable

import pytest

from bake.utils.settings import bake_settings
from tests.utils.misc import flaky_on_macos_ci, flaky_on_windows_ci, retry_on


@pytest.mark.parametrize(
    ("platform", "mark"), [("darwin", flaky_on_macos_ci), ("win32", flaky_on_windows_ci)]
)
def test_a_flaky_mark_applied_on_ci_retries_though_the_test_turns_ci_off(
    platform: str, mark: Callable[..., Callable], monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[int] = []
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(bake_settings, "ci", True)

    @mark(max_retries=3)
    def passes_on_the_third_attempt() -> None:
        attempts.append(1)
        assert len(attempts) == 3

    # as isolate_github_actions does before every test runs
    monkeypatch.setattr(bake_settings, "ci", False)
    passes_on_the_third_attempt()

    assert len(attempts) == 3


class KnownError(AssertionError):
    pass


def test_retry_on_warns_and_tries_again_after_the_known_failure() -> None:
    attempts: list[int] = []

    @retry_on(KnownError)
    def passes_on_the_third_attempt() -> None:
        attempts.append(1)
        if len(attempts) < 3:
            raise KnownError("seen before")

    with pytest.warns(UserWarning, match="seen before") as warned:
        passes_on_the_third_attempt()

    assert len(attempts) == 3
    assert len(warned) == 2


@pytest.mark.filterwarnings("ignore:fails")
@pytest.mark.parametrize(("error", "count"), [(KnownError, 3), (AssertionError, 1)])
def test_retry_on_raises_the_last_known_failure_and_any_other_at_once(
    error: type[AssertionError], count: int
) -> None:
    attempts: list[int] = []

    @retry_on(KnownError)
    def fails() -> None:
        attempts.append(1)
        raise error(f"attempt {len(attempts)}")

    with pytest.raises(error, match=f"attempt {count}"):
        fails()

    assert len(attempts) == count
