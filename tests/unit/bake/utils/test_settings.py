import logging
import os
import runpy
from pathlib import Path
from unittest.mock import patch

import pytest

from _bake_launcher.settings import InvalidSettingsError
from bake.ui.logger.deferred import LoggingSetupError
from bake.utils import settings as settings_module
from bake.utils.settings import (
    ENV__BAKE_PROJECT_SYNCED,
    ENV__BAKE_REINVOKED,
    BakeSettings,
    PlatformType,
    _detect_platform,
)


class TestReinvokedMarker:
    @pytest.mark.parametrize(
        ("marker", "value", "expected"),
        [
            (ENV__BAKE_REINVOKED, "1", True),
            (ENV__BAKE_PROJECT_SYNCED, "/project", Path("/project")),
        ],
    )
    def test_reinvoked_process_keeps_the_marker_in_settings_but_not_for_its_subprocesses(
        self, marker: str, value: str, expected: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(marker, value)

        # a fresh copy: a reload would give later tests a second settings object
        fresh = runpy.run_path(settings_module.__file__)

        assert getattr(fresh["bake_settings"], marker.lower().removeprefix("_")) == expected
        assert marker not in os.environ


class TestInvalidSetting:
    def test_import_names_each_variable_and_never_its_value(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".env").write_text("CI=hunter2\n")
        monkeypatch.delenv("CI", raising=False)
        monkeypatch.setenv("_BAKE_NESTED", "hunter2")

        with pytest.raises(InvalidSettingsError) as exc_info:
            runpy.run_path(settings_module.__file__)

        reason = "Input should be a valid boolean, unable to interpret input"
        assert str(exc_info.value) == (
            f"Invalid environment variable CI (it may be set in .env): {reason}\n"
            f"Invalid environment variable _BAKE_NESTED (it may be set in .env): {reason}"
        )
        # pydantic's own error, which keeps the value, is not printed with it
        assert exc_info.value.__suppress_context__


class TestSetupBakeLogging:
    def test_second_setup_with_the_same_settings_does_nothing(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        settings = BakeSettings()

        settings.setup_bake_logging(bake_log="warning", verbosity=1, bake_log_pretty=False)
        settings.setup_bake_logging(bake_log="warning", verbosity=1, bake_log_pretty=False)

        logging.getLogger("test_same_setup").warning("warning appears once")
        assert capsys.readouterr().err.count("warning appears once") == 1

    def test_second_setup_with_different_settings_raises_naming_both(self) -> None:
        settings = BakeSettings()
        settings.setup_bake_logging(bake_log="warning", verbosity=1, bake_log_pretty=False)

        with pytest.raises(LoggingSetupError) as exc_info:
            settings.setup_bake_logging(bake_log="debug", verbosity=3, bake_log_pretty=False)

        assert str(exc_info.value) == (
            "Logging is already set up with global_min_log_level=30, level_per_module={'': 30}; "
            "a second set-up asked for global_min_log_level=10, level_per_module={'': 10}"
        )

    def test_cli_verbosity_and_bake_log_win_over_the_bakebooks(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        settings = BakeSettings()
        settings.bootstrap_bake_logging(
            bake_log="warning,cli=debug",
            default_bake_log="warning",
            verbosity=3,
            bake_log_pretty=False,
        )

        settings.setup_bake_logging(bake_log="error", verbosity=1, bake_log_pretty=False)

        logging.getLogger("cli").debug("cli debug appears")
        assert "cli debug appears" in capsys.readouterr().err

    def test_bakebook_bake_log_used_when_cli_gave_none(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        settings = BakeSettings()
        settings.bootstrap_bake_logging(
            bake_log=None, default_bake_log="debug", verbosity=3, bake_log_pretty=False
        )

        settings.setup_bake_logging(bake_log="error", verbosity=1, bake_log_pretty=False)

        logging.getLogger("book").warning("warning hidden by the bakebook's bake_log")
        logging.getLogger("book").error("error appears")
        err = capsys.readouterr().err
        assert "warning hidden" not in err
        assert "error appears" in err

    def test_second_bootstrap_does_nothing(self, capsys: pytest.CaptureFixture[str]) -> None:
        settings = BakeSettings()
        settings.bootstrap_bake_logging(
            bake_log=None, default_bake_log="warning", verbosity=1, bake_log_pretty=False
        )
        settings.bootstrap_bake_logging(
            bake_log=None, default_bake_log="debug", verbosity=3, bake_log_pretty=False
        )

        logging.getLogger("test_second_bootstrap").info("info suppressed")
        assert "info suppressed" not in capsys.readouterr().err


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
