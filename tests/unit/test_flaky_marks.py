import sys
from collections.abc import Callable

import pytest

from bake.utils.settings import bake_settings
from tests.utils.misc import flaky_on_macos_ci, flaky_on_windows_ci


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
