import importlib
import logging
import os
from unittest.mock import patch

import pytest

from bake.utils import settings as settings_module
from bake.utils.settings import (
    ENV__BAKE_REINVOKED,
    BakeSettings,
    PlatformType,
    _detect_platform,
)


class TestReinvokedMarker:
    def test_reinvoked_process_keeps_the_marker_in_settings_but_not_for_its_subprocesses(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(ENV__BAKE_REINVOKED, "1")
        try:
            importlib.reload(settings_module)

            assert settings_module.bake_settings.bake_reinvoked is True
            assert ENV__BAKE_REINVOKED not in os.environ
        finally:
            monkeypatch.delenv(ENV__BAKE_REINVOKED, raising=False)
            importlib.reload(settings_module)


class TestSetupBakeLogging:
    def test_setup_bake_logging_only_called_once(self, capsys: pytest.CaptureFixture[str]) -> None:
        settings = BakeSettings()

        # First call: only WARNING+ passes (verbosity=1)
        settings.setup_bake_logging(bake_log="warning", verbosity=1, bake_log_pretty=False)

        # Second call: would allow DEBUG (verbosity=3) — but should be a no-op
        settings.setup_bake_logging(bake_log="debug", verbosity=3, bake_log_pretty=False)

        # Verify the first config is still active: INFO should be suppressed
        logger = logging.getLogger("test_setup_bake_logging_idempotent")
        logger.info("info should be suppressed")
        logger.warning("warning should appear")

        captured = capsys.readouterr()
        assert "info should be suppressed" not in captured.err
        assert "warning should appear" in captured.err


class TestColorsEnabled:
    def test_true_when_no_color_absent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("NO_COLOR", raising=False)
        assert BakeSettings().colors_enabled() is True

    @pytest.mark.parametrize("value", ["1", "0", "true", "false"])
    def test_false_when_no_color_non_empty(
        self, value: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NO_COLOR", value)
        assert BakeSettings().colors_enabled() is False

    def test_empty_no_color_counts_as_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("NO_COLOR", "")
        assert BakeSettings().colors_enabled() is True

    def test_field_is_sticky_off_switch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("NO_COLOR", raising=False)
        settings = BakeSettings(no_color=True)
        assert settings.colors_enabled() is False


class TestDetectPlatform:
    @pytest.mark.parametrize(
        "sys_platform,expected",
        [
            ("darwin", "macos"),
            ("linux", "linux"),
            ("win32", "windows"),
            ("unknown", "other"),
        ],
    )
    def test_returns_correct_platform(self, sys_platform: str, expected: PlatformType) -> None:
        with patch("bake.utils.settings.sys.platform", sys_platform):
            assert _detect_platform() == expected

    def test_settings_default_matches_sys_platform(self) -> None:
        settings = BakeSettings()
        assert settings.platform in ("macos", "linux", "windows", "other")
